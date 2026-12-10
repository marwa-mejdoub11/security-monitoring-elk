from django.contrib import admin
from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from logs.views import upload_file
from logs.api import search_logs, list_files, stats
from logs.auth import login, logout

urlpatterns = [
    path("admin/", admin.site.urls),
    path("upload", upload_file),
    path("logs", search_logs),
    path("files", list_files),
    path("stats", stats),
    path("login", login),
    path("logout", logout),
    path("schema", SpectacularAPIView.as_view(), name="schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="schema")),
]