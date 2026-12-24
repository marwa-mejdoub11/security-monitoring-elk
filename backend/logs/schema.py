"""
Schémas OpenAPI pour la documentation Swagger
Utilisés par drf-spectacular pour générer la documentation automatique
"""
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.utils import OpenApiParameter, inline_serializer
from rest_framework import serializers


class RedisSessionScheme(OpenApiAuthenticationExtension):
    """Extension pour l'authentification par token Redis"""
    target_class = "logs.authentication.RedisSessionAuthentication"
    name = "BearerToken"

    def get_security_definition(self, auto_schema):
        return {"type": "http", "scheme": "bearer"}


# ============================================================
# Schémas de base
# ============================================================

ErrorSchema = inline_serializer("Error", {
    "error": serializers.CharField(required=False),
    "detail": serializers.CharField(required=False),
})

MessageSchema = inline_serializer("Message", {
    "message": serializers.CharField(),
})

# ============================================================
# Authentification
# ============================================================

LoginRequestSchema = inline_serializer("LoginRequest", {
    "username": serializers.CharField(),
    "password": serializers.CharField(),
})

LoginResponseSchema = inline_serializer("LoginResponse", {
    "token": serializers.CharField(),
    "username": serializers.CharField(),
    "role": serializers.CharField(),
})

# ============================================================
# Upload de fichiers
# ============================================================

UploadResponseSchema = inline_serializer("UploadResponse", {
    "filename": serializers.CharField(),
    "total_logs": serializers.IntegerField(),
})

FileSchema = inline_serializer("File", {
    "id": serializers.CharField(),
    "filename": serializers.CharField(),
    "file_type": serializers.CharField(),
    "upload_date": serializers.DateTimeField(),
    "status": serializers.CharField(),
    "indexed_logs": serializers.IntegerField(),
    "total_logs": serializers.IntegerField(),
    "file_size": serializers.IntegerField(),
})

FilesResponseSchema = inline_serializer("FilesResponse", {
    "files": serializers.ListField(child=serializers.DictField()),
})

# ============================================================
# Statistiques
# ============================================================

StatsResponseSchema = inline_serializer("StatsResponse", {
    "total_logs": serializers.IntegerField(),
    "failed": serializers.IntegerField(),
    "success": serializers.IntegerField(),
    "success_rate": serializers.FloatField(),
    "by_severity": serializers.DictField(),
    "by_country": serializers.DictField(),
})

# ============================================================
# Recherche de logs
# ============================================================

SearchResultSchema = inline_serializer("SearchResult", {
    "id": serializers.CharField(),
    "timestamp": serializers.DateTimeField(),
    "status": serializers.CharField(),
    "source_ip": serializers.CharField(),
    "username": serializers.CharField(),
    "message": serializers.CharField(),
})

SearchResponseSchema = inline_serializer("SearchResponse", {
    "total": serializers.IntegerField(),
    "page": serializers.IntegerField(),
    "pages": serializers.IntegerField(),
    "results": serializers.ListField(child=serializers.DictField()),
    "cached": serializers.BooleanField(),
})

SEARCH_PARAMETERS = [
    OpenApiParameter("q", str, OpenApiParameter.QUERY, description="Texte libre"),
    OpenApiParameter("ip", str, OpenApiParameter.QUERY, description="Adresse IP"),
    OpenApiParameter("status", str, OpenApiParameter.QUERY, description="Statut (failed/success)"),
    OpenApiParameter("severity", str, OpenApiParameter.QUERY, description="Sévérité"),
    OpenApiParameter("country", str, OpenApiParameter.QUERY, description="Pays"),
    OpenApiParameter("date_from", str, OpenApiParameter.QUERY, description="Date début"),
    OpenApiParameter("date_to", str, OpenApiParameter.QUERY, description="Date fin"),
    OpenApiParameter("page", int, OpenApiParameter.QUERY, description="Numéro de page"),
    OpenApiParameter("size", int, OpenApiParameter.QUERY, description="Résultats par page"),
]

# ============================================================
# MODULE G : ALERTING
# ============================================================

AlertRuleSchema = inline_serializer("AlertRule", {
    "id": serializers.CharField(),
    "name": serializers.CharField(),
    "description": serializers.CharField(),
    "enabled": serializers.BooleanField(),
    "severity": serializers.CharField(),
    "created_at": serializers.DateTimeField(),
})

AlertRuleCreateSchema = inline_serializer("AlertRuleCreate", {
    "name": serializers.CharField(),
    "description": serializers.CharField(required=False),
    "enabled": serializers.BooleanField(),
    "severity": serializers.CharField(),
    "conditions": serializers.JSONField(),
    "notification_channels": serializers.ListField(child=serializers.CharField()),
    "notification_config": serializers.DictField(),
})

TriggeredAlertSchema = inline_serializer("TriggeredAlert", {
    "id": serializers.CharField(),
    "rule_id": serializers.CharField(),
    "rule_name": serializers.CharField(),
    "severity": serializers.CharField(),
    "status": serializers.CharField(),
    "triggered_at": serializers.DateTimeField(),
    "acknowledged_at": serializers.DateTimeField(allow_null=True),
    "resolved_at": serializers.DateTimeField(allow_null=True),
})

AlertStatsSchema = inline_serializer("AlertStats", {
    "total_rules": serializers.IntegerField(),
    "active_rules": serializers.IntegerField(),
    "total_alerts": serializers.IntegerField(),
    "alerts_24h": serializers.IntegerField(),
    "active_alerts": serializers.IntegerField(),
    "by_severity": serializers.DictField(),
})

# ============================================================
# MODULE H : TEMPS RÉEL
# ============================================================

LiveLogSchema = inline_serializer("LiveLog", {
    "id": serializers.CharField(),
    "timestamp": serializers.DateTimeField(),
    "status": serializers.CharField(),
    "source_ip": serializers.CharField(),
    "username": serializers.CharField(),
    "message": serializers.CharField(),
})

LiveMetricsSchema = inline_serializer("LiveMetrics", {
    "logs_per_second": serializers.FloatField(),
    "errors_per_minute": serializers.IntegerField(),
    "logs_last_minute": serializers.IntegerField(),
    "connected_users": serializers.IntegerField(),
    "timestamp": serializers.DateTimeField(),
})

# Aliases pour compatibilité avec le code existant
Error = ErrorSchema
Message = MessageSchema
LoginRequest = LoginRequestSchema
LoginResponse = LoginResponseSchema
UploadResponse = UploadResponseSchema
UploadRequest = UploadResponseSchema
SearchResponse = SearchResponseSchema
StatsResponse = StatsResponseSchema
FileList = FilesResponseSchema
AlertRuleCreate = AlertRuleCreateSchema
AlertRule = AlertRuleSchema
AlertRuleResponse = AlertRuleSchema
AlertRuleList = AlertRuleSchema  # List wrapper
TriggeredAlert = TriggeredAlertSchema
TriggeredAlertResponse = TriggeredAlertSchema
AlertStats = AlertStatsSchema
AlertStatsResponse = AlertStatsSchema
LiveLog = LiveLogSchema
LiveMetrics = LiveMetricsSchema
# Additional aliases pour les autres endpoints
AlertRuleUpdate = AlertRuleCreateSchema
TriggeredAlertList = TriggeredAlertSchema
LiveLogMessage = LiveLogSchema
LiveMetricsData = LiveMetricsSchema
AlertTestResponse = AlertRuleSchema
SnoozeAlertRequest = MessageSchema
CommentRequest = MessageSchema
