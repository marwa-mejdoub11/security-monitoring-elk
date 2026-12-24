"""Configuration de l'application logs."""
from django.apps import AppConfig


class LogsConfig(AppConfig):
    # Le worker d'alerting tourne dans son propre conteneur (python manage.py run_alerts).
    # Le démarrer ici le lançait dans chaque processus Django, donc en double.
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'logs'
