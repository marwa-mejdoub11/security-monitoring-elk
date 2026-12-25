"""
Entraîne le modèle et compare ses résultats à la règle des 5 échecs.
Usage: python manage.py evaluate_model
"""
from django.core.management.base import BaseCommand

from logs.anomaly import train_and_evaluate


class Command(BaseCommand):
    help = "Évalue la détection IA sur des entreprises simulées jamais vues par le modèle"

    def handle(self, *args, **options):
        _, results = train_and_evaluate()
        write, days = self.stdout.write, results["test_days"]
        write(f"Entraînement : {results['training_size']} exemples sans étiquettes")
        write(f"Test : {results['test_size']} exemples, {results['model']['attacks']} attaques, "
              f"{days} journées. Seuil : {results['threshold']}/100\n")
        write(f"{'':22}{'Attaques trouvées':>20}{'Fausses alertes par semaine':>30}")
        for key, name in (("rule", "Règle (5 échecs)"), ("model", "Modèle"), ("both", "Les deux ensemble")):
            row = results[key]
            write(f"{name:22}{row['found']:>8} / {row['attacks']} ({row['recall']} %)"
                  f"{7 * row['false_alarms'] / days:>22.1f}")
        write(f"\n{'Type d attaque':22}{'Règle':>12}{'Modèle':>12}")
        for label, row in results["by_attack"].items():
            write(f"{label:22}{row['rule']:>6}/{row['total']}{row['model']:>8}/{row['total']}")
