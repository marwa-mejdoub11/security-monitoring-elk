from django.contrib import admin
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from logs.views import upload_file
from logs.api import export_logs, list_files, log_detail, search_history, search_logs, stats
from logs.auth import login, logout
from logs.alerts import (
    create_alert_rule, list_alert_rules, get_alert_rule, update_alert_rule,
    delete_alert_rule, test_alert_rule, list_triggered_alerts,
    acknowledge_alert, resolve_alert, snooze_alert, add_alert_comment,
    alert_statistics, get_live_metrics
)
from logs.ml_api import detection, update_settings
from logs.reports import monthly_report, monthly_report_pdf
from logs.security_api import blocked_ips, policy, unblock
from logs.users_api import user_detail, users

urlpatterns = [
    path("admin/", admin.site.urls),
    
    # Logs et fichiers
    path("api/upload", upload_file),
    path("api/logs", search_logs),
    path("api/logs/export", export_logs),
    path("api/logs/<str:log_id>", log_detail),
    path("api/search/history", search_history),
    path("api/files", list_files),
    path("api/stats", stats),
    
    # Authentification
    path("api/login", login),
    path("api/logout", logout),
    path("api/users", users),
    path("api/users/<str:username>", user_detail),
    
    # Module G : Alerting
    path("api/alerts/rules", create_alert_rule, name="create_alert_rule"),
    path("api/alerts/rules/list", list_alert_rules, name="list_alert_rules"),
    path("api/alerts/rules/<str:rule_id>", get_alert_rule, name="get_alert_rule"),
    path("api/alerts/rules/<str:rule_id>/update", update_alert_rule, name="update_alert_rule"),
    path("api/alerts/rules/<str:rule_id>/delete", delete_alert_rule, name="delete_alert_rule"),
    path("api/alerts/test", test_alert_rule, name="test_alert_rule"),
    path("api/alerts/triggered", list_triggered_alerts, name="list_triggered_alerts"),
    path("api/alerts/triggered/<str:alert_id>/acknowledge", acknowledge_alert, name="acknowledge_alert"),
    path("api/alerts/triggered/<str:alert_id>/resolve", resolve_alert, name="resolve_alert"),
    path("api/alerts/triggered/<str:alert_id>/snooze", snooze_alert, name="snooze_alert"),
    path("api/alerts/triggered/<str:alert_id>/comment", add_alert_comment, name="add_alert_comment"),
    path("api/alerts/statistics", alert_statistics, name="alert_statistics"),
    path("api/metrics/live", get_live_metrics, name="get_live_metrics"),
    
    # Scénario C : blocage d'IP et pays autorisés
    path("api/security/blocked", blocked_ips, name="blocked_ips"),
    path("api/security/blocked/<str:ip>", unblock, name="unblock_ip"),
    path("api/security/policy", policy, name="security_policy"),
    path("api/ml/detection", detection),
    path("api/ml/settings", update_settings),
    path("api/reports/monthly", monthly_report, name="monthly_report"),
    path("api/reports/monthly/pdf", monthly_report_pdf, name="monthly_report_pdf"),
    
    # Documentation API
    path("api/schema", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs", SpectacularSwaggerView.as_view(url_name="schema")),
]