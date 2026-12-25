import json
import secrets
from datetime import datetime, timezone

from django.conf import settings
from django.contrib.auth.hashers import check_password
from drf_spectacular.utils import extend_schema
from pymongo import MongoClient
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from logs import schema
from logs.authentication import r

db = MongoClient(settings.MONGO_URI)[settings.MONGO_DB]

MAX_ATTEMPTS = 5
LOCK_SECONDS = 300


def role_required(*roles):
    class RolePermission(BasePermission):
        message = "Rôle insuffisant pour cette action."

        def has_permission(self, request, view):
            user = request.user
            return bool(getattr(user, "is_authenticated", False)) and user.role in roles
    return RolePermission


@extend_schema(tags=["Authentification"], summary="Se connecter", auth=[],
               request=schema.LoginRequest,
               responses={200: schema.LoginResponse, 401: schema.Error, 429: schema.Error})
@api_view(["POST"])
@authentication_classes([])
@permission_classes([])
def login(request):
    username = str(request.data.get("username", "")).strip().lower()
    password = str(request.data.get("password", ""))
    ip = request.META.get("REMOTE_ADDR", "unknown")
    key = f"login_attempts:{ip}"

    if int(r.get(key) or 0) >= MAX_ATTEMPTS:
        return Response({"error": "Trop de tentatives. Réessayez dans 5 minutes."},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)

    user = db.users.find_one({"username": username})
    if not user or not check_password(password, user["password"]):
        r.incr(key)
        r.expire(key, LOCK_SECONDS)
        return Response({"error": "Identifiants invalides."},
                        status=status.HTTP_401_UNAUTHORIZED)

    r.delete(key)
    db.users.update_one({"_id": user["_id"]}, {"$set": {"last_login": datetime.now(timezone.utc)}})
    token = secrets.token_urlsafe(32)
    r.setex(f"session:{token}", settings.SESSION_TTL,
            json.dumps({"username": user["username"], "role": user["role"]}))
    return Response({"token": token, "username": user["username"], "role": user["role"]})


@extend_schema(tags=["Authentification"], summary="Se déconnecter", request=None,
               responses={200: schema.Message, 401: schema.Error})
@api_view(["POST"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def logout(request):
    r.delete(f"session:{request.auth}")
    return Response({"message": "Déconnecté."})