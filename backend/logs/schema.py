"""Description OpenAPI de l'API (utilisée par Swagger)."""
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.utils import OpenApiParameter, inline_serializer
from rest_framework import serializers


class RedisSessionScheme(OpenApiAuthenticationExtension):
    target_class = "logs.authentication.RedisSessionAuthentication"
    name = "BearerToken"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer"}


def obj(name, **fields):
    return inline_serializer(name=name, fields=fields)


Error = obj("Erreur", error=serializers.CharField(required=False),
            detail=serializers.CharField(required=False))

LoginRequest = obj("LoginRequest", username=serializers.CharField(), password=serializers.CharField())
LoginResponse = obj("LoginResponse", token=serializers.CharField(),
                    username=serializers.CharField(), role=serializers.CharField())
Message = obj("Message", message=serializers.CharField())

UploadRequest = {
    "multipart/form-data": {
        "type": "object",
        "properties": {"file": {"type": "string", "format": "binary"}},
        "required": ["file"],
    }
}
UploadResponse = obj("UploadResponse", id=serializers.CharField(), filename=serializers.CharField(),
                     total_logs=serializers.IntegerField(), status=serializers.CharField(),
                     preview=serializers.ListField(child=serializers.CharField()))

SearchResponse = obj("SearchResponse", total=serializers.IntegerField(), page=serializers.IntegerField(),
                     size=serializers.IntegerField(), pages=serializers.IntegerField(),
                     message=serializers.CharField(allow_null=True),
                     results=serializers.ListField(child=serializers.DictField()),
                     cached=serializers.BooleanField())

FileItem = obj("Fichier", id=serializers.CharField(), filename=serializers.CharField(),
               file_type=serializers.CharField(), file_size=serializers.IntegerField(),
               upload_date=serializers.DateTimeField(), status=serializers.CharField(),
               total_logs=serializers.IntegerField(), indexed_logs=serializers.IntegerField())
FileList = obj("ListeFichiers", total=serializers.IntegerField(),
               files=serializers.ListField(child=FileItem))

StatsResponse = obj("Statistiques", total_logs=serializers.IntegerField(),
                    failed=serializers.IntegerField(), success=serializers.IntegerField(),
                    success_rate=serializers.FloatField(),
                    by_severity=serializers.DictField(), by_country=serializers.DictField(),
                    top_failed_ips=serializers.ListField(child=serializers.DictField()),
                    per_hour=serializers.ListField(child=serializers.DictField()))


def query(name, description, type=str, **kwargs):
    return OpenApiParameter(name, type, OpenApiParameter.QUERY, description=description, **kwargs)


SEARCH_PARAMETERS = [
    query("q", "Texte libre dans le message"),
    query("ip", "Adresse IP ou plage CIDR"),
    query("status", "Résultat de l'authentification", enum=["success", "failed"]),
    query("severity", "Sévérité, par exemple high ou low"),
    query("country", "Pays, par exemple Tunisia"),
    query("username", "Nom d'utilisateur"),
    query("event_type", "Type d'événement"),
    query("attack_type", "Type d'attaque, par exemple brute_force"),
    query("date_from", "Début de période (ISO 8601)"),
    query("date_to", "Fin de période (ISO 8601)"),
    query("page", "Numéro de page (défaut 1)", int),
    query("size", "Résultats par page (défaut 50, max 100)", int),
]
