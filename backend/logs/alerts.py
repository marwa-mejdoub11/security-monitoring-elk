"""
API REST pour la gestion des alertes.
Endpoints pour créer, modifier, supprimer et tester les règles d'alertes.
"""
import json
import logging
from datetime import datetime, timezone
from bson import ObjectId

from django.conf import settings
from drf_spectacular.utils import extend_schema, OpenApiParameter
from elasticsearch import Elasticsearch
from pymongo import MongoClient
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from logs import schema
from logs.auth import role_required

logger = logging.getLogger(__name__)

es = Elasticsearch(settings.ES_URL)
db = MongoClient(settings.MONGO_URI)[settings.MONGO_DB]


def iso_utc(value):
    """Date ISO 8601 en UTC, que la date vienne de MongoDB (sans fuseau) ou de Python (avec fuseau)"""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def serialize_alert_rule(rule):
    """Convertit un document MongoDB en dictionnaire JSON-serializable"""
    rule["id"] = str(rule.pop("_id"))
    if "last_triggered" in rule and rule["last_triggered"]:
        rule["last_triggered"] = iso_utc(rule["last_triggered"])
    if "created_at" in rule:
        rule["created_at"] = iso_utc(rule["created_at"])
    if "updated_at" in rule:
        rule["updated_at"] = iso_utc(rule["updated_at"])
    return rule


def serialize_triggered_alert(alert):
    """Convertit une alerte déclenchée en dictionnaire JSON-serializable"""
    alert["id"] = str(alert.pop("_id"))
    if "rule_id" in alert:
        alert["rule_id"] = str(alert["rule_id"])
    
    # Convertir les dates
    for date_field in ["triggered_at", "acknowledged_at", "resolved_at", "snoozed_until"]:
        if date_field in alert and alert[date_field]:
            alert[date_field] = iso_utc(alert[date_field])
    
    # Convertir les dates dans les notifications
    if "notifications_sent" in alert:
        for notif in alert["notifications_sent"]:
            if "sent_at" in notif:
                notif["sent_at"] = iso_utc(notif["sent_at"])
    
    # Convertir les dates dans les commentaires
    if "comments" in alert:
        for comment in alert["comments"]:
            if "created_at" in comment:
                comment["created_at"] = iso_utc(comment["created_at"])
    
    return alert


@extend_schema(tags=["Alerting"], summary="Créer une règle d'alerte (admin, analyste)",
               request=schema.AlertRuleCreate,
               responses={201: schema.AlertRuleResponse, 400: schema.Error, 401: schema.Error, 403: schema.Error})
@api_view(["POST"])
@permission_classes([role_required("admin", "analyste")])
def create_alert_rule(request):
    """Crée une nouvelle règle d'alerte"""
    data = request.data
    
    # Validation des champs obligatoires
    required_fields = ["name", "severity", "condition", "query"]
    for field in required_fields:
        if field not in data:
            return Response({"error": f"Champ obligatoire manquant : {field}"},
                          status=status.HTTP_400_BAD_REQUEST)
    
    # Validation de la condition
    condition = data["condition"]
    if "type" not in condition or "field" not in condition:
        return Response({"error": "La condition doit contenir 'type' et 'field'"},
                       status=status.HTTP_400_BAD_REQUEST)
    
    # Construction du document
    now = datetime.now(timezone.utc)
    rule = {
        "name": data["name"],
        "description": data.get("description", ""),
        "enabled": data.get("enabled", True),
        "severity": data["severity"],
        "condition": condition,
        "query": data["query"],
        "notifications": data.get("notifications", []),
        "cooldown_minutes": data.get("cooldown_minutes", 15),
        "last_triggered": None,
        "trigger_count": 0,
        "created_by": request.user.username,
        "created_at": now,
        "updated_at": now
    }
    
    # Insertion dans MongoDB
    result = db.alert_rules.insert_one(rule)
    rule["_id"] = result.inserted_id
    
    return Response(serialize_alert_rule(rule), status=status.HTTP_201_CREATED)


@extend_schema(tags=["Alerting"], summary="Lister les règles d'alerte",
               parameters=[
                   OpenApiParameter("enabled", bool, description="Filtrer par statut activé/désactivé"),
                   OpenApiParameter("severity", str, description="Filtrer par gravité")
               ],
               responses={200: schema.AlertRuleList, 401: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def list_alert_rules(request):
    """Liste toutes les règles d'alerte"""
    # Filtres optionnels
    filters = {}
    if request.GET.get("enabled"):
        filters["enabled"] = request.GET.get("enabled").lower() == "true"
    if request.GET.get("severity"):
        filters["severity"] = request.GET.get("severity")
    
    # Récupération des règles
    rules = list(db.alert_rules.find(filters).sort("created_at", -1))
    rules = [serialize_alert_rule(rule) for rule in rules]
    
    return Response({"total": len(rules), "rules": rules})


@extend_schema(tags=["Alerting"], summary="Récupérer une règle d'alerte",
               responses={200: schema.AlertRuleResponse, 404: schema.Error, 401: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def get_alert_rule(request, rule_id):
    """Récupère les détails d'une règle d'alerte"""
    try:
        rule = db.alert_rules.find_one({"_id": ObjectId(rule_id)})
    except Exception:
        return Response({"error": "ID invalide"}, status=status.HTTP_400_BAD_REQUEST)
    
    if not rule:
        return Response({"error": "Règle non trouvée"}, status=status.HTTP_404_NOT_FOUND)
    
    return Response(serialize_alert_rule(rule))


@extend_schema(tags=["Alerting"], summary="Mettre à jour une règle d'alerte (admin, analyste)",
               request=schema.AlertRuleUpdate,
               responses={200: schema.AlertRuleResponse, 404: schema.Error, 401: schema.Error, 403: schema.Error})
@api_view(["PUT", "PATCH"])
@permission_classes([role_required("admin", "analyste")])
def update_alert_rule(request, rule_id):
    """Met à jour une règle d'alerte existante"""
    try:
        oid = ObjectId(rule_id)
    except Exception:
        return Response({"error": "ID invalide"}, status=status.HTTP_400_BAD_REQUEST)
    
    # Vérifier que la règle existe
    if not db.alert_rules.find_one({"_id": oid}):
        return Response({"error": "Règle non trouvée"}, status=status.HTTP_404_NOT_FOUND)
    
    # Préparer la mise à jour
    update_data = {k: v for k, v in request.data.items() if k not in ["_id", "id", "created_at", "created_by",
                                                                     "last_triggered", "trigger_count"]}
    update_data["updated_at"] = datetime.now(timezone.utc)
    
    # Mise à jour
    db.alert_rules.update_one({"_id": oid}, {"$set": update_data})
    
    # Récupérer la règle mise à jour
    rule = db.alert_rules.find_one({"_id": oid})
    return Response(serialize_alert_rule(rule))


@extend_schema(tags=["Alerting"], summary="Supprimer une règle d'alerte (admin, analyste)",
               responses={200: schema.Message, 404: schema.Error, 401: schema.Error, 403: schema.Error})
@api_view(["DELETE"])
@permission_classes([role_required("admin", "analyste")])
def delete_alert_rule(request, rule_id):
    """Supprime une règle d'alerte"""
    try:
        oid = ObjectId(rule_id)
    except Exception:
        return Response({"error": "ID invalide"}, status=status.HTTP_400_BAD_REQUEST)
    
    result = db.alert_rules.delete_one({"_id": oid})
    if result.deleted_count == 0:
        return Response({"error": "Règle non trouvée"}, status=status.HTTP_404_NOT_FOUND)
    
    return Response({"message": "Règle supprimée avec succès"})


@extend_schema(tags=["Alerting"], summary="Tester une règle d'alerte (admin, analyste)",
               request=schema.AlertRuleSchema,
               responses={200: schema.TriggeredAlertSchema, 400: schema.Error, 401: schema.Error, 403: schema.Error})
@api_view(["POST"])
@permission_classes([role_required("admin", "analyste")])
def test_alert_rule(request):
    """Teste une règle d'alerte sans la déclencher réellement"""
    data = request.data
    
    # Validation
    if "query" not in data or "condition" not in data:
        return Response({"error": "Les champs 'query' et 'condition' sont obligatoires"},
                       status=status.HTTP_400_BAD_REQUEST)
    
    query = data["query"]
    condition = data["condition"]
    time_window = condition.get("time_window", 15)
    
    # Ajouter un filtre temporel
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
    
    try:
        # Exécuter la requête
        result = es.count(index=settings.ES_INDEX, query=query)
        count = result["count"]
        
        # Vérifier la condition
        condition_met = False
        operator = condition.get("operator", ">")
        threshold = condition.get("value", 0)
        
        if operator == ">":
            condition_met = count > threshold
        elif operator == ">=":
            condition_met = count >= threshold
        elif operator == "<":
            condition_met = count < threshold
        elif operator == "<=":
            condition_met = count <= threshold
        elif operator == "==":
            condition_met = count == threshold
        elif operator == "!=":
            condition_met = count != threshold
        
        # Récupérer quelques logs pour le contexte
        sample_logs = []
        if count > 0:
            search_result = es.search(
                index=settings.ES_INDEX,
                query=query,
                size=5,
                sort=[{"@timestamp": "desc"}]
            )
            sample_logs = [hit["_source"] for hit in search_result["hits"]["hits"]]
        
        return Response({
            "condition_met": condition_met,
            "count": count,
            "threshold": threshold,
            "operator": operator,
            "time_window_minutes": time_window,
            "message": f"{'✅ Alerte serait déclenchée' if condition_met else '❌ Alerte ne serait pas déclenchée'} : {count} événements trouvés (seuil : {operator} {threshold})",
            "sample_logs": sample_logs
        })
    
    except Exception as e:
        return Response({"error": f"Erreur lors du test : {str(e)}"},
                       status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Alerting"], summary="Lister les alertes déclenchées",
               parameters=[
                   OpenApiParameter("status", str, description="Filtrer par statut"),
                   OpenApiParameter("severity", str, description="Filtrer par gravité"),
                   OpenApiParameter("rule_id", str, description="Filtrer par règle")
               ],
               responses={200: schema.TriggeredAlertList, 401: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def list_triggered_alerts(request):
    """Liste les alertes déclenchées"""
    # Filtres
    filters = {}
    if request.GET.get("status"):
        filters["status"] = request.GET.get("status")
    if request.GET.get("severity"):
        filters["severity"] = request.GET.get("severity")
    if request.GET.get("rule_id"):
        try:
            filters["rule_id"] = ObjectId(request.GET.get("rule_id"))
        except Exception:
            pass
    
    # Récupération
    alerts = list(db.triggered_alerts.find(filters).sort("triggered_at", -1).limit(100))
    alerts = [serialize_triggered_alert(alert) for alert in alerts]
    
    # Statistiques
    total = db.triggered_alerts.count_documents(filters)
    active_count = db.triggered_alerts.count_documents({**filters, "status": "active"})
    
    return Response({
        "total": total,
        "active_count": active_count,
        "alerts": alerts
    })


@extend_schema(tags=["Alerting"], summary="Marquer une alerte comme vue (acknowledge)",
               responses={200: schema.TriggeredAlertResponse, 404: schema.Error, 401: schema.Error})
@api_view(["POST"])
@permission_classes([role_required("admin", "analyste")])
def acknowledge_alert(request, alert_id):
    """Marque une alerte comme vue (acknowledged)"""
    try:
        oid = ObjectId(alert_id)
    except Exception:
        return Response({"error": "ID invalide"}, status=status.HTTP_400_BAD_REQUEST)
    
    result = db.triggered_alerts.update_one(
        {"_id": oid},
        {
            "$set": {
                "status": "acknowledged",
                "acknowledged_at": datetime.now(timezone.utc),
                "acknowledged_by": request.user.username
            }
        }
    )
    
    if result.matched_count == 0:
        return Response({"error": "Alerte non trouvée"}, status=status.HTTP_404_NOT_FOUND)
    
    alert = db.triggered_alerts.find_one({"_id": oid})
    return Response(serialize_triggered_alert(alert))


@extend_schema(tags=["Alerting"], summary="Marquer une alerte comme résolue",
               responses={200: schema.TriggeredAlertResponse, 404: schema.Error, 401: schema.Error})
@api_view(["POST"])
@permission_classes([role_required("admin", "analyste")])
def resolve_alert(request, alert_id):
    """Marque une alerte comme résolue"""
    try:
        oid = ObjectId(alert_id)
    except Exception:
        return Response({"error": "ID invalide"}, status=status.HTTP_400_BAD_REQUEST)
    
    result = db.triggered_alerts.update_one(
        {"_id": oid},
        {
            "$set": {
                "status": "resolved",
                "resolved_at": datetime.now(timezone.utc),
                "resolved_by": request.user.username
            }
        }
    )
    
    if result.matched_count == 0:
        return Response({"error": "Alerte non trouvée"}, status=status.HTTP_404_NOT_FOUND)
    
    alert = db.triggered_alerts.find_one({"_id": oid})
    return Response(serialize_triggered_alert(alert))


@extend_schema(tags=["Alerting"], summary="Mettre une alerte en pause (snooze)",
               request=schema.SnoozeAlertRequest,
               responses={200: schema.TriggeredAlertResponse, 404: schema.Error, 401: schema.Error})
@api_view(["POST"])
@permission_classes([role_required("admin", "analyste")])
def snooze_alert(request, alert_id):
    """Met une alerte en pause pour une durée déterminée"""
    try:
        oid = ObjectId(alert_id)
    except Exception:
        return Response({"error": "ID invalide"}, status=status.HTTP_400_BAD_REQUEST)
    
    # Durée en minutes (par défaut 60)
    minutes = request.data.get("minutes", 60)
    from datetime import timedelta
    snoozed_until = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    
    result = db.triggered_alerts.update_one(
        {"_id": oid},
        {
            "$set": {
                "status": "snoozed",
                "snoozed_until": snoozed_until
            }
        }
    )
    
    if result.matched_count == 0:
        return Response({"error": "Alerte non trouvée"}, status=status.HTTP_404_NOT_FOUND)
    
    alert = db.triggered_alerts.find_one({"_id": oid})
    return Response(serialize_triggered_alert(alert))


@extend_schema(tags=["Alerting"], summary="Ajouter un commentaire à une alerte",
               request=schema.CommentRequest,
               responses={200: schema.TriggeredAlertResponse, 404: schema.Error, 401: schema.Error})
@api_view(["POST"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def add_alert_comment(request, alert_id):
    """Ajoute un commentaire à une alerte"""
    try:
        oid = ObjectId(alert_id)
    except Exception:
        return Response({"error": "ID invalide"}, status=status.HTTP_400_BAD_REQUEST)
    
    text = request.data.get("text", "").strip()
    if not text:
        return Response({"error": "Le commentaire ne peut pas être vide"},
                       status=status.HTTP_400_BAD_REQUEST)
    
    comment = {
        "user": request.user.username,
        "text": text,
        "created_at": datetime.now(timezone.utc)
    }
    
    result = db.triggered_alerts.update_one(
        {"_id": oid},
        {"$push": {"comments": comment}}
    )
    
    if result.matched_count == 0:
        return Response({"error": "Alerte non trouvée"}, status=status.HTTP_404_NOT_FOUND)
    
    alert = db.triggered_alerts.find_one({"_id": oid})
    return Response(serialize_triggered_alert(alert))


@extend_schema(tags=["Alerting"], summary="Statistiques des alertes",
               responses={200: schema.AlertStatsResponse, 401: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def alert_statistics(request):
    """Retourne des statistiques sur les alertes"""
    from datetime import timedelta
    
    now = datetime.now(timezone.utc)
    last_24h = now - timedelta(hours=24)
    last_7d = now - timedelta(days=7)
    
    # Compteurs
    stats = {
        "total_rules": db.alert_rules.count_documents({}),
        "active_rules": db.alert_rules.count_documents({"enabled": True}),
        "total_alerts": db.triggered_alerts.count_documents({}),
        "alerts_24h": db.triggered_alerts.count_documents({"triggered_at": {"$gte": last_24h}}),
        "alerts_7d": db.triggered_alerts.count_documents({"triggered_at": {"$gte": last_7d}}),
        "active_alerts": db.triggered_alerts.count_documents({"status": "active"}),
        "by_severity": {},
        "by_status": {},
        "top_triggered_rules": []
    }
    
    # Par gravité
    for severity in ["low", "medium", "high", "critical"]:
        stats["by_severity"][severity] = db.triggered_alerts.count_documents({"severity": severity})
    
    # Par statut
    for status_val in ["active", "acknowledged", "resolved", "snoozed"]:
        stats["by_status"][status_val] = db.triggered_alerts.count_documents({"status": status_val})
    
    # Top 5 des règles les plus déclenchées
    pipeline = [
        {"$match": {"triggered_at": {"$gte": last_7d}}},
        {"$group": {"_id": "$rule_id", "count": {"$sum": 1}, "rule_name": {"$first": "$rule_name"}}},
        {"$sort": {"count": -1}},
        {"$limit": 5}
    ]
    top_rules = list(db.triggered_alerts.aggregate(pipeline))
    stats["top_triggered_rules"] = [
        {"rule_name": r["rule_name"], "count": r["count"]}
        for r in top_rules
    ]
    
    return Response(stats)


@extend_schema(tags=["Metrics"], summary="Métriques temps réel",
               responses={200: schema.LiveMetricsSchema, 401: schema.Error})
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def get_live_metrics(request):
    """Récupère les métriques temps réel stockées par le streaming worker"""
    try:
        import redis
        from django.conf import settings
        
        redis_url = settings.REDIS_URL or "redis://redis:6379/0"
        redis_client = redis.from_url(redis_url, decode_responses=True)
        
        # Récupérer les métriques du Redis
        metrics_json = redis_client.get("live_metrics")
        
        if not metrics_json:
            # Métriques par défaut en attente
            return Response({
                "logs_per_second": 0,
                "errors_per_minute": 0,
                "logs_last_minute": 0,
                "connected_users": 0,
                "timestamp": datetime.now(timezone.utc).isoformat()
            })
        
        import json
        metrics = json.loads(metrics_json)
        return Response(metrics)
    
    except Exception as e:
        logger.error(f"Erreur récupération métriques : {e}")
        return Response({
            "logs_per_second": 0,
            "errors_per_minute": 0,
            "logs_last_minute": 0,
            "connected_users": 0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "error": str(e)
        }, status=200)
