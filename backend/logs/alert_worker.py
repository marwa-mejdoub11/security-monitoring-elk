"""
Worker d'alerting - Vérifie périodiquement les règles et déclenche les alertes.
Utilise APScheduler pour l'exécution périodique.
"""
import logging
from datetime import datetime, timezone, timedelta
from bson import ObjectId

from apscheduler.schedulers.background import BackgroundScheduler
from django.conf import settings
from elasticsearch import Elasticsearch
from pymongo import MongoClient

from logs.detection import run_detection
from logs.notifications import send_notifications
from logs.security import run_scan

logger = logging.getLogger(__name__)

es = Elasticsearch(settings.ES_URL)
# tz_aware=True : MongoDB renvoie des dates avec fuseau (UTC), comparables à datetime.now(timezone.utc)
db = MongoClient(settings.MONGO_URI, tz_aware=True)[settings.MONGO_DB]

# Scheduler global
scheduler = None


def evaluate_rule(rule):
    """
    Évalue une règle d'alerte et la déclenche si nécessaire.
    
    Args:
        rule: Document MongoDB de la règle
    
    Returns:
        bool: True si l'alerte a été déclenchée
    """
    try:
        # Vérifier le cooldown
        if rule.get("last_triggered"):
            cooldown = timedelta(minutes=rule.get("cooldown_minutes", 15))
            if datetime.now(timezone.utc) - rule["last_triggered"] < cooldown:
                logger.debug(f"Règle '{rule['name']}' en cooldown, skip")
                return False
        
        # Construire la requête avec la fenêtre temporelle
        query = rule["query"].copy()
        condition = rule["condition"]
        time_window = condition.get("time_window", 15)
        
        # Ajouter le filtre temporel
        if "bool" not in query:
            query = {"bool": {"must": [query]}}
        if "must" not in query["bool"]:
            query["bool"]["must"] = []
        
        query["bool"]["must"].append({
            "range": {
                "@timestamp": {
                    "gte": f"now-{time_window}m",
                    "lte": "now"
                }
            }
        })
        
        # Exécuter la requête
        result = es.count(index=settings.ES_INDEX, query=query)
        count = result["count"]
        
        # Évaluer la condition
        condition_met = check_condition(condition, count)
        
        if condition_met:
            logger.info(f"🚨 Alerte déclenchée : '{rule['name']}' ({count} événements)")
            
            # Récupérer des logs exemples
            search_result = es.search(
                index=settings.ES_INDEX,
                query=query,
                size=5,
                sort=[{"@timestamp": "desc"}]
            )
            affected_logs = [hit["_source"] for hit in search_result["hits"]["hits"]]
            
            # Créer l'alerte
            triggered_alert = {
                "rule_id": rule["_id"],
                "rule_name": rule["name"],
                "severity": rule["severity"],
                "status": "active",
                "triggered_at": datetime.now(timezone.utc),
                "acknowledged_at": None,
                "acknowledged_by": None,
                "resolved_at": None,
                "resolved_by": None,
                "snoozed_until": None,
                "condition_met": {
                    "value": count,
                    "threshold": condition.get("value"),
                    "operator": condition.get("operator", ">"),
                    "count": count
                },
                "affected_logs": affected_logs,
                "notifications_sent": [],
                "comments": []
            }
            
            # Insérer dans MongoDB
            alert_id = db.triggered_alerts.insert_one(triggered_alert).inserted_id
            
            # Envoyer les notifications
            notifications_result = send_notifications(
                rule["notifications"],
                triggered_alert,
                rule
            )
            
            # Mettre à jour avec les résultats des notifications
            db.triggered_alerts.update_one(
                {"_id": alert_id},
                {"$set": {"notifications_sent": notifications_result}}
            )
            
            # Mettre à jour la règle
            db.alert_rules.update_one(
                {"_id": rule["_id"]},
                {
                    "$set": {"last_triggered": datetime.now(timezone.utc)},
                    "$inc": {"trigger_count": 1}
                }
            )
            
            return True
        
        return False
    
    except Exception as e:
        logger.error(f"Erreur lors de l'évaluation de la règle '{rule.get('name', 'unknown')}' : {e}")
        return False


def check_condition(condition, value):
    """
    Vérifie si une condition est remplie.
    
    Args:
        condition: Dict avec type, operator, value
        value: Valeur actuelle à comparer
    
    Returns:
        bool: True si la condition est remplie
    """
    condition_type = condition.get("type", "threshold")
    
    if condition_type == "threshold":
        operator = condition.get("operator", ">")
        threshold = condition.get("value", 0)
        
        if operator == ">":
            return value > threshold
        elif operator == ">=":
            return value >= threshold
        elif operator == "<":
            return value < threshold
        elif operator == "<=":
            return value <= threshold
        elif operator == "==":
            return value == threshold
        elif operator == "!=":
            return value != threshold
    
    elif condition_type == "silence":
        # Alerte si aucun log pendant la période
        return value == 0
    
    return False


def check_all_rules():
    """
    Vérifie toutes les règles actives.
    Appelée périodiquement par le scheduler.
    """
    logger.info("🔍 Vérification des règles d'alerte...")
    
    try:
        # Récupérer toutes les règles actives
        rules = list(db.alert_rules.find({"enabled": True}))
        
        if not rules:
            logger.debug("Aucune règle active à vérifier")
            return
        
        triggered_count = 0
        for rule in rules:
            if evaluate_rule(rule):
                triggered_count += 1
        
        logger.info(f"✅ Vérification terminée : {triggered_count}/{len(rules)} alertes déclenchées")
    
    except Exception as e:
        logger.error(f"❌ Erreur lors de la vérification des règles : {e}")


def check_escalations():
    """
    Vérifie les alertes qui nécessitent une escalade.
    Une alerte non traitée pendant un certain temps est escaladée.
    """
    logger.debug("🔼 Vérification des escalades...")
    
    try:
        now = datetime.now(timezone.utc)
        
        # Niveau 1 → 2 : alerte active non acknowledge après 15 min
        cutoff_level1 = now - timedelta(minutes=15)
        alerts_level1 = db.triggered_alerts.find({
            "status": "active",
            "triggered_at": {"$lte": cutoff_level1}
        })
        
        for alert in alerts_level1:
            # Vérifier si déjà escaladé
            if db.escalation_levels.find_one({"alert_id": alert["_id"], "level": 2}):
                continue
            
            logger.warning(f"🔼 Escalade niveau 2 : alerte '{alert['rule_name']}' non traitée depuis 15 min")
            
            # Créer l'escalade
            db.escalation_levels.insert_one({
                "alert_id": alert["_id"],
                "rule_id": alert["rule_id"],
                "level": 2,
                "escalated_at": now,
                "reason": "not_acknowledged_15min",
                "notifications_sent": []
            })
            
            # Envoyer des notifications de niveau supérieur
            # TODO: implémenter la notification d'escalade
        
        # Niveau 2 → 3 : alerte active non résolue après 1h
        cutoff_level2 = now - timedelta(hours=1)
        alerts_level2 = db.triggered_alerts.find({
            "status": {"$in": ["active", "acknowledged"]},
            "triggered_at": {"$lte": cutoff_level2}
        })
        
        for alert in alerts_level2:
            # Vérifier si déjà escaladé
            if db.escalation_levels.find_one({"alert_id": alert["_id"], "level": 3}):
                continue
            
            logger.error(f"🔼🔼 Escalade niveau 3 : alerte '{alert['rule_name']}' non résolue depuis 1h")
            
            # Créer l'escalade
            db.escalation_levels.insert_one({
                "alert_id": alert["_id"],
                "rule_id": alert["rule_id"],
                "level": 3,
                "escalated_at": now,
                "reason": "not_resolved_1h",
                "notifications_sent": []
            })
    
    except Exception as e:
        logger.error(f"❌ Erreur lors de la vérification des escalades : {e}")


def start_alert_worker():
    """Démarre le worker d'alerting"""
    global scheduler
    
    if scheduler is not None:
        logger.warning("Le scheduler est déjà démarré")
        return
    
    logger.info("🚀 Démarrage du worker d'alerting...")
    
    scheduler = BackgroundScheduler(timezone="UTC")
    
    # Vérifier les règles toutes les 1 minute
    scheduler.add_job(
        check_all_rules,
        'interval',
        minutes=1,
        id='check_alert_rules',
        replace_existing=True
    )
    
    # Blocage des IP et pays non autorisés : analyse des nouveaux logs toutes les 10 secondes
    scheduler.add_job(
        run_scan,
        'interval',
        seconds=10,
        id='security_scan',
        replace_existing=True
    )
    
    # Détection IA : score de chaque IP, une première fois tout de suite puis chaque minute
    scheduler.add_job(
        run_detection,
        'interval',
        minutes=1,
        id='ml_detection',
        replace_existing=True,
        next_run_time=datetime.now(timezone.utc)
    )
    
    # Vérifier les escalades toutes les 5 minutes
    scheduler.add_job(
        check_escalations,
        'interval',
        minutes=5,
        id='check_escalations',
        replace_existing=True
    )
    
    scheduler.start()
    logger.info("✅ Worker d'alerting démarré avec succès")


def stop_alert_worker():
    """Arrête le worker d'alerting"""
    global scheduler
    
    if scheduler is None:
        logger.warning("Le scheduler n'est pas démarré")
        return
    
    logger.info("⏹️  Arrêt du worker d'alerting...")
    scheduler.shutdown()
    scheduler = None
    logger.info("✅ Worker d'alerting arrêté")


def get_worker_status():
    """Retourne le statut du worker"""
    global scheduler
    
    if scheduler is None:
        return {"running": False, "jobs": []}
    
    jobs = []
    for job in scheduler.get_jobs():
        next_run = job.next_run_time.isoformat() if job.next_run_time else None
        jobs.append({
            "id": job.id,
            "name": job.name,
            "next_run": next_run,
            "trigger": str(job.trigger)
        })
    
    return {
        "running": scheduler.running,
        "jobs": jobs
    }
