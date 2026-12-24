"""
Routing WebSocket pour Django Channels.
Définit les URLs WebSocket et leurs consumers associés.
"""
from django.urls import path
from logs.consumers import LiveLogsConsumer, LiveMetricsConsumer

websocket_urlpatterns = [
    path("ws/live-logs/", LiveLogsConsumer.as_asgi()),
    path("ws/live-metrics/", LiveMetricsConsumer.as_asgi()),
]
