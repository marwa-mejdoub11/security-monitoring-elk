import os
import sys
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.contrib.auth.hashers import make_password
from pymongo import MongoClient
from django.conf import settings

ROLES = {
    "admin": ("ADMIN_PASSWORD", "admin"),
    "analyste": ("ANALYSTE_PASSWORD", "analyste"),
    "lecteur": ("LECTEUR_PASSWORD", "lecteur"),
}

db = MongoClient(settings.MONGO_URI)[settings.MONGO_DB]
created = []
for username, (env_var, role) in ROLES.items():
    password = os.environ.get(env_var)
    if not password:
        sys.exit(f"Variable manquante : {env_var}")
    db.users.update_one(
        {"username": username},
        {"$set": {"password": make_password(password), "role": role}},
        upsert=True,
    )
    created.append(username)
print("Utilisateurs créés :", created)