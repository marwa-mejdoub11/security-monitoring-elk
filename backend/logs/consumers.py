"""
WebSocket Consumers pour le streaming temps réel (Django Channels).

Protocole : le premier message du client doit être {"action": "auth", "token": "..."}.
Aucun log ni aucune métrique n'est envoyé avant cette authentification.
"""
import ipaddress
import json
import logging
from datetime import datetime, timezone

from asgiref.sync import sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from elasticsearch import AsyncElasticsearch

from logs import presence
from logs.authentication import r
from logs.security import is_blocked

logger = logging.getLogger(__name__)

FILTER_FIELDS = ("status", "severity", "source_ip")
CLOSE_UNAUTHORIZED = 4401


class AuthenticatedConsumer(AsyncWebsocketConsumer):
    """Base commune : authentification par token de session Redis, puis entrée dans le groupe"""
    group = None
    roles = ()

    async def connect(self):
        self.user = None
        client = self.scope.get("client") or [""]
        if await sync_to_async(is_blocked)(client[0]):
            await self.close()
            return
        await self.accept()

    async def disconnect(self, close_code):
        if self.user:
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        try:
            data = json.loads(text_data or "")
            action = data.get("action")
        except (ValueError, AttributeError):
            await self.send_message("error", message="Format JSON invalide")
            return
        if action == "auth":
            await self.authenticate(str(data.get("token", "")))
        elif not self.user:
            await self.close(code=CLOSE_UNAUTHORIZED)
        elif action == "ping":
            await self.send_message("pong")
        else:
            await self.handle_action(action, data)

    async def authenticate(self, token):
        if self.user:
            return
        session = await sync_to_async(r.get)(f"session:{token}") if token else None
        user = json.loads(session) if session else None
        if not user or user["role"] not in self.roles:
            await self.close(code=CLOSE_UNAUTHORIZED)
            return
        self.user = user
        self.session_key = f"session:{token}"
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.on_authenticated()
        await self.send_message("connection", status="connected")

    async def on_authenticated(self):
        pass

    async def handle_action(self, action, data):
        pass

    async def send_message(self, kind, **content):
        # Compte supprimé, rôle changé ou déconnexion : la session n'existe plus, on ferme le flux
        if self.user and not await sync_to_async(r.expire)(self.session_key, settings.SESSION_TTL):
            await self.close(code=CLOSE_UNAUTHORIZED)
            return
        await self.send(text_data=json.dumps({
            "type": kind, **content, "timestamp": datetime.now(timezone.utc).isoformat()}))


class LiveLogsConsumer(AuthenticatedConsumer):
    """Flux des nouveaux logs, filtré côté serveur (statut, gravité, IP)"""
    group = "live_logs"
    roles = ("admin", "analyste")

    async def connect(self):
        self.filters = {}
        self.es = None
        await super().connect()

    async def disconnect(self, close_code):
        await super().disconnect(close_code)
        if self.es:
            await self.es.close()

    async def handle_action(self, action, data):
        if action == "set_filters":
            await self.set_filters(data.get("filters") or {})
        elif action == "get_recent":
            await self.send_recent_logs(data.get("limit", 50))

    async def set_filters(self, requested):
        filters = {k: str(requested[k]).strip() for k in FILTER_FIELDS if requested.get(k)}
        if filters.get("source_ip"):
            try:
                ipaddress.ip_address(filters["source_ip"])
            except ValueError:
                await self.send_message("error", message="Adresse IP invalide.")
                return
        self.filters = {k: v for k, v in filters.items() if v}
        await self.send_message("filters_updated", filters=self.filters)

    async def send_recent_logs(self, limit):
        """Envoie les derniers logs correspondant aux filtres"""
        try:
            size = min(max(int(limit), 1), 500)
            if self.es is None:
                self.es = AsyncElasticsearch(settings.ES_URL)
            result = await self.es.search(
                index=settings.ES_INDEX,
                query={"bool": {"filter": [{"term": {k: v}} for k, v in self.filters.items()]}},
                size=size,
                sort=[{"@timestamp": "desc"}],
                ignore_unavailable=True,
            )
        except Exception as e:
            logger.error(f"Erreur lors de la récupération des logs récents : {e}")
            await self.send_message("error", message="Impossible de récupérer les logs récents.")
            return
        logs = [{"id": hit["_id"], **hit["_source"]} for hit in result["hits"]["hits"]]
        await self.send_message("recent_logs", logs=logs, count=len(logs))

    async def new_logs(self, event):
        """Appelé quand le worker diffuse un lot de logs sur le groupe live_logs"""
        logs = [log for log in event["logs"] if self.matches(log)]
        if logs:
            await self.send_message("new_logs", logs=logs)

    def matches(self, log):
        return all(str(log.get(k, "")).lower() == v.lower() for k, v in self.filters.items())


class LiveMetricsConsumer(AuthenticatedConsumer):
    """Métriques poussées toutes les 5 secondes par le worker de streaming"""
    group = "live_metrics"
    roles = ("admin", "analyste", "lecteur")

    async def on_authenticated(self):
        await sync_to_async(presence.touch)(r, self.user["username"], self.channel_name)

    async def disconnect(self, close_code):
        await super().disconnect(close_code)
        if self.user:
            await sync_to_async(presence.leave)(r, self.user["username"], self.channel_name)

    async def metrics_update(self, event):
        await self.on_authenticated()  # signe de vie
        await self.send_message("metrics", metrics=event["metrics"])
