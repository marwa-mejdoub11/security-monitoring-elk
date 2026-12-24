"""
Commande Django pour lancer le worker de streaming temps réel.
Usage: python manage.py run_streaming
"""
from django.core.management.base import BaseCommand
from logs.streaming_worker import run_streaming_worker


class Command(BaseCommand):
    help = 'Lance le worker de streaming temps réel (WebSocket + métriques)'

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS('🚀 Démarrage du worker de streaming...'))
        run_streaming_worker()
