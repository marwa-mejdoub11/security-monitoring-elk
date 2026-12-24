"""
Worker de streaming temps réel (Module H).
Lit les nouveaux logs indexés dans Elasticsearch et les pousse aux navigateurs
via le Channel Layer Redis (WebSocket), avec les métriques toutes les 5 secondes.
"""
import json
import logging
import signal
import sys
import time
from datetime import datetime, timezone
from typing import Dict, Any

import django
from django.conf import settings

# Setup Django avant d'importer les modèles
django.setup()

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from elasticsearch import Elasticsearch, NotFoundError
import redis

from logs.presence import connected_users

logger = logging.getLogger(__name__)

# Variables globales
running = True
BATCH_SIZE = 200
es_client = None
redis_client = None


def init_clients():
    """Initialise les clients Elasticsearch et Redis"""
    global es_client, redis_client
    
    # Elasticsearch sync
    es_client = Elasticsearch(settings.ES_URL)
    
    # Redis pour stocker les métriques
    redis_url = settings.REDIS_URL or "redis://redis:6379/0"
    redis_client = redis.from_url(redis_url, decode_responses=True)
    
    logger.info("✅ Clients initialisés (ES, Redis)")
    redis_client.ping()


def close_clients():
    """Ferme proprement les connexions"""
    global es_client, redis_client
    
    if es_client:
        es_client.close()
    if redis_client:
        redis_client.close()
    
    logger.info("🔒 Connexions fermées")


def store_metrics_in_redis(metrics):
    """Stocke les métriques dans Redis pour l'API"""
    try:
        redis_client.setex(
            "live_metrics",
            60,  # Expire après 60 secondes
            json.dumps(metrics)
        )
        logger.debug(f"📊 Métriques stockées: {metrics['logs_per_second']} logs/s, {metrics['errors_per_minute']} erreurs/min")
    except Exception as e:
        logger.error(f"Erreur stockage Redis : {e}")


def broadcast(group, message):
    """Envoie un message à tous les navigateurs connectés au groupe WebSocket"""
    async_to_sync(get_channel_layer().group_send)(group, message)


def latest_seq_no():
    """Numéro du dernier document indexé (-1 si l'index est vide ou absent)"""
    try:
        hits = es_client.search(index=settings.ES_INDEX, size=1, sort=[{"_seq_no": "desc"}],
                                source=False)["hits"]["hits"]
    except NotFoundError:
        return -1
    return hits[0]["sort"][0] if hits else -1


def push_new_logs(last_seq_no):
    """
    Pousse les logs indexés depuis last_seq_no et retourne le nouveau repère.

    _seq_no suit l'ordre d'indexation : un fichier importé apparaît donc en direct
    même si ses événements portent une date ancienne (contrairement à @timestamp).
    """
    while True:
        try:
            hits = es_client.search(
                index=settings.ES_INDEX,
                query={"range": {"_seq_no": {"gt": last_seq_no}}},
                size=BATCH_SIZE,
                sort=[{"_seq_no": "asc"}],
            )["hits"]["hits"]
        except NotFoundError:  # index supprimé ou pas encore créé
            return -1
        if hits:
            broadcast("live_logs", {
                "type": "new_logs",
                "logs": [{"id": h["_id"], **h["_source"]} for h in hits],
            })
            last_seq_no = hits[-1]["sort"][0]
        if len(hits) < BATCH_SIZE:
            return last_seq_no


def compute_metrics():
    """Calcule les métriques sur la dernière minute"""
    last_minute = {"range": {"@timestamp": {"gte": "now-1m", "lte": "now"}}}
    try:
        total = es_client.count(index=settings.ES_INDEX, query=last_minute)["count"]
        errors = es_client.count(index=settings.ES_INDEX, query={
            "bool": {"must": [{"term": {"status": "failed"}}, last_minute]}})["count"]
    except NotFoundError:
        total = errors = 0
    return {
        "logs_per_second": round(total / 60, 2),
        "errors_per_minute": errors,
        "logs_last_minute": total,
        "connected_users": connected_users(redis_client),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def poll_elasticsearch_and_metrics():
    """Boucle principale : nouveaux logs chaque seconde, métriques toutes les 5 secondes"""
    logger.info("🔄 Surveillance des nouveaux logs (1s) et des métriques (5s)...")
    last_seq_no = None
    last_metrics_time = 0

    while running:
        try:
            if last_seq_no is None:
                last_seq_no = latest_seq_no()
            last_seq_no = push_new_logs(last_seq_no)
        except Exception as e:
            logger.error(f"❌ Erreur lors de la diffusion des logs : {e}")

        if time.time() - last_metrics_time >= 5:
            last_metrics_time = time.time()
            try:
                metrics = compute_metrics()
                store_metrics_in_redis(metrics)
                broadcast("live_metrics", {"type": "metrics_update", "metrics": metrics})
            except Exception as e:
                logger.error(f"❌ Erreur calcul métriques : {e}")

        time.sleep(1)


def signal_handler(sig, frame):
    """Handler pour arrêt propre"""
    global running
    logger.info("🛑 Signal d'arrêt reçu...")
    running = False


def run_streaming_worker():
    """Fonction pour démarrer le worker"""
    global running
    
    logger.info("🚀 Démarrage du worker de streaming temps réel...")
    
    # Configurer les signaux d'arrêt
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    try:
        # Initialiser les clients
        init_clients()
        
        logger.info("✅ Worker de streaming démarré avec succès")
        
        # Lancer le polling
        poll_elasticsearch_and_metrics()
    
    except Exception as e:
        logger.error(f"❌ Erreur fatale : {e}")
    finally:
        # Fermeture propre
        close_clients()
        logger.info("👋 Worker de streaming arrêté")


if __name__ == "__main__":
    # Configuration du logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )
    
    # Lancer le worker
    run_streaming_worker()
