# 🛡️ Security Monitoring ELK

Plateforme de surveillance et d'analyse de sécurité basée sur la stack ELK (Elasticsearch, Logstash, Kibana) avec interface web Django/React.

## ✨ Fonctionnalités

### 🔍 Core Features
- **Authentification multi-rôles** : Admin, Analyste, Lecteur
- **Dashboard temps réel** : Statistiques, graphiques, métriques live
- **Recherche avancée** : Filtres multiples, pagination, cache Redis
- **Import de logs** : Support CSV, JSON, TXT (jusqu'à 100 Mo)
- **Visualisations Kibana** : Dashboards embarqués
- **API REST** : Documentation Swagger interactive

### ⚠️ Module G : Alerting intelligent (Nouveau !)
- **Règles configurables** : Conditions complexes avec seuils et fenêtres temporelles
- **Vérification automatique** : Worker APScheduler toutes les minutes
- **Notifications multi-canaux** : Email (SMTP), Webhook, Slack, Discord
- **Escalade automatique** : Niveau 1/2/3 avec temporisation (15min, 1h)
- **Interface de gestion** : Création/modification/test des règles en temps réel
- **Actions rapides** : Acknowledge, Resolve, Snooze

### 🛡️ Scénario C : protection automatique
- **Blocage d'IP** : 5 échecs en 15 minutes bloquent l'IP pendant 24 h (valeurs modifiables par l'admin)
- **Pays non autorisés** : chaque connexion crée une alerte pour le SOC (critique si elle a réussi)
- **Application du blocage** : l'API et les WebSockets refusent les IP bloquées (403). Ce n'est pas un pare-feu réseau.
- **Rapport de conformité mensuel** : page « Rapport mensuel », avec export PDF
- **Démonstration** : `docker compose exec backend python manage.py simulate_attack`

### 🧠 Module I : Détection IA
- **Modèle** : Isolation Forest (scikit-learn), 8 mesures par IP sur 24 h, score de 0 à 100 avec ses raisons
- **Entraînement** : au démarrage de `alert-worker`, sur une entreprise simulée (`backend/logs/simulation.py`)
- **Évaluer** : `docker compose exec backend python manage.py evaluate_model`
- **Démonstration** : `docker compose exec backend python manage.py simulate_company`
- **Limite** : résultats mesurés sur des données simulées. Le modèle alerte, il ne bloque jamais seul.

### 📡 Module H : Temps réel (Nouveau !)
- **Logs en direct** : Streaming WebSocket avec Django Channels
- **Métriques live** : logs/s, erreurs/min, utilisateurs connectés
- **Filtres dynamiques** : IP, statut, gravité appliqués côté serveur
- **Buffer configurable** : 50/100/200/500 logs avec pause/resume
- **Export CSV** : Sauvegarde des logs capturés
- **Dashboard animé** : Sparkline et graphiques temps réel

---

## 🏗️ Architecture

```
┌─────────────┐
│   React 19  │  Frontend (Vite + TypeScript)
│  Frontend   │  Port 5173
└──────┬──────┘
       │ HTTP + WebSocket
       ▼
┌─────────────┐
│  Django 5   │  Backend REST API + WebSocket
│   + DRF     │  Port 8000 (Daphne ASGI)
└──────┬──────┘
       │
       ├──────────────┐──────────────┐──────────────┐
       ▼              ▼              ▼              ▼
┌────────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
│Elasticsearch│  │ MongoDB  │  │  Redis   │  │ Logstash │
│   8.15     │  │    7     │  │    7     │  │  8.15    │
└────────────┘  └──────────┘  └──────────┘  └──────────┘
     │                │            │              │
     └─── Logs ───────┴─ Alerts ──┴─ Cache ──────┘
```

**Workers :**
- `alert_worker.py` : vérification des règles chaque minute (conteneur `alert-worker`, `python manage.py run_alerts`)
- `streaming_worker.py` : diffusion WebSocket des nouveaux logs et des métriques (conteneur `streaming-worker`, `python manage.py run_streaming`)

---

## 🚀 Installation

### Prérequis

- **Docker** et **Docker Compose**
- **Python 3.11+** (si installation manuelle)
- **Node.js 20+** (si installation manuelle)

### Démarrage rapide (Docker)

```bash
# 1. Cloner le dépôt
git clone <repo-url>
cd security-monitoring-elk

# 2. Configurer les variables d'environnement
cp .env.example .env
# Éditer .env : changer les mots de passe et remplir SECRET_KEY avec le résultat de
#   python -c "import secrets; print(secrets.token_urlsafe(50))"

# 3. Démarrer tous les services
docker-compose up -d

# 4. Créer les utilisateurs de test
docker exec -it backend python create_users.py

# 4 bis. Importer le tableau de bord Kibana (carte comprise), sur une seule ligne
curl -X POST "http://localhost:5601/api/saved_objects/_import?overwrite=true" -H "kbn-xsrf: true" --form file=@kibana/exports/security-monitoring-dashboard.ndjson

# 5. Accéder à l'application
# Frontend : http://localhost:5173
# Backend API : http://localhost:8000/api
# Swagger : http://localhost:8000/api/docs
# Kibana : http://localhost:5601
```

### Installation manuelle

#### Backend

```bash
cd backend

# Créer un environnement virtuel
python -m venv venv
source venv/bin/activate  # Linux/Mac
# ou : venv\Scripts\activate  # Windows

# Installer les dépendances
pip install -r requirements.txt

# Configurer .env (voir .env.example)
cp ../.env.example ../.env

# Créer les utilisateurs
python create_users.py

# Démarrer avec Daphne (ASGI pour WebSocket)
daphne -b 0.0.0.0 -p 8000 config.asgi:application

# Terminal séparé : Worker de streaming (Module H)
python manage.py run_streaming

# Terminal séparé : Worker d'alerting (Module G)
python manage.py run_alerts
```

#### Frontend

```bash
cd frontend

# Installer les dépendances
npm install

# Configurer les variables d'environnement
cp .env.example .env.local
# Éditer .env.local si nécessaire

# Démarrer le serveur de développement
npm run dev
```

#### Services externes

**Elasticsearch :**
```bash
docker run -d --name elasticsearch \
  -p 9200:9200 \
  -e "discovery.type=single-node" \
  -e "xpack.security.enabled=false" \
  docker.elastic.co/elasticsearch/elasticsearch:8.15.0
```

**MongoDB :**
```bash
docker run -d --name mongodb \
  -p 27017:27017 \
  mongo:7
```

**Redis :**
```bash
docker run -d --name redis \
  -p 6379:6379 \
  redis:7-alpine
```

**Logstash :**
```bash
docker run -d --name logstash \
  -p 5000:5000 \
  -v $(pwd)/logstash/pipeline:/usr/share/logstash/pipeline \
  -v $(pwd)/logstash/pipelines.yml:/usr/share/logstash/config/pipelines.yml \
  -v $(pwd)/data/uploads:/data/uploads \
  docker.elastic.co/logstash/logstash:8.15.0
```

---

## 🔐 Connexion

### Comptes de démonstration

Les mots de passe sont configurés dans le fichier `.env` :

| Username   | Rôle      | Permissions                                      |
|------------|-----------|--------------------------------------------------|
| `admin`    | Admin     | Tout, dont comptes, règles d'alerte et politique |
| `analyste` | Analyste  | Import, traitement des alertes, blocage d'IP     |
| `lecteur`  | Lecteur   | Lecture seule (recherche, visualisations)        |

L'admin crée les autres comptes dans la page « Utilisateurs ». Relancer `create_users.py` remet ces trois comptes à leur état d'origine.

**Mots de passe par défaut :** Voir `.env` (variables `ADMIN_PASSWORD`, `ANALYSTE_PASSWORD`, `LECTEUR_PASSWORD`)

---

## 📚 Documentation

- **[MODULE_G_H_DOCUMENTATION.md](./MODULE_G_H_DOCUMENTATION.md)** : Documentation complète Modules G & H
- **API Swagger** : http://localhost:8000/api/docs

### Quick Links

- **Dashboard Kibana pré-configuré** : `kibana/exports/security-monitoring-dashboard.ndjson`
- **Pipelines Logstash** : `logstash/pipeline/` (csv.conf, json.conf, txt.conf), avec position des IP (GeoIP)
- **Lignes rejetées par Logstash** : index `security-logs-errors` (texte d'origine et raison dans `tags`)
- **Logs de test** : `data/test-upload.json`

---

## 🧪 Tests

### Test de bout en bout

```bash
# 1. Importer des logs de test
curl -X POST http://localhost:8000/api/upload \
  -H "Authorization: Bearer <token>" \
  -F "file=@data/test-upload.json"

# 2. Vérifier l'indexation Elasticsearch
curl http://localhost:9200/security-logs/_count

# 3. Créer une règle d'alerte (Module G)
curl -X POST http://localhost:8000/api/alerts/rules \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"name":"Force brute","severity":"high","condition":{"type":"threshold","field":"status","operator":">","value":5,"time_window":15},"query":{"match":{"status":"failed"}}}'

# 4. Ouvrir le frontend et tester le streaming (Module H)
# → http://localhost:5173
# → Login → "📡 Logs en temps réel"
```

### Logs et monitoring

```bash
# Vérifier l'état des services
docker-compose ps

# Logs backend Django
docker logs -f backend

# Logs worker streaming
python manage.py run_streaming

# Logs Elasticsearch
curl "http://localhost:9200/_cat/indices?v"

# Logs Redis
redis-cli monitor
```

---

## 🛠️ Configuration

### Variables d'environnement (.env)

```bash
# Sécurité : le backend refuse de démarrer sans clé secrète
SECRET_KEY=
DEBUG=False
ALLOWED_HOSTS=localhost,127.0.0.1,backend

# MongoDB
MONGO_URI=mongodb://localhost:27017
MONGO_DB=security_monitoring

# Elasticsearch
ES_URL=http://localhost:9200

# Redis
REDIS_URL=redis://localhost:6379/0
REDIS_HOST=localhost
REDIS_PORT=6379

# Upload
UPLOAD_DIR=data/uploads

# Utilisateurs
ADMIN_PASSWORD=change-me
ANALYSTE_PASSWORD=change-me
LECTEUR_PASSWORD=change-me

# Email (Module G - Alerting)
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=alerts@company.com
EMAIL_HOST_PASSWORD=your-app-password
EMAIL_FROM=alerts@company.com
```

### Frontend (.env.local)

```bash
VITE_API_URL=http://localhost:8000
VITE_WS_URL=ws://localhost:8000
VITE_KIBANA_URL=http://localhost:5601
```

---

## 📂 Structure du projet

```
security-monitoring-elk/
├── backend/                    # Backend Django
│   ├── config/                 # Configuration Django
│   │   ├── settings.py         # Settings (+ CHANNEL_LAYERS)
│   │   ├── asgi.py             # ASGI config (WebSocket)
│   │   └── urls.py             # URLs principales
│   ├── logs/                   # App principale
│   │   ├── alerts.py           # 🆕 API Alerting (Module G)
│   │   ├── alert_worker.py     # 🆕 Worker APScheduler
│   │   ├── notifications.py    # 🆕 Multi-channel notifications
│   │   ├── models_alerts.py    # 🆕 Modèles MongoDB alertes
│   │   ├── consumers.py        # 🆕 WebSocket Consumers (Module H)
│   │   ├── streaming_worker.py # 🆕 Worker streaming ES
│   │   ├── routing.py          # 🆕 URLs WebSocket
│   │   ├── management/commands/
│   │   │   └── run_streaming.py # 🆕 Commande Django
│   │   ├── api.py              # API REST logs
│   │   ├── auth.py             # Authentification
│   │   └── views.py            # Vues
│   └── requirements.txt        # Dépendances Python
├── frontend/                   # Frontend React
│   ├── src/
│   │   ├── AlertsPage.tsx      # 🆕 Interface alerting
│   │   ├── LiveLogsPage.tsx    # 🆕 Logs temps réel
│   │   ├── LiveMetrics.tsx     # 🆕 Métriques dashboard
│   │   ├── App.tsx             # App principale
│   │   ├── api.ts              # Client API
│   │   └── App.css             # Styles
│   └── package.json            # Dépendances npm
├── logstash/                   # Configuration Logstash
│   ├── pipeline/
│   │   ├── csv.conf
│   │   ├── json.conf
│   │   └── txt.conf
│   └── pipelines.yml
├── kibana/                     # Dashboards Kibana
│   └── exports/
│       └── security-monitoring-dashboard.ndjson
├── data/                       # Données
│   ├── uploads/                # Fichiers uploadés
│   └── test-upload.json        # Logs de test
├── .env.example                # Template variables
├── docker-compose.yml          # Orchestration services
├── MODULE_G_H_DOCUMENTATION.md # 🆕 Doc Modules G & H
└── README.md                   # Ce fichier
```

---

## 🚨 Dépannage

### WebSocket ne se connecte pas

**Problème :** "❌ WebSocket déconnecté" dans l'interface

**Solutions :**
1. Vérifier que Daphne est utilisé (pas `runserver`)
2. Vérifier que Redis est accessible : `redis-cli ping`
3. Vérifier `VITE_WS_URL=ws://localhost:8000` dans `frontend/.env.local`

### Worker d'alerting ne démarre pas

**Problème :** Pas de message "✅ Worker d'alerting démarré avec succès" dans `docker compose logs alert-worker`

**Solutions :**
1. Vérifier MongoDB : `mongosh mongodb://localhost:27017`
2. Vérifier les logs Django avec verbosité élevée
3. S'assurer que `MONGO_URI` est correct dans `.env`

### Pas de logs en temps réel

**Problème :** WebSocket connecté mais aucun log

**Solutions :**
1. Lancer le worker : `python manage.py run_streaming`
2. Vérifier qu'ES contient des logs récents
3. Vérifier les logs du worker pour "📤 nouveaux logs diffusés"

### Notifications email ne partent pas

**Problème :** Alerte créée mais pas d'email

**Solutions :**
1. Pour Gmail, créer un "App Password" (pas le mot de passe normal)
2. Vérifier `EMAIL_*` dans `.env`
3. Tester avec : `python -c "from django.core.mail import send_mail; send_mail('Test', 'Body', 'from@ex.com', ['to@ex.com'])"`

---

## 🎓 Critères académiques

Ce projet répond aux exigences du **Mini-Projet ELK** (Semaines 5-6) :

### Scénario C : Sécurité/Authentification ✅
- Import et analyse de logs d'authentification
- Détection des tentatives de force brute
- Visualisations Kibana avancées

### Module G : Alerting ✅ (+5 points)
- Règles configurables avec seuils
- Worker automatique (APScheduler)
- Notifications multi-canaux
- Interface de gestion complète
- Escalade automatique

### Module H : Temps Réel ✅ (+5 points)
- WebSocket bidirectionnel (Django Channels)
- Streaming logs en direct
- Métriques temps réel
- Interface React interactive
- Worker asynchrone

---

## 🤝 Contribution

Projet académique - IT Business School - Décembre 2026

### Équipe
- Architecture backend : Django + ELK
- Architecture frontend : React + TypeScript
- Modules avancés : G (Alerting) + H (Temps Réel)

---

## 📄 Licence

Projet académique - Tous droits réservés

---

## 🔗 Ressources

- **Django Channels** : https://channels.readthedocs.io/
- **Elasticsearch Python** : https://www.elastic.co/guide/en/elasticsearch/client/python-api/current/
- **APScheduler** : https://apscheduler.readthedocs.io/
- **React WebSocket** : https://developer.mozilla.org/en-US/docs/Web/API/WebSocket

---

**Version :** 2.0.0 (avec Modules G & H)  
**Dernière mise à jour :** Décembre 2026
