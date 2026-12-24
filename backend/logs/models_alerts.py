"""
Modèles de données pour le système d'alerting.
Utilisés pour la validation et la documentation API.
"""
from datetime import datetime
from enum import Enum
from typing import Optional, Dict, Any, List


class AlertSeverity(str, Enum):
    """Niveaux de gravité des alertes"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AlertStatus(str, Enum):
    """États possibles d'une alerte"""
    ACTIVE = "active"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    SNOOZED = "snoozed"


class ConditionType(str, Enum):
    """Types de conditions d'alerte"""
    THRESHOLD = "threshold"  # Seuil numérique (ex: > 100 erreurs)
    PATTERN = "pattern"  # Pattern regex
    SILENCE = "silence"  # Absence de logs
    ANOMALY = "anomaly"  # Anomalie détectée


class NotificationChannel(str, Enum):
    """Canaux de notification"""
    EMAIL = "email"
    WEBHOOK = "webhook"
    SLACK = "slack"
    DISCORD = "discord"


class AlertRule:
    """
    Règle d'alerte - Définit les conditions de déclenchement.
    
    Structure MongoDB:
    {
        "_id": ObjectId,
        "name": str,
        "description": str,
        "enabled": bool,
        "severity": str (low|medium|high|critical),
        "condition": {
            "type": str (threshold|pattern|silence|anomaly),
            "field": str,  # Champ Elasticsearch à surveiller
            "operator": str,  # >, <, >=, <=, ==, !=, regex, missing
            "value": Any,  # Valeur de comparaison
            "time_window": int  # Fenêtre temporelle en minutes
        },
        "query": dict,  # Requête Elasticsearch (Query DSL)
        "notifications": [
            {
                "channel": str (email|webhook|slack|discord),
                "config": dict  # Configuration spécifique au canal
            }
        ],
        "cooldown_minutes": int,  # Temps minimum entre 2 alertes
        "last_triggered": datetime,
        "trigger_count": int,
        "created_by": str,
        "created_at": datetime,
        "updated_at": datetime
    }
    """
    pass


class TriggeredAlert:
    """
    Alerte déclenchée - Instance d'une règle qui a été activée.
    
    Structure MongoDB:
    {
        "_id": ObjectId,
        "rule_id": ObjectId,  # Référence vers la règle
        "rule_name": str,
        "severity": str,
        "status": str (active|acknowledged|resolved|snoozed),
        "triggered_at": datetime,
        "acknowledged_at": datetime,
        "acknowledged_by": str,
        "resolved_at": datetime,
        "resolved_by": str,
        "snoozed_until": datetime,
        "condition_met": {
            "value": Any,  # Valeur qui a déclenché l'alerte
            "threshold": Any,  # Seuil configuré
            "count": int  # Nombre d'événements
        },
        "affected_logs": [dict],  # Logs concernés (5 premiers)
        "notifications_sent": [
            {
                "channel": str,
                "sent_at": datetime,
                "success": bool,
                "error": str
            }
        ],
        "comments": [
            {
                "user": str,
                "text": str,
                "created_at": datetime
            }
        ]
    }
    """
    pass


class EscalationLevel:
    """
    Niveau d'escalation automatique.
    
    Structure MongoDB:
    {
        "_id": ObjectId,
        "alert_id": ObjectId,
        "rule_id": ObjectId,
        "level": int (1, 2, 3),
        "escalated_at": datetime,
        "reason": str,  # "not_acknowledged_15min", "not_resolved_1h"
        "notifications_sent": [dict]
    }
    """
    pass


# Schémas de validation pour l'API
ALERT_RULE_SCHEMA = {
    "name": {"type": "string", "required": True, "min_length": 3, "max_length": 100},
    "description": {"type": "string", "max_length": 500},
    "enabled": {"type": "boolean", "default": True},
    "severity": {"type": "string", "allowed": ["low", "medium", "high", "critical"], "required": True},
    "condition": {
        "type": "dict",
        "required": True,
        "schema": {
            "type": {"type": "string", "allowed": ["threshold", "pattern", "silence", "anomaly"], "required": True},
            "field": {"type": "string", "required": True},
            "operator": {"type": "string", "allowed": [">", "<", ">=", "<=", "==", "!=", "regex", "missing"]},
            "value": {"required": True},
            "time_window": {"type": "integer", "min": 1, "max": 1440, "default": 15}
        }
    },
    "query": {"type": "dict", "required": True},
    "notifications": {
        "type": "list",
        "schema": {
            "type": "dict",
            "schema": {
                "channel": {"type": "string", "allowed": ["email", "webhook", "slack", "discord"], "required": True},
                "config": {"type": "dict", "required": True}
            }
        }
    },
    "cooldown_minutes": {"type": "integer", "min": 0, "max": 1440, "default": 15}
}
