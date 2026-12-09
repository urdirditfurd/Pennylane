# TVA Facile

Application web légère auto-hébergée pour centraliser factures/tickets, extraire HT/TVA/TTC (multi-taux), et préparer la déclaration de TVA (France).

> **Outil d’aide à la préparation.** Vérifier avec la notice officielle du formulaire en vigueur ou avec votre expert-comptable.

## Stack

- **API** : Python FastAPI + PostgreSQL + Redis/ARQ (worker extraction)
- **Front** : React + Vite PWA (mobile-first, français)
- **Proxy** : Caddy (HTTPS) dans Docker Compose — ou proxy existant, voir [`docs/proxy.md`](docs/proxy.md)
- **IA** : Claude Vision via `ExtractionProvider` ; Tesseract en repli ; mock sans clé API

## Démarrage rapide

```bash
cp .env.example .env
# Remplacer APP_SECRET_KEY, BOOTSTRAP_*, CADDY_DOMAIN (obligatoire hors localhost)
# Optionnel : ANTHROPIC_API_KEY

docker compose build
docker compose up -d

# Données de démo (10 factures multi-taux)
docker compose exec api python scripts/seed.py
```

Services : `postgres`, `redis`, `api`, `worker`, `web` (Caddy + PWA).  
Sans Caddy (NGINX/Traefik déjà en place) : `docker compose up -d postgres redis api worker` puis [`docs/proxy.md`](docs/proxy.md).

Connexion — définie dans `.env`, **jamais préremplie dans l’UI** :

- e-mail : `BOOTSTRAP_EMAIL`
- mot de passe : `BOOTSTRAP_PASSWORD`

**Sécurité (Compose / HTTPS) :** dès que `APP_BASE_URL` est en `https://` (comme dans `.env.example`) ou `APP_ENV=production`, les secrets d’exemple sont **refusés au démarrage**. Changez `APP_SECRET_KEY` (≥ 24 car.) et `BOOTSTRAP_PASSWORD` (≥ 12 car.) avant `up`. Le cookie de session est `Secure` dès que l’URL est HTTPS (indépendamment de `APP_ENV`). Changez le mot de passe dans Paramètres après la première connexion ; activez la 2FA. Login limité (10 essais / 15 min).

**Dev local sans Compose :** `APP_BASE_URL=http://localhost:8000` autorise un mot de passe de démo.

Sans `ANTHROPIC_API_KEY`, l’extraction utilise le provider mock (seed / démo).

## Développement local

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=postgresql+asyncpg://tvafacile:tvafacile@localhost:5432/tvafacile
export REDIS_URL=redis://localhost:6379/0
export DOCUMENTS_PATH=../data/documents
export CONFIG_PATH=../config
uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend && npm install && npm run dev
```

Tests calculs TVA :

```bash
cd backend && pytest -q
```

## Fonctionnalités MVP

- Auth session + 2FA TOTP (activation dans l’API `/api/auth/totp/*`)
- Import photo / fichiers (JPG, PNG, HEIC, PDF), multi-fichiers, drag & drop
- Extraction asynchrone (file Redis) ; compression image avant envoi IA ; journal du coût
- Validation manuelle obligatoire (paramétrable) ; file « À vérifier »
- Tableau de suivi filtrable + totaux ; détail split aperçu / formulaire
- Saisie manuelle rapide ; date d’encaissement obligatoire pour ventes de services
- Paramètres : régime (mensuel / trimestriel / simplifié), seuils, franchise
- `organization_id` partout (multi-SIREN plus tard)
- Config fiscale externe : `config/vat_rates.json`, `config/natures.json`, `config/ca3_lines.2026.json`

## Sauvegarde / restauration

```bash
export BACKUP_ENCRYPTION_PASSPHRASE='…'
./scripts/backup.sh
./scripts/restore.sh backups/tva-facile-….tar.gz.gpg
```

## Mise à jour

```bash
git pull
docker compose build
docker compose up -d
```


## Feuille de route

1. **MVP** (ce dépôt) : auth, import, extraction, validation, suivi
2. Moteur CA3 + exports PDF/CSV/ZIP
3. Règles fournisseur, alertes, verrouillage périodes
4. E-mail, Factur-X, CA12, export FEC
