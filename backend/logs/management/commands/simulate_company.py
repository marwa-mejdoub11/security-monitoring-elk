"""
Importe 15 jours de trafic d'une entreprise fictive, avec 4 attaques récentes, une de chaque type.
Le fichier passe par Logstash, comme un vrai import. Le type d'attaque est écrit dans attack_type
pour vérifier les résultats, mais le modèle ne le lit jamais.
Usage: python manage.py simulate_company
"""
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand

from logs.simulation import Company


class Command(BaseCommand):
    help = "Simule 15 jours d'activité d'une entreprise et 4 attaques"

    def handle(self, *args, **options):
        company = Company(random.randrange(1_000_000))
        now = datetime.now(ZoneInfo(settings.LOCAL_TIME_ZONE))
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        events = company.traffic(today - timedelta(days=15), 16, attacks_per_day=0)
        events = [event for event in events if event["ts"] < now]

        self.stdout.write("Attaques simulées (à retrouver dans « Détection IA ») :")
        for attack in (company.brute_force, company.slow_brute_force,
                       company.password_spraying, company.stolen_password):
            steps = attack(now)
            # Décale l'attaque pour qu'elle se termine il y a moins de deux heures
            shift = now - timedelta(minutes=random.randint(5, 110)) - steps[-1]["ts"]
            events += [{**step, "ts": step["ts"] + shift} for step in steps]
            self.stdout.write(f"  {steps[0]['ip']:<16}{steps[0]['label']:<18}{len(steps)} tentatives, {steps[0]['country']}")

        lines = [json.dumps({
            "@timestamp": event["ts"].astimezone(timezone.utc).isoformat(),
            "event_id": f"CMP-{uuid.uuid4().hex[:12]}",
            "event_type": "authentication",
            "username": event["username"],
            "source_ip": event["ip"],
            "status": "success" if event["success"] else "failed",
            "severity": "low" if event["success"] else "high",
            "country": event["country"],
            "message": "Connexion réussie" if event["success"] else "Échec de connexion",
            "attack_type": event["label"],
        }, ensure_ascii=False) for event in sorted(events, key=lambda event: event["ts"])]
        target = Path(settings.UPLOAD_DIR) / f"entreprise_{uuid.uuid4().hex[:8]}.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp.replace(target)
        self.stdout.write(self.style.SUCCESS(
            f"{len(lines)} logs créés. Résultat dans « Détection IA » d'ici une à deux minutes."))
