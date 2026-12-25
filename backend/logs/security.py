"""
Scénario C : blocage automatique des IP et alertes sur les pays non autorisés.

Le conteneur alert-worker appelle scan_new_logs() toutes les 10 secondes :
- une IP qui atteint N échecs de connexion dans la fenêtre de temps est bloquée ;
- une connexion depuis un pays non autorisé crée une alerte pour le SOC.
Le blocage est appliqué par BlockedIPMiddleware (HTTP) et par les consumers (WebSocket).
"""
import ipaddress
import logging
from datetime import datetime, timedelta, timezone

from django.conf import settings
from elasticsearch import Elasticsearch, NotFoundError
from pymongo import MongoClient, ReturnDocument

from logs.authentication import r
from logs.notifications import send_notifications

logger = logging.getLogger(__name__)

es = Elasticsearch(settings.ES_URL)
db = MongoClient(settings.MONGO_URI, tz_aware=True)[settings.MONGO_DB]

BATCH_SIZE = 1000
OPEN_STATUSES = ["active", "acknowledged", "snoozed"]
DEFAULT_POLICY = {
    "max_failures": 5,          # échecs avant blocage
    "window_minutes": 15,       # fenêtre d'observation
    "block_minutes": 1440,      # durée du blocage (24 h)
    "allowed_countries": ["Tunisia", "France", "Germany"],
    "emails": [],               # destinataires SOC
}


# --- Politique de sécurité ---------------------------------------------------

def get_policy():
    stored = db.security_policy.find_one({"_id": "policy"}) or {}
    return {key: stored.get(key, default) for key, default in DEFAULT_POLICY.items()}


def save_policy(policy, username):
    db.security_policy.update_one(
        {"_id": "policy"},
        {"$set": {**policy, "updated_by": username, "updated_at": datetime.now(timezone.utc)}},
        upsert=True,
    )


def get_ml_settings():
    """Réglages de la détection IA : choix de l'admin, sinon seuil conseillé par l'évaluation du modèle"""
    chosen = db.ml_state.find_one({"_id": "settings"}) or {}
    recommended = (db.ml_state.find_one({"_id": "model"}) or {}).get("threshold", 60)
    return {"threshold": chosen.get("threshold", recommended), "alerts": chosen.get("alerts", True),
            "recommended": recommended}


# --- Liste des IP bloquées ---------------------------------------------------

def normalize_ip(value):
    """Forme canonique d'une IP, ou None si elle est invalide"""
    try:
        return str(ipaddress.ip_address(str(value).strip()))
    except ValueError:
        return None


def is_protected(ip):
    """Adresses jamais bloquées (machine locale, réseau Docker) : évite de se bloquer soi-même"""
    address = ipaddress.ip_address(ip)
    return any(address in ipaddress.ip_network(net) for net in settings.NEVER_BLOCK_NETWORKS)


def block_ip(ip, minutes, reason, blocked_by, failures=None):
    now = datetime.now(timezone.utc)
    db.blocked_ips.update_one({"_id": ip}, {"$set": {
        "reason": reason, "blocked_by": blocked_by, "failures": failures,
        "blocked_at": now, "expires_at": now + timedelta(minutes=minutes),
    }}, upsert=True)
    db.block_history.insert_one({
        "ip": ip, "reason": reason, "blocked_by": blocked_by, "failures": failures,
        "blocked_at": now, "expires_at": now + timedelta(minutes=minutes),
        "unblocked_at": None, "unblocked_by": None,
    })
    # Redis : vérification rapide à chaque requête, expiration automatique
    r.setex(f"blocked_ip:{ip}", timedelta(minutes=minutes), reason)


def unblock_ip(ip, username):
    """Débloque une IP. Ses échecs déjà indexés ne comptent plus, l'historique est conservé."""
    removed = db.blocked_ips.find_one_and_delete({"_id": ip})
    r.delete(f"blocked_ip:{ip}")
    if removed:
        db.block_history.update_one(
            {"ip": ip, "blocked_at": removed.pop("blocked_at")},
            {"$set": {**{k: v for k, v in removed.items() if k != "_id"},
                      "unblocked_at": datetime.now(timezone.utc), "unblocked_by": username}},
            upsert=True)
        db.security_resets.update_one({"_id": ip}, {"$set": {"seq_no": last_scanned_seq_no()}}, upsert=True)
    return bool(removed)


def is_blocked(ip):
    ip = normalize_ip(ip)
    return bool(ip) and bool(r.exists(f"blocked_ip:{ip}"))


def list_blocked():
    now = datetime.now(timezone.utc)
    return list(db.blocked_ips.find({"expires_at": {"$gt": now}}).sort("blocked_at", -1))


def blocks_between(start, end):
    """Blocages commencés dans la période, y compris ceux levés depuis"""
    period = {"blocked_at": {"$gte": start, "$lt": end}}
    history = list(db.block_history.find(period))
    known = {(doc["ip"], doc["blocked_at"]) for doc in history}
    # Blocages antérieurs à la création de l'historique
    history += [{**doc, "ip": doc["_id"]} for doc in db.blocked_ips.find(period)
                if (doc["_id"], doc["blocked_at"]) not in known]
    return sorted(history, key=lambda doc: doc["blocked_at"], reverse=True)


def restore_blocks():
    """MongoDB est la référence : recrée les clés Redis perdues après un redémarrage de Redis"""
    now = datetime.now(timezone.utc)
    for doc in list_blocked():
        seconds = int((doc["expires_at"] - now).total_seconds())
        if seconds > 0:
            r.set(f"blocked_ip:{doc['_id']}", doc["reason"], ex=seconds, nx=True)


# --- Alertes SOC -------------------------------------------------------------

def raise_alert(key, name, severity, count, threshold, logs, policy, description):
    """Crée une alerte, ou complète celle qui est encore ouverte pour le même incident"""
    now = datetime.now(timezone.utc)
    samples = [{k: v for k, v in log.items() if k != "seq_no"} for log in logs[-5:]]
    updated = db.triggered_alerts.find_one_and_update(
        {"incident_key": key, "status": {"$in": OPEN_STATUSES}},
        {"$inc": {"condition_met.count": count, "condition_met.value": count},
         "$set": {"last_seen_at": now},
         "$push": {"affected_logs": {"$each": samples, "$slice": -5}}},
        return_document=ReturnDocument.AFTER,
    )
    if updated:
        if severity == "critical" and updated["severity"] != "critical":
            db.triggered_alerts.update_one({"_id": updated["_id"]}, {"$set": {"severity": "critical"}})
        return
    alert = {
        "incident_key": key, "rule_id": f"system:{key.split(':', 1)[0]}", "rule_name": name,
        "severity": severity, "status": "active", "triggered_at": now, "last_seen_at": now,
        "acknowledged_at": None, "acknowledged_by": None, "resolved_at": None, "resolved_by": None,
        "snoozed_until": None,
        "condition_met": {"value": count, "count": count, "operator": ">=", "threshold": threshold},
        "affected_logs": samples, "notifications_sent": [], "comments": [],
    }
    alert["_id"] = db.triggered_alerts.insert_one(alert).inserted_id
    logger.warning(f"🚨 {name}")
    if policy["emails"]:
        sent = send_notifications([{"channel": "email", "config": {"to_emails": policy["emails"]}}],
                                  alert, {"name": name, "description": description})
        db.triggered_alerts.update_one({"_id": alert["_id"]}, {"$set": {"notifications_sent": sent}})


# --- Détection ---------------------------------------------------------------

def last_scanned_seq_no():
    state = db.security_policy.find_one({"_id": "scan_state"})
    return state["seq_no"] if state else -1


def save_scanned_seq_no(seq_no):
    db.security_policy.update_one({"_id": "scan_state"}, {"$set": {"seq_no": seq_no}}, upsert=True)


def max_failures_in_window(events, window_minutes):
    """
    Plus grand nombre d'échecs contenus dans une fenêtre glissante.
    events : liste de (timestamp en ms, identifiant). Un événement importé deux fois compte une fois.
    """
    times = sorted(ts for ts, _ in {(ts, uid) for ts, uid in events})
    window_ms, start, best = window_minutes * 60_000, 0, 0
    for end, ts in enumerate(times):
        while ts - times[start] > window_ms:
            start += 1
        best = max(best, end - start + 1)
    return best


def failures_of(ip):
    """Échecs de connexion d'une IP, sans ceux d'avant un déblocage manuel"""
    reset = db.security_resets.find_one({"_id": ip})
    hits = es.search(index=settings.ES_INDEX, size=10_000, sort=[{"@timestamp": "asc"}],
                     source=["event_id", "username"], query={"bool": {"filter": [
                         {"term": {"source_ip": ip}}, {"term": {"status": "failed"}},
                         {"range": {"_seq_no": {"gt": reset["seq_no"] if reset else -1}}},
                     ]}})["hits"]["hits"]
    return [(h["sort"][0], h["_source"].get("event_id") or h["_source"].get("username")) for h in hits]


def check_brute_force(logs, policy):
    by_ip = {}
    for log in logs:
        ip = normalize_ip(log.get("source_ip"))
        if ip and log.get("status") == "failed":
            by_ip.setdefault(ip, []).append(log)
    for ip, ip_logs in by_ip.items():
        if is_blocked(ip):
            continue
        failures = max_failures_in_window(failures_of(ip), policy["window_minutes"])
        if failures < policy["max_failures"]:
            continue
        if is_protected(ip):
            name = f"Force brute depuis {ip} (adresse protégée, non bloquée)"
        else:
            name = f"Force brute : IP {ip} bloquée"
            block_ip(ip, policy["block_minutes"],
                     f"{failures} échecs de connexion en {policy['window_minutes']} min", "système", failures)
        raise_alert(f"bruteforce:{ip}", name, "high", failures, policy["max_failures"], ip_logs, policy,
                    f"{failures} échecs de connexion depuis {ip} en moins de {policy['window_minutes']} minutes.")


def check_countries(logs, policy):
    allowed = {country.lower() for country in policy["allowed_countries"]}
    by_country = {}
    for log in logs:
        country = str(log.get("country") or "").strip()
        if country and country.lower() not in allowed and log.get("status") in ("success", "failed"):
            by_country.setdefault(country, []).append(log)
    for country, country_logs in by_country.items():
        # Une connexion réussie est plus grave qu'une simple tentative
        success = any(log["status"] == "success" for log in country_logs)
        raise_alert(f"country:{country.lower()}", f"Connexion depuis un pays non autorisé : {country}",
                    "critical" if success else "medium", len(country_logs), 1, country_logs, policy,
                    f"{len(country_logs)} connexion(s) ou tentative(s) depuis {country}, pays absent de la liste autorisée.")


def scan_new_logs():
    """Analyse les logs indexés depuis le dernier passage"""
    try:
        newest = es.search(index=settings.ES_INDEX, size=1, sort=[{"_seq_no": "desc"}],
                           source=False)["hits"]["hits"]
    except NotFoundError:
        return
    if not newest:
        return
    seq_no = last_scanned_seq_no()
    if newest[0]["sort"][0] < seq_no:  # l'index a été recréé
        seq_no = -1
        db.security_resets.delete_many({})
    policy = get_policy()
    while True:
        hits = es.search(index=settings.ES_INDEX, size=BATCH_SIZE, sort=[{"_seq_no": "asc"}],
                         query={"range": {"_seq_no": {"gt": seq_no}}})["hits"]["hits"]
        if not hits:
            return
        logs = [hit["_source"] for hit in hits]
        check_brute_force(logs, policy)
        check_countries(logs, policy)
        seq_no = hits[-1]["sort"][0]
        save_scanned_seq_no(seq_no)


def run_scan():
    """Version appelée par le planificateur : une erreur ne doit pas arrêter le worker"""
    try:
        restore_blocks()
        scan_new_logs()
    except Exception as e:
        logger.error(f"❌ Erreur pendant l'analyse de sécurité : {e}")
