import json

import redis
from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

r = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)


class SessionUser:
    is_authenticated = True

    def __init__(self, username, role):
        self.username = username
        self.role = role


class RedisSessionAuthentication(BaseAuthentication):
    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return None
        token = header[7:]
        data = r.get(f"session:{token}")
        if not data:
            raise AuthenticationFailed("Session invalide ou expirée.")
        info = json.loads(data)
        r.expire(f"session:{token}", settings.SESSION_TTL)
        return SessionUser(info["username"], info["role"]), token

    def authenticate_header(self, request):
        return "Bearer"