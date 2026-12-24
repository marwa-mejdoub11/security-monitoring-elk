"""Refuse les requêtes HTTP provenant d'une IP bloquée."""
from django.http import JsonResponse

from logs.security import is_blocked


class BlockedIPMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Toutes les adresses annoncées sont vérifiées : falsifier X-Forwarded-For
        # ne permet donc jamais de contourner un blocage.
        forwarded = request.headers.get("X-Forwarded-For", "").split(",")
        for ip in [request.META.get("REMOTE_ADDR", ""), *forwarded]:
            if is_blocked(ip):
                return JsonResponse({"error": "Adresse IP bloquée pour raisons de sécurité."}, status=403)
        return self.get_response(request)
