"""Gestion des comptes de l'application (réservée à l'admin)."""
import json
import re
from datetime import datetime, timezone

from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import translation
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from logs.auth import db, role_required
from logs.authentication import r

ROLES = ("admin", "analyste", "lecteur")
USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,29}")


def error(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"error": message}, status=code)


def password_error(password, username):
    """Message d'erreur si le mot de passe est trop faible, sinon None"""
    if not isinstance(password, str):
        return "Mot de passe manquant."
    if username.lower() in password.lower():
        return "Le mot de passe ne doit pas contenir le nom d'utilisateur."
    try:
        with translation.override("fr"):
            validate_password(password)
    except ValidationError as invalid:
        return " ".join(invalid.messages)
    return None


def close_sessions(username, except_token=None):
    """Déconnecte un utilisateur partout : ses anciens droits ne doivent plus servir"""
    for key in r.scan_iter("session:*"):
        data = r.get(key)
        if data and json.loads(data)["username"] == username and key != f"session:{except_token}":
            r.delete(key)


def as_utc(value):
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


@extend_schema(tags=["Utilisateurs"], summary="Lister ou créer des comptes (admin)",
               request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(["GET", "POST"])
@permission_classes([role_required("admin")])
def users(request):
    if request.method == "GET":
        docs = db.users.find({}, {"password": 0}).sort("username", 1)
        return Response({"users": [{
            "username": doc["username"], "role": doc["role"], "created_by": doc.get("created_by"),
            "created_at": as_utc(doc.get("created_at")), "last_login": as_utc(doc.get("last_login")),
        } for doc in docs]})

    username = str(request.data.get("username", "")).strip().lower()
    role = request.data.get("role")
    if not USERNAME.fullmatch(username):
        return error("Nom d'utilisateur : 3 à 30 caractères (lettres sans accent, chiffres, . _ -).")
    if role not in ROLES:
        return error("Rôle invalide.")
    problem = password_error(request.data.get("password"), username)
    if problem:
        return error(problem)
    if db.users.find_one({"username": username}):
        return error("Ce nom d'utilisateur existe déjà.", status.HTTP_409_CONFLICT)
    db.users.insert_one({
        "username": username, "role": role, "password": make_password(request.data["password"]),
        "created_by": request.user.username, "created_at": datetime.now(timezone.utc),
    })
    return Response({"message": f"Compte {username} créé."}, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Utilisateurs"], summary="Changer le rôle ou le mot de passe, ou supprimer un compte (admin)",
               request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(["PATCH", "DELETE"])
@permission_classes([role_required("admin")])
def user_detail(request, username):
    if not db.users.find_one({"username": username}):
        return error("Compte introuvable.", status.HTTP_404_NOT_FOUND)
    is_self = username == request.user.username

    # Un admin ne peut ni se supprimer ni perdre son rôle : il reste donc toujours au moins un admin
    if request.method == "DELETE":
        if is_self:
            return error("Vous ne pouvez pas supprimer votre propre compte.")
        db.users.delete_one({"username": username})
        close_sessions(username)
        return Response({"message": f"Compte {username} supprimé."})

    changes = {}
    if "role" in request.data:
        if request.data["role"] not in ROLES:
            return error("Rôle invalide.")
        if is_self:
            return error("Vous ne pouvez pas changer votre propre rôle.")
        changes["role"] = request.data["role"]
    if "password" in request.data:
        problem = password_error(request.data["password"], username)
        if problem:
            return error(problem)
        changes["password"] = make_password(request.data["password"])
    if not changes:
        return error("Aucune modification demandée.")
    db.users.update_one({"username": username}, {"$set": changes})
    close_sessions(username, except_token=request.auth if is_self else None)
    return Response({"message": f"Compte {username} modifié."})
