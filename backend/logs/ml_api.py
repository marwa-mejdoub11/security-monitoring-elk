"""API de la page Détection IA (lecture des résultats calculés par alert-worker)."""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from logs.auth import role_required
from logs.security import db, get_ml_settings, list_blocked


@extend_schema(tags=["Détection IA"], summary="Scores des IP, chronologie et qualité du modèle",
               responses=OpenApiTypes.OBJECT)
@api_view(["GET"])
@permission_classes([role_required("admin", "analyste", "lecteur")])
def detection(request):
    model = db.ml_state.find_one({"_id": "model"}, {"_id": 0})
    latest = db.ml_state.find_one({"_id": "detection"}, {"_id": 0})
    if latest:
        blocked = {doc["_id"] for doc in list_blocked()}
        for result in latest["scores"]:
            result["blocked"] = result["ip"] in blocked
    return Response({"model": model, "detection": latest, "settings": get_ml_settings()})


@extend_schema(tags=["Détection IA"], summary="Régler le seuil et les alertes (admin)",
               request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(["PUT"])
@permission_classes([role_required("admin")])
def update_settings(request):
    threshold, alerts = request.data.get("threshold"), request.data.get("alerts")
    if type(threshold) is not int or not 30 <= threshold <= 100:
        return Response({"error": "Le seuil doit être un entier entre 30 et 100."}, status=400)
    if type(alerts) is not bool:
        return Response({"error": "alerts doit être vrai ou faux."}, status=400)
    db.ml_state.update_one({"_id": "settings"}, {"$set": {
        "threshold": threshold, "alerts": alerts, "updated_by": request.user.username}}, upsert=True)
    return Response(get_ml_settings())
