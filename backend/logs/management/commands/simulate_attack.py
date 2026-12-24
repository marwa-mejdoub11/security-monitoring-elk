"""
Simule une attaque pour la démonstration : 6 échecs depuis une même IP, puis une connexion réussie.
Le fichier passe par Logstash, comme un vrai import.
Usage: python manage.py simulate_attack [--country Russia]
"""
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Simule une attaque par force brute avec des événements datés de maintenant"

    def add_arguments(self, parser):
        parser.add_argument("--country", default="Russia")

    def handle(self, *args, **options):
        # 203.0.113.0/24 est réservé à la documentation : aucune vraie machine n'est visée
        ip = f"203.0.113.{random.randint(1, 254)}"
        now = datetime.now(timezone.utc)
        statuses = ["failed"] * 6 + ["success"]
        lines = [json.dumps({
            "@timestamp": (now - timedelta(seconds=5 * (len(statuses) - i))).isoformat(),
            "event_id": f"SIM-{uuid.uuid4().hex[:8]}",
            "event_type": "authentication",
            "username": "admin",
            "source_ip": ip,
            "status": state,
            "severity": "high",
            "country": options["country"],
            "message": "Échec de connexion" if state == "failed" else "Connexion réussie",
            "attack_type": "brute_force",
        }, ensure_ascii=False) for i, state in enumerate(statuses)]

        target = Path(settings.UPLOAD_DIR) / f"simulation_{uuid.uuid4().hex[:8]}.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp.replace(target)
        self.stdout.write(self.style.SUCCESS(
            f"Attaque simulée depuis {ip} ({options['country']}) : blocage attendu dans environ 15 secondes."))
