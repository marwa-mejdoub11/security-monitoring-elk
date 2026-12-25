"""
Entreprise simulée : trafic d'authentification réaliste, avec des attaques étiquetées.

Sert à entraîner et à évaluer le modèle de détection (logs/anomaly.py), puis à la démonstration.
Les adresses 198.18.0.0/15 sont réservées aux tests : aucune vraie machine n'est concernée.
"""
import random
from datetime import datetime, timedelta

COUNTRIES = ["Tunisia", "France", "Germany"]
FOREIGN = ["Russia", "United States", "Singapore", "Brazil", "Netherlands", "Italy", "Spain"]
FIRST_NAMES = ["sami", "ines", "karim", "leila", "youssef", "nour", "thomas", "julie", "lukas", "anna"]
LAST_NAMES = ["benali", "trabelsi", "dupont", "muller"]
UNKNOWN_USERS = ["root", "test", "administrator", "oracle", "guest", "backup", "postgres", "support"]
NORMAL = "none"


class Company:
    """40 employés avec leurs horaires, leurs adresses et leur pays habituels"""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.used_ips = set()
        self.offices = {country: self.new_ip() for country in COUNTRIES}
        self.employees = [{
            "username": f"{first}.{last}",
            "country": self.rng.choices(COUNTRIES, weights=[60, 25, 15])[0],
            "home_ip": self.new_ip(),
            "start_hour": self.rng.gauss(8.5, 0.8),
            "remote": self.rng.choice([0.1, 0.4, 0.9]),       # part de télétravail
            "typo": self.rng.choice([0.03, 0.08, 0.15]),      # fautes de frappe
            "sessions": self.rng.choice([1, 2, 3]),           # connexions par jour
            "night": self.rng.random() < 0.08,                # équipe de nuit
        } for last in LAST_NAMES for first in FIRST_NAMES]

    def new_ip(self):
        while True:
            ip = f"198.{self.rng.choice([18, 19])}.{self.rng.randrange(256)}.{self.rng.randrange(1, 255)}"
            if ip not in self.used_ips:
                self.used_ips.add(ip)
                return ip

    @staticmethod
    def event(ts, ip, username, success, country, label=NORMAL):
        return {"ts": ts, "ip": ip, "username": username, "success": success, "country": country, "label": label}

    # --- Trafic normal --------------------------------------------------------

    def normal_day(self, day):
        """Une journée de travail, avec les vraies maladresses des employés"""
        rng, events = self.rng, []
        for person in self.employees:
            if rng.random() > (0.1 if day.weekday() >= 5 else 0.92):
                continue
            country = person["country"]
            ip = person["home_ip"] if rng.random() < person["remote"] else self.offices[country]
            if rng.random() < 0.06:
                ip = self.new_ip()                            # téléphone, hôtel, café
            if rng.random() < 0.008:
                country, ip = rng.choice(FOREIGN), self.new_ip()   # déplacement professionnel
            for _ in range(person["sessions"]):
                hour = rng.gauss(22, 1.5) if person["night"] else person["start_hour"] + abs(rng.gauss(0, 3.5))
                ts = day + timedelta(hours=hour, seconds=rng.randrange(3600))
                failures = 1 if rng.random() < person["typo"] else 0
                if rng.random() < 0.01:
                    failures = rng.randint(3, 8)              # mot de passe oublié
                for _ in range(failures):
                    events.append(self.event(ts, ip, person["username"], False, country))
                    ts += timedelta(seconds=rng.randint(8, 60))
                events.append(self.event(ts, ip, person["username"], True, country))
        return events

    # --- Attaques -------------------------------------------------------------

    def brute_force(self, start):
        """Rapide : beaucoup d'essais sur un seul compte"""
        ip, country = self.new_ip(), self.rng.choice(FOREIGN + COUNTRIES)
        target, step = self.rng.choice(["admin", "root", self.pick()]), self.rng.randint(2, 40)
        return [self.event(start + timedelta(seconds=i * step), ip, target, False, country, "brute_force")
                for i in range(self.rng.randint(8, 80))]

    def slow_brute_force(self, start):
        """Lente : un essai toutes les 5 à 30 minutes, sous le seuil de la règle"""
        ip, country, target = self.new_ip(), self.rng.choice(FOREIGN + COUNTRIES), self.pick()
        gap = self.rng.uniform(5, 30)
        return [self.event(start + timedelta(minutes=i * gap * self.rng.uniform(0.95, 1.05)), ip, target, False,
                           country, "slow_brute_force") for i in range(self.rng.randint(8, 30))]

    def password_spraying(self, start):
        """Le même mot de passe essayé une fois sur beaucoup de comptes"""
        ip, country = self.new_ip(), self.rng.choice(FOREIGN + COUNTRIES)
        targets = self.rng.sample([p["username"] for p in self.employees], self.rng.randint(8, 25))
        targets += self.rng.sample(UNKNOWN_USERS, self.rng.randint(0, 4))
        gap = self.rng.uniform(4, 15)
        return [self.event(start + timedelta(minutes=i * gap * self.rng.uniform(0.7, 1.3)), ip, name, False,
                           country, "password_spraying") for i, name in enumerate(targets)]

    def stolen_password(self, start):
        """Compte volé : un ou deux échecs, puis une réussite depuis un pays inhabituel"""
        person = self.rng.choice(self.employees)
        ip = self.new_ip()
        country = self.rng.choice([c for c in FOREIGN + COUNTRIES if c != person["country"]])
        results = [False] * self.rng.randint(0, 2) + [True]
        return [self.event(start + timedelta(minutes=i), ip, person["username"], ok, country, "stolen_password")
                for i, ok in enumerate(results)]

    def pick(self):
        return self.rng.choice(self.employees)["username"]

    # --- Assemblage -----------------------------------------------------------

    def traffic(self, first_day: datetime, days, attacks_per_day=0.6):
        """Trafic de plusieurs jours, avec en moyenne attacks_per_day attaques de chaque type"""
        events = []
        for number in range(days):
            day = first_day + timedelta(days=number)
            events += self.normal_day(day)
            for attack in (self.brute_force, self.slow_brute_force, self.password_spraying, self.stolen_password):
                if self.rng.random() < attacks_per_day:
                    events += attack(day + timedelta(seconds=self.rng.randrange(86_400)))
        return sorted(events, key=lambda event: event["ts"])
