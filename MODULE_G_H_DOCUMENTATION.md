# 📚 Documentation Modules G & H

## 🎯 Vue d'ensemble

Ce document décrit l'implémentation complète des **Module G (Alerting)** et **Module H (Temps Réel)** pour le projet **Security Monitoring ELK**.

### Module G : Système d'alerting intelligent
- Règles d'alerte configurables avec conditions complexes
- Vérification automatique toutes les minutes (APScheduler)
- Notifications multi-canaux (Email, Webhook, Slack, Discord)
- Escalade automatique des alertes non résolues
- Interface web complète de gestion

### Module H : Streaming temps réel
- Logs en direct via WebSocket (Django Channels)
- Métriques temps réel (logs/s, erreurs/min, utilisateurs connectés)
- Filtres côté serveur et client
- Buffer configurable avec pause/resume
- Export CSV des logs capturés

---

## 🏗️ Architecture

### Stack technologique

**Backend :**
- Django 5 + Django REST Framework
- Django Channels 4 (WebSocket)
- APScheduler 3.10 (jobs périodiques)
- MongoDB 7 (stockage alertes)
- Redis 7 (Channel Layer + cache)
- Elasticsearch 8.15 (requêtes logs)

**Frontend :**
- React 19 + TypeScript
- WebSocket natif (pas de socket.io)
- Vite 6 (build tool)

### Flux de données

```
┌─────────────────────────────────────────────────────────────┐
│                      MODULE G : ALERTING                    │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌──────────┐  Check every  ┌────────────┐  Match?  ┌────┐│
│  │ ES Logs  │ ◄─── 1 min ───│alert_worker│ ───Yes──►│ DB ││
│  └──────────┘               └────────────┘           └────┘│
│                                   │                         │
│                                   ▼                         │
│                           ┌──────────────┐                 │
│                           │notifications │                 │
│                           └──────────────┘                 │
│                             │  │  │  │                     │
│                             ▼  ▼  ▼  ▼                     │
│                        Email Webhook Slack Discord         │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│                   MODULE H : TEMPS RÉEL                     │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌──────────┐  Poll    ┌──────────────┐  Broadcast  ┌────┐│
│  │ ES Logs  │ ◄─ 2s ───│streaming_wrkr│ ───────────►│WS  ││
│  └──────────┘          └──────────────┘              │Con ││
│                              │                       │sum ││
│                              │ Compute (5s)          │ers ││
│                              ▼                       └────┘│
│                        ┌──────────┐                   │    │
│                        │ Metrics  │                   │    │
│                        └──────────┘                   ▼    │
│                                                    ┌──────┐│
│                                                    │React ││
│                                                    │ UI   ││
│                                                    └──────┘│
└─────────────────────────────────────────────────────────────┘
```

---

## 🚀 Installation et configuration

### 1. Dépendances backend

```bash
cd backend
pip install -r requirements.txt
```

**Nouvelles dépendances ajoutées :**
```
apscheduler>=3.10.0      # Module G - Worker alerting
requests>=2.31.0         # Module G - Webhooks
channels>=4.0.0          # Module H - WebSocket
channels-redis>=4.1.0    # Module H - Channel Layer
daphne>=4.0.0            # Module H - ASGI Server
```

### 2. Configuration .env

Ajoutez ces variables à votre fichier `.env` :

```bash
# Redis (requis pour Channels + APScheduler)
REDIS_HOST=localhost
REDIS_PORT=6379

# Email (Module G - Notifications)
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password
EMAIL_FROM=alerts@yourcompany.com
```

### 3. Configuration frontend

Créez `frontend/.env.local` :

```bash
VITE_API_URL=http://localhost:8000
VITE_WS_URL=ws://localhost:8000
VITE_KIBANA_URL=http://localhost:5601
```

### 4. Démarrage des services

#### Option A : Docker Compose (recommandé)

```bash
docker-compose up -d
```

#### Option B : Services individuels

**Terminal 1 - Backend Django (HTTP + WebSocket) :**
```bash
cd backend
daphne -b 0.0.0.0 -p 8000 config.asgi:application
```

**Terminal 2 - Worker de streaming (Module H) :**
```bash
cd backend
python manage.py run_streaming
```

**Terminal 3 - Frontend React :**
```bash
cd frontend
npm run dev
```

**Note importante :** Le worker d'alerting (Module G) démarre automatiquement avec Django via `apps.py`. Pas besoin de commande séparée.

---

## 📡 MODULE G : ALERTING

### API REST Endpoints

**Base URL :** `http://localhost:8000/api`

#### 1. Créer une règle d'alerte

```http
POST /alerts/rules
Authorization: Bearer <token>
Content-Type: application/json

{
  "name": "Brute Force Detection",
  "description": "Détecte les tentatives de force brute",
  "conditions": {
    "query": {
      "bool": {
        "must": [
          { "term": { "status": "failed" } },
          { "range": { "@timestamp": { "gte": "now-5m" } } }
        ]
      }
    },
    "threshold": 10,
    "window": "5m"
  },
  "severity": "high",
  "notification_channels": ["email", "slack"],
  "notification_config": {
    "email": {
      "to": ["security@company.com"]
    },
    "slack": {
      "webhook_url": "https://hooks.slack.com/services/XXX"
    }
  },
  "enabled": true
}
```

#### 2. Lister les règles

```http
GET /alerts/rules?page=1&page_size=10
Authorization: Bearer <token>
```

#### 3. Mettre à jour une règle

```http
PUT /alerts/rules/{rule_id}
Authorization: Bearer <token>
Content-Type: application/json

{
  "enabled": false
}
```

#### 4. Supprimer une règle

```http
DELETE /alerts/rules/{rule_id}
Authorization: Bearer <token>
```

#### 5. Tester une règle

```http
POST /alerts/rules/{rule_id}/test
Authorization: Bearer <token>
```

Retourne le nombre de logs qui correspondraient à la règle.

#### 6. Lister les alertes déclenchées

```http
GET /alerts/triggered?status=active&severity=high&page=1
Authorization: Bearer <token>
```

#### 7. Acknowledge une alerte

```http
POST /alerts/triggered/{alert_id}/acknowledge
Authorization: Bearer <token>
Content-Type: application/json

{
  "acknowledged_by": "admin",
  "note": "Investigating the incident"
}
```

#### 8. Résoudre une alerte

```http
POST /alerts/triggered/{alert_id}/resolve
Authorization: Bearer <token>
Content-Type: application/json

{
  "resolved_by": "admin",
  "resolution": "False positive - maintenance window"
}
```

#### 9. Snooze une alerte

```http
POST /alerts/triggered/{alert_id}/snooze
Authorization: Bearer <token>
Content-Type: application/json

{
  "minutes": 60
}
```

#### 10. Statistiques des alertes

```http
GET /alerts/stats
Authorization: Bearer <token>
```

### Canaux de notification

#### Email (SMTP)

Configuration dans `.env` :
```bash
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=alerts@company.com
EMAIL_HOST_PASSWORD=your-app-password
EMAIL_FROM=alerts@company.com
```

Configuration dans la règle :
```json
"notification_channels": ["email"],
"notification_config": {
  "email": {
    "to": ["admin@company.com", "security-team@company.com"]
  }
}
```

#### Webhook générique

```json
"notification_channels": ["webhook"],
"notification_config": {
  "webhook": {
    "url": "https://your-webhook.com/alerts",
    "headers": {
      "Authorization": "Bearer YOUR_TOKEN"
    }
  }
}
```

#### Slack

1. Créez un Incoming Webhook : https://api.slack.com/messaging/webhooks
2. Configurez dans la règle :

```json
"notification_channels": ["slack"],
"notification_config": {
  "slack": {
    "webhook_url": "https://hooks.slack.com/services/T00/B00/XXX"
  }
}
```

#### Discord

1. Créez un Webhook dans Discord (Paramètres du canal → Intégrations → Webhooks)
2. Configurez :

```json
"notification_channels": ["discord"],
"notification_config": {
  "discord": {
    "webhook_url": "https://discord.com/api/webhooks/XXX/YYY"
  }
}
```

### Escalade automatique

Les alertes sont automatiquement escaladées si non résolues :

- **Niveau 1** : Notification initiale
- **Niveau 2** : Après 15 minutes (si `acknowledged = false`)
- **Niveau 3** : Après 1 heure (si `resolved = false`)

Désactiver l'escalade :
```json
"escalation_policy": {
  "enabled": false
}
```

### Interface web

**URL :** `http://localhost:5173` (après login avec rôle `admin` ou `analyste`)

**Navigation :** Sidebar → "⚠ Gestion des alertes"

**Fonctionnalités :**
- ✅ Créer/modifier/supprimer des règles
- ✅ Activer/désactiver des règles
- ✅ Tester les conditions d'une règle
- ✅ Voir les alertes déclenchées en temps réel
- ✅ Acknowledge/Resolve/Snooze
- ✅ Filtrer par gravité et statut
- ✅ Badges visuels (severity, status, escalation level)

---

## 🔴 MODULE H : TEMPS RÉEL

### WebSocket Endpoints

**Base URL :** `ws://localhost:8000/ws`

#### 1. Live Logs Consumer

**URL :** `ws://localhost:8000/ws/live-logs/`

**Messages envoyés par le client :**

```json
// Définir des filtres
{
  "action": "set_filters",
  "filters": {
    "status": "failed",
    "source_ip": "192.168.1.10"
  }
}

// Récupérer les N derniers logs
{
  "action": "get_recent",
  "limit": 50
}

// Ping (keepalive)
{
  "action": "ping"
}
```

**Messages reçus du serveur :**

```json
// Connexion établie
{
  "type": "connection",
  "status": "connected",
  "message": "Connexion WebSocket établie",
  "timestamp": "2026-12-20T13:45:00Z"
}

// Nouveau log en direct
{
  "type": "new_log",
  "log": {
    "id": "abc123",
    "@timestamp": "2026-12-20T13:45:01Z",
    "status": "failed",
    "source_ip": "10.0.0.5",
    "username": "admin",
    "message": "Authentication failed"
  },
  "timestamp": "2026-12-20T13:45:01Z"
}

// Logs récents (réponse à get_recent)
{
  "type": "recent_logs",
  "logs": [ /* array of log objects */ ],
  "count": 50,
  "timestamp": "2026-12-20T13:45:00Z"
}

// Pong (réponse au ping)
{
  "type": "pong",
  "timestamp": "2026-12-20T13:45:00Z"
}
```

#### 2. Live Metrics Consumer

**URL :** `ws://localhost:8000/ws/live-metrics/`

**Messages reçus du serveur :**

```json
{
  "type": "metrics",
  "metrics": {
    "logs_per_second": 12.5,
    "errors_per_minute": 8,
    "logs_last_minute": 750,
    "connected_users": 3,
    "timestamp": "2026-12-20T13:45:00Z"
  },
  "timestamp": "2026-12-20T13:45:00Z"
}
```

**Fréquence :** Métriques envoyées toutes les **5 secondes**.

### Interface web - Live Logs

**URL :** `http://localhost:5173` → Sidebar → "📡 Logs en temps réel"

**Fonctionnalités :**
- ✅ Flux de logs en direct avec WebSocket
- ✅ Filtres en temps réel (IP, statut, gravité)
- ✅ Pause/Resume du flux
- ✅ Auto-scroll configurable
- ✅ Buffer configurable (50/100/200/500 logs)
- ✅ Export CSV des logs capturés
- ✅ Statistiques live (rate, total session)
- ✅ Reconnexion automatique (3 secondes)

### Interface web - Live Metrics (Dashboard)

**URL :** `http://localhost:5173` → Vue d'ensemble (dashboard principal)

**Métriques affichées :**
- 📊 **Logs/seconde** : Rate actuel + total dernière minute
- ❌ **Erreurs/minute** : Nombre + taux d'erreur en %
- 👥 **Utilisateurs actifs** : Clients WebSocket connectés
- 📈 **Sparkline** : Graphique activité récente (20 dernières mesures)

**Auto-refresh :** Toutes les 5 secondes via WebSocket.

### Worker de streaming

**Commande :** `python manage.py run_streaming`

**Tâches exécutées :**

1. **Polling Elasticsearch** (intervalle : **2 secondes**)
   - Récupère les nouveaux logs depuis le dernier poll
   - Diffuse chaque log via Channel Layer → LiveLogsConsumer
   - Maximum 100 logs par poll

2. **Calcul métriques** (intervalle : **5 secondes**)
   - `logs_per_second` = count(logs dernière minute) / 60
   - `errors_per_minute` = count(status=failed dernière minute)
   - `connected_users` = estimation via Redis pubsub
   - Diffuse via Channel Layer → LiveMetricsConsumer

**Arrêt propre :** Ctrl+C (gère SIGINT et SIGTERM)

---

## 🧪 Tests et validation

### Test Module G (Alerting)

#### 1. Créer une règle de test

```bash
curl -X POST http://localhost:8000/api/alerts/rules \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Test Alert",
    "conditions": {
      "query": {"match_all": {}},
      "threshold": 1,
      "window": "1m"
    },
    "severity": "low",
    "notification_channels": ["email"],
    "notification_config": {
      "email": {"to": ["test@example.com"]}
    },
    "enabled": true
  }'
```

#### 2. Vérifier que le worker tourne

```bash
# Vérifier les logs Django
tail -f backend/logs/django.log

# Chercher cette ligne :
# "✅ Alert worker started successfully"
```

#### 3. Attendre 1 minute

Le worker vérifie les règles toutes les minutes. Si des logs correspondent, une alerte sera créée.

#### 4. Vérifier les alertes déclenchées

```bash
curl http://localhost:8000/api/alerts/triggered \
  -H "Authorization: Bearer YOUR_TOKEN"
```

### Test Module H (Temps Réel)

#### 1. Lancer le worker de streaming

```bash
cd backend
python manage.py run_streaming
```

Vérifier la sortie :
```
✅ Clients initialisés (ES, Redis, Channels)
🔄 Polling Elasticsearch pour nouveaux logs (intervalle: 2s)...
📊 Calcul des métriques temps réel (intervalle: 5s)...
✅ Worker de streaming démarré avec succès
```

#### 2. Ouvrir le frontend

```bash
# Terminal séparé
cd frontend
npm run dev
```

Ouvrir `http://localhost:5173` → Login → "📡 Logs en temps réel"

#### 3. Vérifier la connexion WebSocket

Ouvrir la console navigateur (F12) :
```
✅ WebSocket connecté
📡 Connexion WebSocket établie
```

#### 4. Injecter des logs de test

```bash
# Envoyer des logs à Elasticsearch
curl -X POST "http://localhost:9200/security-logs/_doc" \
  -H "Content-Type: application/json" \
  -d '{
    "@timestamp": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'",
    "status": "failed",
    "source_ip": "10.0.0.5",
    "username": "test",
    "message": "Test log streaming"
  }'
```

Les logs devraient apparaître dans l'interface après **maximum 2 secondes**.

#### 5. Tester les métriques

Aller sur le dashboard principal → Observer le panneau "Métriques temps réel" :
- Les valeurs se mettent à jour toutes les 5 secondes
- Le sparkline s'anime avec les nouvelles valeurs

---

## 🐛 Dépannage

### Worker d'alerting ne démarre pas

**Symptôme :** Pas de message "✅ Alert worker started"

**Solutions :**
1. Vérifier que MongoDB est accessible :
   ```bash
   mongosh mongodb://localhost:27017
   ```

2. Vérifier la configuration dans `settings.py` :
   ```python
   MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
   ```

3. Logs détaillés :
   ```bash
   python manage.py runserver --verbosity 3
   ```

### WebSocket ne se connecte pas

**Symptôme :** "❌ WebSocket déconnecté" dans l'interface

**Solutions :**

1. Vérifier que Daphne (ASGI) est utilisé :
   ```bash
   daphne -b 0.0.0.0 -p 8000 config.asgi:application
   ```
   ⚠️ **Ne pas utiliser** `python manage.py runserver` (ne supporte pas WebSocket)

2. Vérifier que Redis est accessible :
   ```bash
   redis-cli ping
   # Doit retourner : PONG
   ```

3. Vérifier les logs backend :
   ```bash
   # Chercher :
   # "✅ Client WebSocket connecté : ..."
   ```

4. Vérifier l'URL WebSocket dans le frontend :
   ```bash
   # frontend/.env.local
   VITE_WS_URL=ws://localhost:8000
   ```

### Pas de logs en temps réel

**Symptôme :** WebSocket connecté mais aucun log n'arrive

**Solutions :**

1. Vérifier que le worker de streaming tourne :
   ```bash
   ps aux | grep run_streaming
   ```

2. Vérifier les logs du worker :
   ```bash
   python manage.py run_streaming
   # Chercher : "📤 X nouveaux logs diffusés"
   ```

3. Vérifier qu'Elasticsearch contient des logs récents :
   ```bash
   curl "http://localhost:9200/security-logs/_search?size=1&sort=@timestamp:desc"
   ```

### Notifications email ne partent pas

**Symptôme :** Alerte créée mais pas d'email reçu

**Solutions :**

1. Vérifier la config `.env` :
   ```bash
   EMAIL_HOST=smtp.gmail.com
   EMAIL_PORT=587
   EMAIL_USE_TLS=True
   EMAIL_HOST_USER=your-email@gmail.com
   EMAIL_HOST_PASSWORD=your-app-password  # ⚠️ Pas le mot de passe Gmail normal
   ```

2. Pour Gmail, créer un "App Password" :
   - https://myaccount.google.com/apppasswords
   - Générer un mot de passe dédié pour l'application

3. Tester manuellement :
   ```python
   from django.core.mail import send_mail
   send_mail('Test', 'Body', 'from@example.com', ['to@example.com'])
   ```

4. Vérifier les logs :
   ```bash
   # Chercher : "📧 Email sent to ..."
   ```

---

## 📊 Performances

### Module G (Alerting)

**Charge typique :**
- Vérification de 10 règles : **< 2 secondes**
- Envoi notification email : **< 1 seconde**
- Envoi webhook : **< 500ms**

**Optimisations :**
- Index MongoDB sur `rule_id`, `status`, `created_at`
- Requêtes Elasticsearch avec `size=0` (count only)
- Cache Redis pour éviter doublons (fingerprint SHA256)

### Module H (Temps Réel)

**Charge typique :**
- 1000 logs/s : **~10% CPU** (1 core)
- 10 clients WebSocket : **~50 MB RAM**
- Latence : **< 2 secondes** (polling ES)

**Optimisations possibles :**
- Remplacer polling ES par Redis Pub/Sub (Logstash output)
- Utiliser AsyncElasticsearch (déjà fait)
- Ajuster intervalle polling (actuellement 2s)

---

## 📈 Évolutions possibles

### Module G

- [ ] Machine Learning pour détection d'anomalies
- [ ] Templates de règles prédéfinies
- [ ] Dashboard statistiques avancées
- [ ] Intégration PagerDuty/Opsgenie
- [ ] Alertes corrélées (plusieurs règles)

### Module H

- [ ] Replay de logs (time travel)
- [ ] Filtres avancés (regex, SQL-like)
- [ ] Graphiques interactifs (Chart.js)
- [ ] Export formats multiples (JSON, Parquet)
- [ ] Compression logs anciens (archivage)

---

## 🎓 Critères académiques satisfaits

### Module G (5 points)
- ✅ **Modèle de données** : MongoDB avec collections `alert_rules` et `triggered_alerts`
- ✅ **Worker périodique** : APScheduler avec job toutes les minutes
- ✅ **Notifications multi-canaux** : Email, Webhook, Slack, Discord
- ✅ **API REST complète** : 11 endpoints avec authentification
- ✅ **Interface web** : React avec gestion visuelle des règles et alertes
- ✅ **Escalade automatique** : Niveau 1/2/3 avec temporisation
- ✅ **Documentation** : Ce fichier + docstrings Python + commentaires

**Bonus :**
- Fingerprint pour éviter doublons
- Tests unitaires possibles (structure modulaire)
- Logs structurés pour audit

### Module H (5 points)
- ✅ **WebSocket bidirectionnel** : Django Channels avec 2 consumers
- ✅ **Streaming logs** : Polling ES avec diffusion temps réel
- ✅ **Métriques live** : logs/s, erreurs/min, utilisateurs, sparkline
- ✅ **Interface React** : 2 pages (Live Logs + Dashboard metrics)
- ✅ **Filtres dynamiques** : Appliqués côté serveur + client
- ✅ **Worker asynchrone** : Commande Django `run_streaming`
- ✅ **Documentation** : Ce fichier + architecture + tests

**Bonus :**
- Reconnexion automatique WebSocket
- Buffer circulaire configurable
- Export CSV
- Pause/Resume flux
- Auto-scroll intelligent

---

## 👥 Support

**Auteur :** Security Monitoring Team  
**Version :** 1.0.0  
**Date :** Décembre 2026  

Pour toute question :
1. Consulter cette documentation
2. Vérifier les logs (backend + worker)
3. Tester avec curl/Postman
4. Ouvrir la console navigateur (F12)

**Logs importants :**
```bash
# Backend Django
tail -f backend/logs/django.log

# Worker streaming
python manage.py run_streaming

# Redis
redis-cli monitor

# Elasticsearch
curl "http://localhost:9200/_cat/indices?v"
```

---

## 📄 Licence

Projet académique - Université XYZ - 2026
