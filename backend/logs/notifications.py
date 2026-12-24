"""
Système de notifications multi-canaux pour les alertes.
Supporte : Email, Webhook, Slack, Discord.
"""
import json
import logging
import smtplib
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import List, Dict, Any

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def send_notifications(notification_configs: List[Dict], triggered_alert: Dict, rule: Dict) -> List[Dict]:
    """
    Envoie les notifications pour une alerte déclenchée.
    
    Args:
        notification_configs: Liste des configurations de notifications
        triggered_alert: Alerte déclenchée
        rule: Règle d'alerte
    
    Returns:
        Liste des résultats d'envoi
    """
    results = []
    
    for config in notification_configs:
        channel = config.get("channel")
        channel_config = config.get("config", {})
        
        result = {
            "channel": channel,
            "sent_at": datetime.now(timezone.utc),
            "success": False,
            "error": None
        }
        
        try:
            if channel == "email":
                send_email_notification(channel_config, triggered_alert, rule)
            elif channel == "webhook":
                send_webhook_notification(channel_config, triggered_alert, rule)
            elif channel == "slack":
                send_slack_notification(channel_config, triggered_alert, rule)
            elif channel == "discord":
                send_discord_notification(channel_config, triggered_alert, rule)
            else:
                raise ValueError(f"Canal de notification inconnu : {channel}")
            
            result["success"] = True
            logger.info(f"✅ Notification {channel} envoyée avec succès")
        
        except Exception as e:
            result["error"] = str(e)
            logger.error(f"❌ Erreur lors de l'envoi de la notification {channel} : {e}")
        
        results.append(result)
    
    return results


def send_email_notification(config: Dict, alert: Dict, rule: Dict):
    """Envoie une notification par email"""
    smtp_host = config.get("smtp_host", settings.EMAIL_HOST)
    smtp_port = config.get("smtp_port", settings.EMAIL_PORT)
    smtp_user = config.get("smtp_user", settings.EMAIL_HOST_USER)
    smtp_password = config.get("smtp_password", settings.EMAIL_HOST_PASSWORD)
    from_email = config.get("from_email", settings.EMAIL_FROM or smtp_user)
    to_emails = config.get("to_emails", [])
    
    if not to_emails:
        raise ValueError("Aucune adresse email de destination configurée")
    
    # Créer le message
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"🚨 [{alert['severity'].upper()}] {rule['name']}"
    msg["From"] = from_email
    msg["To"] = ", ".join(to_emails)
    
    # Contenu texte
    text = f"""
Alerte de sécurité déclenchée
==============================

Règle : {rule['name']}
Gravité : {alert['severity'].upper()}
Heure : {alert.get('triggered_at', datetime.now(timezone.utc)).strftime('%Y-%m-%d %H:%M:%S UTC')}

Condition remplie :
- Valeur détectée : {alert['condition_met']['value']}
- Seuil configuré : {alert['condition_met']['operator']} {alert['condition_met']['threshold']}

Description :
{rule.get('description', 'Aucune description')}

Nombre d'événements affectés : {len(alert.get('affected_logs', []))}

---
Accédez au dashboard pour plus de détails.
    """.strip()
    
    # Contenu HTML
    severity_color = {
        "low": "#3498db",
        "medium": "#f39c12",
        "high": "#e74c3c",
        "critical": "#c0392b"
    }.get(alert['severity'], "#95a5a6")
    
    html = f"""
<html>
<head>
    <style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
        .header {{ background-color: {severity_color}; color: white; padding: 20px; border-radius: 5px; }}
        .content {{ padding: 20px; background-color: #f8f9fa; border-radius: 5px; margin-top: 20px; }}
        .label {{ font-weight: bold; color: #555; }}
        .value {{ color: #000; }}
        .logs {{ background-color: #fff; padding: 10px; border-left: 4px solid {severity_color}; margin-top: 10px; }}
        .footer {{ margin-top: 20px; font-size: 12px; color: #777; }}
    </style>
</head>
<body>
    <div class="header">
        <h2>🚨 Alerte de sécurité déclenchée</h2>
        <p><strong>{rule['name']}</strong></p>
    </div>
    
    <div class="content">
        <p><span class="label">Gravité :</span> <span class="value" style="color: {severity_color};">{alert['severity'].upper()}</span></p>
        <p><span class="label">Heure :</span> <span class="value">{alert.get('triggered_at', datetime.now(timezone.utc)).strftime('%Y-%m-%d %H:%M:%S UTC')}</span></p>
        
        <h3>Condition remplie</h3>
        <p><span class="label">Valeur détectée :</span> {alert['condition_met']['value']}</p>
        <p><span class="label">Seuil configuré :</span> {alert['condition_met']['operator']} {alert['condition_met']['threshold']}</p>
        
        <h3>Description</h3>
        <p>{rule.get('description', 'Aucune description')}</p>
        
        <h3>Événements affectés</h3>
        <p>Nombre total : {len(alert.get('affected_logs', []))}</p>
        
        <div class="logs">
            <h4>Exemples de logs :</h4>
            {''.join([f"<p><code>{log.get('message', str(log))}</code></p>" for log in alert.get('affected_logs', [])[:3]])}
        </div>
    </div>
    
    <div class="footer">
        <p>Security Monitoring ELK - Accédez au dashboard pour plus de détails.</p>
    </div>
</body>
</html>
    """.strip()
    
    # Attacher les parties
    part1 = MIMEText(text, "plain")
    part2 = MIMEText(html, "html")
    msg.attach(part1)
    msg.attach(part2)
    
    # Envoyer
    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
        if settings.EMAIL_USE_TLS:
            server.starttls()
        if smtp_user and smtp_password:
            server.login(smtp_user, smtp_password)
        server.send_message(msg)


def send_webhook_notification(config: Dict, alert: Dict, rule: Dict):
    """Envoie une notification via webhook générique"""
    url = config.get("url")
    if not url:
        raise ValueError("URL du webhook non configurée")
    
    # Payload JSON
    payload = {
        "alert_id": str(alert.get("_id", "")),
        "rule_name": rule["name"],
        "severity": alert["severity"],
        "status": alert["status"],
        "triggered_at": alert.get("triggered_at", datetime.now(timezone.utc)).isoformat(),
        "condition": alert["condition_met"],
        "description": rule.get("description", ""),
        "affected_logs_count": len(alert.get("affected_logs", []))
    }
    
    # Headers personnalisés
    headers = config.get("headers", {})
    headers.setdefault("Content-Type", "application/json")
    
    # Méthode HTTP
    method = config.get("method", "POST").upper()
    
    # Envoi
    if method == "POST":
        response = requests.post(url, json=payload, headers=headers, timeout=10)
    elif method == "PUT":
        response = requests.put(url, json=payload, headers=headers, timeout=10)
    else:
        raise ValueError(f"Méthode HTTP non supportée : {method}")
    
    response.raise_for_status()


def send_slack_notification(config: Dict, alert: Dict, rule: Dict):
    """Envoie une notification vers Slack"""
    webhook_url = config.get("webhook_url")
    if not webhook_url:
        raise ValueError("URL du webhook Slack non configurée")
    
    # Couleur selon la gravité
    color = {
        "low": "#36a64f",      # vert
        "medium": "#ff9900",   # orange
        "high": "#ff0000",     # rouge
        "critical": "#8b0000"  # rouge foncé
    }.get(alert['severity'], "#808080")
    
    # Construire le message Slack
    payload = {
        "username": "Security Monitor",
        "icon_emoji": ":rotating_light:",
        "attachments": [
            {
                "color": color,
                "title": f"🚨 {rule['name']}",
                "text": rule.get("description", ""),
                "fields": [
                    {
                        "title": "Gravité",
                        "value": alert['severity'].upper(),
                        "short": True
                    },
                    {
                        "title": "Statut",
                        "value": alert['status'],
                        "short": True
                    },
                    {
                        "title": "Condition",
                        "value": f"{alert['condition_met']['value']} {alert['condition_met']['operator']} {alert['condition_met']['threshold']}",
                        "short": True
                    },
                    {
                        "title": "Événements",
                        "value": str(len(alert.get('affected_logs', []))),
                        "short": True
                    }
                ],
                "footer": "Security Monitoring ELK",
                "ts": int(alert.get("triggered_at", datetime.now(timezone.utc)).timestamp())
            }
        ]
    }
    
    # Envoi
    response = requests.post(webhook_url, json=payload, timeout=10)
    response.raise_for_status()


def send_discord_notification(config: Dict, alert: Dict, rule: Dict):
    """Envoie une notification vers Discord"""
    webhook_url = config.get("webhook_url")
    if not webhook_url:
        raise ValueError("URL du webhook Discord non configurée")
    
    # Couleur selon la gravité (format décimal)
    color = {
        "low": 3066993,      # vert
        "medium": 16750592,  # orange
        "high": 16711680,    # rouge
        "critical": 9109504  # rouge foncé
    }.get(alert['severity'], 8421504)
    
    # Construire le message Discord
    payload = {
        "username": "Security Monitor",
        "avatar_url": "https://cdn-icons-png.flaticon.com/512/564/564619.png",
        "embeds": [
            {
                "title": f"🚨 {rule['name']}",
                "description": rule.get("description", "Alerte de sécurité déclenchée"),
                "color": color,
                "fields": [
                    {
                        "name": "Gravité",
                        "value": alert['severity'].upper(),
                        "inline": True
                    },
                    {
                        "name": "Statut",
                        "value": alert['status'],
                        "inline": True
                    },
                    {
                        "name": "Condition remplie",
                        "value": f"`{alert['condition_met']['value']} {alert['condition_met']['operator']} {alert['condition_met']['threshold']}`",
                        "inline": False
                    },
                    {
                        "name": "Événements affectés",
                        "value": str(len(alert.get('affected_logs', []))),
                        "inline": True
                    }
                ],
                "timestamp": alert.get("triggered_at", datetime.now(timezone.utc)).isoformat(),
                "footer": {
                    "text": "Security Monitoring ELK"
                }
            }
        ]
    }
    
    # Envoi
    response = requests.post(webhook_url, json=payload, timeout=10)
    response.raise_for_status()


def test_notification(channel: str, config: Dict) -> Dict[str, Any]:
    """
    Teste une configuration de notification.
    
    Args:
        channel: Type de canal (email, webhook, slack, discord)
        config: Configuration du canal
    
    Returns:
        Dict avec success et message/error
    """
    # Créer une alerte de test
    test_alert = {
        "_id": "test",
        "severity": "low",
        "status": "active",
        "triggered_at": datetime.now(timezone.utc),
        "condition_met": {
            "value": 10,
            "threshold": 5,
            "operator": ">"
        },
        "affected_logs": [
            {"message": "Test log 1", "@timestamp": datetime.now(timezone.utc).isoformat()},
            {"message": "Test log 2", "@timestamp": datetime.now(timezone.utc).isoformat()}
        ]
    }
    
    test_rule = {
        "name": "Test de notification",
        "description": "Ceci est un test de notification du système d'alerting."
    }
    
    try:
        if channel == "email":
            send_email_notification(config, test_alert, test_rule)
        elif channel == "webhook":
            send_webhook_notification(config, test_alert, test_rule)
        elif channel == "slack":
            send_slack_notification(config, test_alert, test_rule)
        elif channel == "discord":
            send_discord_notification(config, test_alert, test_rule)
        else:
            return {"success": False, "error": f"Canal inconnu : {channel}"}
        
        return {"success": True, "message": f"Notification de test envoyée avec succès sur {channel}"}
    
    except Exception as e:
        return {"success": False, "error": str(e)}
