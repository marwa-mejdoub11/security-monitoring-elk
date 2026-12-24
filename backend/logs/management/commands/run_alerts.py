"""
Commande Django pour lancer le worker d'alerting (Module G).
Usage: python manage.py run_alerts
"""
import signal
import threading

from django.core.management.base import BaseCommand

from logs.alert_worker import check_all_rules, start_alert_worker, stop_alert_worker


class Command(BaseCommand):
    help = "Lance le worker d'alerting (vérification des règles et des escalades)"

    def handle(self, *args, **options):
        stop = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.set())
        start_alert_worker()
        check_all_rules()  # première vérification sans attendre une minute
        stop.wait()
        stop_alert_worker()
