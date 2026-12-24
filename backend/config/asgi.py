"""
ASGI config for config project avec support Django Channels.
Gère à la fois HTTP/HTTPS et WebSocket.
"""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

# Django doit être initialisé AVANT d'importer le code de l'application (consumers, settings)
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from logs.routing import websocket_urlpatterns  # noqa: E402

# L'authentification WebSocket se fait dans logs/consumers.py (token de session Redis)
application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": URLRouter(websocket_urlpatterns),
})
