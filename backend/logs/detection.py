"""
Module I : analyse continue du trafic réel avec le modèle de logs/anomaly.py.
Exécutée chaque minute par le conteneur alert-worker. Elle alerte, mais ne bloque jamais :
un modèle peut se tromper, la décision reste à l'analyste.
"""
import logging
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from django.conf import settings
from elasticsearch import NotFoundError

from logs import anomaly, security

logger = logging.getLogger(__name__)

MAX_EVENTS = 50_000
MAX_ALERTS_PER_RUN = 10
KEPT_SCORES = 100
_detector = None


def get_detector():
    """Entraîne le modèle au premier appel (quelques secondes) et publie ses résultats de test"""
    global _detector
    if _detector is None:
        started = time.time()
        _detector, results = anomaly.train_and_evaluate()
        security.db.ml_state.replace_one({"_id": "model"}, {
            "_id": "model", **results, "trained_at": datetime.now(timezone.utc)}, upsert=True)
        logger.info(f"🧠 Modèle entraîné en {time.time() - started:.1f} s : "
                    f"{results['model']['recall']} % des attaques du test trouvées, seuil {results['threshold']}")
    return _detector


def load_events(start, end):
    """Connexions de la période, au format attendu par le modèle"""
    events, after = [], None
    while len(events) < MAX_EVENTS:
        hits = security.es.search(
            index=settings.ES_INDEX, size=5000, sort=[{"@timestamp": "asc"}, {"_seq_no": "asc"}],
            source=["source_ip", "username", "status", "country", "event_id"], search_after=after,
            query={"bool": {"filter": [
                {"range": {"@timestamp": {"gte": start.isoformat(), "lt": end.isoformat()}}},
                {"terms": {"status": ["failed", "success"]}}, {"exists": {"field": "source_ip"}}]}},
        )["hits"]["hits"]
        if not hits:
            break
        for hit in hits:
            log = hit["_source"]
            events.append({
                "ts": datetime.fromtimestamp(hit["sort"][0] / 1000, timezone.utc),
                "ip": log["source_ip"], "username": log.get("username") or "", "success": log["status"] == "success",
                "country": log.get("country") or "", "event_id": log.get("event_id")})
        after = hits[-1]["sort"]
    # Un même événement importé dans deux fichiers ne compte qu'une fois
    unique = {(e["event_id"] or i, e["ts"], e["ip"], e["username"]): e for i, e in enumerate(events)}
    return list(unique.values())


def load_habits(start, end):
    """Pays habituels de chaque utilisateur. Retourne (habitudes, nombre de connexions étudiées)."""
    result = security.es.search(
        index=settings.ES_INDEX, size=0, track_total_hits=True,
        query={"bool": {"filter": [
            {"range": {"@timestamp": {"gte": start.isoformat(), "lt": end.isoformat()}}},
            {"term": {"status": "success"}}]}},
        aggs={"users": {"terms": {"field": "username", "size": 5000},
                        "aggs": {"countries": {"terms": {"field": "country", "size": 50, "min_doc_count": 2}}}}})
    known = {user["key"]: {c["key"] for c in user["countries"]["buckets"]}
             for user in result["aggregations"]["users"]["buckets"]}
    return {name: countries for name, countries in known.items() if countries}, result["hits"]["total"]["value"]


def hourly_timeline(events, suspicious, end):
    """Tentatives par heure sur 24 h, en séparant les IP suspectes"""
    first = end.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    buckets = [{"date": (first + timedelta(hours=i)).isoformat(), "usual": 0, "suspicious": 0} for i in range(24)]
    for event in events:
        index = int((event["ts"] - first).total_seconds() // 3600)
        if 0 <= index < 24:
            buckets[index]["suspicious" if event["ip"] in suspicious else "usual"] += 1
    return buckets


def analyse(now=None):
    """Donne un score à chaque IP active depuis 24 h et enregistre le résultat dans MongoDB"""
    detector, now = get_detector(), now or datetime.now(timezone.utc)
    config, tz = security.get_ml_settings(), ZoneInfo(settings.LOCAL_TIME_ZONE)
    start = now - anomaly.WINDOW
    try:
        known, history = load_habits(start - anomaly.HISTORY, start)
        events = load_events(start, now)
    except NotFoundError:  # aucun log importé
        known, history, events = {}, 0, []

    results = []
    groups = anomaly.by_ip(events)
    if groups:
        measures = {ip: anomaly.measure(group, known, tz) for ip, group in groups.items()}
        scores = detector.scores([anomaly.vector(m) for m in measures.values()])
        for (ip, values), score in sorted(zip(measures.items(), scores), key=lambda item: -item[1])[:KEPT_SCORES]:
            group = groups[ip]
            results.append({
                "ip": ip, "score": round(float(score)), "reasons": [],
                "attempts": values["attempts"], "failures": sum(not e["success"] for e in group),
                "accounts": values["accounts"], "countries": sorted({e["country"] for e in group if e["country"]}),
                "first_seen": min(e["ts"] for e in group), "last_seen": max(e["ts"] for e in group),
                "measures": values})
    suspicious = [result for result in results if result["score"] >= config["threshold"]]
    for result in suspicious:
        result["reasons"] = detector.explain(result["measures"])

    security.db.ml_state.replace_one({"_id": "detection"}, {
        "_id": "detection", "computed_at": now, "ip_count": len(groups), "event_count": len(events),
        "history_logins": history, "scores": results,
        "timeline": hourly_timeline(events, {result["ip"] for result in suspicious}, now),
    }, upsert=True)
    if config["alerts"]:
        raise_alerts(suspicious, config["threshold"], now)
    return suspicious


def raise_alerts(suspicious, threshold, now):
    """Une alerte par IP et par 24 h, sauf si la règle des 5 échecs l'a déjà bloquée"""
    policy, created = security.get_policy(), 0
    for result in suspicious:
        key = f"ml:{result['ip']}"
        recent = {"incident_key": key, "triggered_at": {"$gte": now - anomaly.WINDOW}}
        if created >= MAX_ALERTS_PER_RUN:
            break
        if security.is_blocked(result["ip"]) or security.db.triggered_alerts.find_one(recent):
            continue
        sample = {"source_ip": result["ip"], "message": " ; ".join(result["reasons"]),
                  "@timestamp": result["last_seen"].isoformat()}
        security.raise_alert(key, f"Détection IA : comportement anormal de {result['ip']}",
                             "high" if result["score"] >= 85 else "medium", result["score"], threshold,
                             [sample], policy, f"Score {result['score']}/100. {sample['message']}")
        created += 1


def run_detection():
    """Version appelée par le planificateur : une erreur ne doit pas arrêter le worker"""
    try:
        analyse()
    except Exception as e:
        logger.error(f"❌ Erreur pendant la détection IA : {e}")
