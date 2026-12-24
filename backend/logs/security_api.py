"""API REST de la page Sécurité : IP bloquées et politique de détection."""
from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response

from logs import security
from logs.auth import role_required

NUMERIC_LIMITS = {"max_failures": (2, 1000), "window_minutes": (1, 1440), "block_minutes": (1, 525_600)}


class ReadAllWriteAnalyst(role_required("admin", "analyste", "lecteur")):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.method in SAFE_METHODS or request.user.role in ("admin", "analyste"))


class ReadAllWriteAdmin(role_required("admin", "analyste", "lecteur")):
    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.method in SAFE_METHODS or request.user.role == "admin")


def bad_request(message):
    return Response({"error": message}, status=status.HTTP_400_BAD_REQUEST)


def serialize(doc):
    return {"ip": doc["_id"], "reason": doc["reason"], "blocked_by": doc["blocked_by"],
            "failures": doc.get("failures"), "blocked_at": doc["blocked_at"].isoformat(),
            "expires_at": doc["expires_at"].isoformat()}


@extend_schema(tags=["Sécurité"], summary="Lister (tous) ou bloquer une IP (admin, analyste)",
               request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(["GET", "POST"])
@permission_classes([ReadAllWriteAnalyst])
def blocked_ips(request):
    if request.method == "POST":
        ip = security.normalize_ip(request.data.get("ip", ""))
        if not ip:
            return bad_request("Adresse IP invalide.")
        if security.is_protected(ip):
            return bad_request("Cette adresse est protégée (réseau local ou Docker).")
        reason = str(request.data.get("reason", "")).strip()[:200] or "Blocage manuel"
        security.block_ip(ip, security.get_policy()["block_minutes"], reason, request.user.username)
        return Response({"message": f"{ip} bloquée."}, status=status.HTTP_201_CREATED)
    docs = security.list_blocked()
    return Response({"total": len(docs), "blocked": [serialize(doc) for doc in docs]})


@extend_schema(tags=["Sécurité"], summary="Débloquer une IP (admin, analyste)", responses=OpenApiTypes.OBJECT)
@api_view(["DELETE"])
@permission_classes([role_required("admin", "analyste")])
def unblock(request, ip):
    ip = security.normalize_ip(ip)
    if not ip or not security.unblock_ip(ip, request.user.username):
        return Response({"error": "Cette IP n'est pas bloquée."}, status=status.HTTP_404_NOT_FOUND)
    return Response({"message": f"{ip} débloquée."})


def known_countries():
    """Pays déjà présents dans les logs, pour les proposer dans l'interface"""
    try:
        res = security.es.search(index=settings.ES_INDEX, size=0,
                                 aggs={"c": {"terms": {"field": "country", "size": 250}}})
        return sorted(bucket["key"] for bucket in res["aggregations"]["c"]["buckets"])
    except Exception:
        return []


def clean_list(value):
    if not isinstance(value, list):
        return None
    return list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))


@extend_schema(tags=["Sécurité"], summary="Lire (tous) ou modifier la politique (admin)",
               request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(["GET", "PUT"])
@permission_classes([ReadAllWriteAdmin])
def policy(request):
    if request.method == "PUT":
        new_policy = {}
        for field, (low, high) in NUMERIC_LIMITS.items():
            value = request.data.get(field)
            if type(value) is not int or not low <= value <= high:
                return bad_request(f"{field} doit être un entier entre {low} et {high}.")
            new_policy[field] = value
        for field in ("allowed_countries", "emails"):
            new_policy[field] = clean_list(request.data.get(field))
            if new_policy[field] is None:
                return bad_request(f"{field} doit être une liste.")
        if not new_policy["allowed_countries"]:
            return bad_request("Autorisez au moins un pays.")
        if any("@" not in email for email in new_policy["emails"]):
            return bad_request("Adresse email invalide.")
        security.save_policy(new_policy, request.user.username)
    return Response({**security.get_policy(), "known_countries": known_countries()})
