# Interface web Sentinel

## Démarrage local

Lancer d’abord les services Docker et l’API Django à la racine du dépôt :

```powershell
docker compose up -d
python backend\manage.py runserver 127.0.0.1:8000
```

Dans un autre terminal :

```powershell
npm install
npm run dev
```

Ouvrir l’URL Vite affichée dans le terminal (par défaut `http://localhost:5173`). Le proxy Vite transmet `/api/*` à Django sur le port 8000.

## Fonctionnalités

- Connexion avec les comptes locaux définis dans `.env`.
- Tableau de bord, recherche filtrée et pagination via l’API.
- Import de CSV, JSON et TXT pour les rôles admin et analyste.
- Suivi des fichiers importés et accès intégré à Kibana.

Pour changer l’adresse Kibana, définir `VITE_KIBANA_URL` dans un fichier `.env.local` du frontend.
