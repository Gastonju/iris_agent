# iris_agent

Assistant IA ambiant pour Windows 11 — investissements, veille d'information et apprentissage continu.

> **Statut : reset du 2026-07-02.** Aucun module n'est encore implémenté. Ce README décrit l'architecture cible et sera mis à jour à chaque étape (voir `.claude/claude.md`, règle de maintenance du README).

## Vision

Iris observe l'écran en continu, écoute via micro, analyse le contexte en temps réel et intervient de façon proactive : alertes de portefeuille, résumés d'articles, tutorat, coaching email/écriture, gestion de la concentration, et — sur les plans supérieurs — actions autonomes (réservations, appels, paiements). Activable par hotword **"Hi Iris"** ou `Ctrl+Espace`.

## Architecture

Clean Architecture en modular monolith (un seul utilisateur, app desktop locale — pas de microservices).

```
iris_agent/
├── modules/
│   ├── portfolio/              # Plan Pro
│   ├── finance_tracker/        # Plan Premium
│   ├── autonomous_actions/     # Plan Premium
│   ├── article_reader/         # Plan Pro
│   ├── tutor/                  # Plan Pro
│   ├── email_coach/            # Plan Pro
│   ├── call_assistant/         # Plan Premium
│   ├── writing_coach/          # Plan Free
│   ├── focus_guard/            # Plan Free
│   └── meeting_prep/           # Plan Premium
├── shared/
│   ├── iris_memory/            # Profil utilisateur, consentements
│   ├── event_bus/              # Communication inter-modules
│   ├── billing/                # Entitlements (Plan, CheckModuleAccess, Stripe)
│   ├── security/               # Secrets (keyring / DPAPI)
│   ├── launcher/                # Écran d'accueil PyQt6 (home_window) + catalogue de modules
│   ├── ui_theme/                # Couleurs, icônes SVG et thèmes (clair/sombre/océan/contraste)
│   └── i18n/                    # Traduction FR/EN de l'interface, à bascule dynamique
├── tests/
└── main.py
```

Détail complet : `.claude/projet.md`.

## Plans

| Plan | Modules inclus |
|---|---|
| **Free** | Writing Coach, Focus Guard, Iris Context Feed |
| **Pro** | Free + Portfolio, Article Reader, Tutor, Email Coach, Iris Memory long terme, Suggestions proactives, Iris Learn |
| **Premium** | Pro + Call Assistant, Meeting Prep, Finance Tracker, Autonomous Actions |

## Stack

Python 3.11+ · PyQt6 · SQLite/SQLCipher · Groq (LLM + vision) · Porcupine · faster-whisper · edge-tts · Stripe · Twilio · keyring (Windows Credential Manager)

## Installation

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
```

> `requirements.txt` liste les dépendances prévues par la stack cible ; elles seront revalidées module par module au fur et à mesure de l'implémentation (ne pas garder une dépendance non utilisée).

## Développement

```powershell
pre-commit install       # une fois — active les hooks à chaque commit
```

Hooks automatiques (`.pre-commit-config.yaml`), dans l'ordre : `detect-secrets` → `semgrep` → `ruff format` → `ruff check` → `mypy` → `bandit`.

`detect-secrets` et `semgrep` tournent chacun dans leur propre environnement isolé géré par pre-commit — **pas** dans le venv du projet (ils épinglent des versions de `click` incompatibles avec `huggingface-hub`/`typer`, voir `.claude/registry.md`) :

```powershell
pre-commit run detect-secrets --all-files
pre-commit run semgrep --all-files
```

Les autres hooks sont aussi exécutables directement depuis le venv du projet :

```powershell
ruff format .            # formatage (équivalent Prettier pour Python)
ruff check .             # lint
mypy .                   # typage statique
bandit -r . -ll -x ./venv,./tests   # SAST
pip-audit                # CVE dépendances
pytest                   # tests
```

## Sécurité

Règles non négociables : secrets uniquement via `keyring`, jamais de carte bancaire brute (tokenisation Stripe), audio 100% local, screenshots en RAM uniquement, confirmation explicite avant tout paiement, entitlements vérifiés côté serveur. Détail : `.claude/security.md`.

## Roadmap

- [x] Phase 0 — Reset : arborescence Clean Architecture posée
- [~] Phase 1 — MVP : coquille UI posée (`shared/launcher/home_window.py`) — 6 écrans navigables (Accueil, Bilan, Modules, Consentements, Réglages, détail Focus Guard), 4 thèmes et FR/EN à bascule dynamique (`shared/ui_theme/theme.py`, `shared/i18n/`) ; logique Focus Guard (détection, Pomodoro, bilan réel) encore à implémenter — tous les chiffres/réglages affichés sont des gabarits de présentation, aucun backend derrière
- [ ] Phase 1 (suite) — premier module Free fonctionnel (Focus Guard ou Writing Coach)
- [ ] Phase 2 — Plan Pro : Portfolio, Email Coach, Iris Memory long terme
- [ ] Phase 3 — Plan Premium : Autonomous Actions, Finance Tracker, backend entitlements
- [ ] Packaging PyInstaller + NSIS
