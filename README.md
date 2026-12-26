# iris_agent

Assistant IA ambiant pour Windows (support macOS/Linux en cours, voir Roadmap) — investissements, veille d'information et apprentissage continu.

> **Statut (2026-12-16) : Focus Guard (M7, Plan Free) fonctionnel, Deep Work différenciant, écran "Bilan" détaillé réel.** Détection de distraction, Pomodoro, 3 modes (Libre/Pomodoro/Deep Work — Deep Work coupe les notifications Windows natives, et minimise automatiquement toute distraction restée 15 s à l'écran, à chaque réouverture, sans popup sauf si la même page revient ; Pomodoro et Deep Work agissent à toute heure, seul le mode Libre limite ses alertes aux horaires de bureau ; le temps, lui, compte à toute heure), surveillance à 3 états (automatique/forcée active/forcée inactive, avec un vrai bouton de forçage manuel dans l'UI), pause et reprise réelles depuis l'UI, mode réellement commutable depuis l'app (sidebar + écran détail Focus Guard, plus seulement depuis les scripts de dev), horaires de bureau/durées et cycles Pomodoro/délai de fermeture auto des popups réglables depuis l'app, bilan d'activité réel (jour/semaine/mois, journal d'événements horodaté par jour), popup récapitulatif de fin de journée (une fois par jour, à l'heure de fin des horaires de bureau configurée, activable/désactivable depuis l'app), rappel de pause réel (popup récurrent après une période prolongée sans pause, désactivé en mode Pomodoro — qui a déjà ses propres pauses —, activable/désactivable depuis l'app), classification IA niveau 2 (Groq texte, cas ambigus — reconnaît désormais la musique de concentration comme légitime) avec bandeau d'incitation à l'activer, reconnaissance niveau 1 étendue à toute la suite bureautique (Office, Google Workspace, Teams/Slack/Zoom, Gmail, LinkedIn), et une option "Ignorer" dans la popup d'alerte (30 min, pour l'app précise ou tout un site comme YouTube), un bouton « C'est du travail » qui corrige Iris pour de bon, cache de verdict IA persistant (ne redemande jamais à Groq pour une fenêtre déjà tranchée), vidable à la demande depuis les Réglages, app qui continue de tourner en arrière-plan avec icône système et lancement au démarrage de Windows (activé par défaut à la toute première exécution, jamais réactivé après un refus explicite) — branché dans `main.py` et affiché dans l'écran d'accueil (`shared/launcher/home_window.py`). `python main.py --fast` raccourcit les délais pour tester sans attendre. Writing Coach (Plan Free, Windows) démarre aussi avec Iris, voir Lancement. Email Coach (Windows) prévient d'une pièce jointe oubliée et d'un ton trop familier pour le destinataire. Tutor (Plan Pro, Windows) démarre aussi avec Iris : il propose son aide sur les pages de cours et d'exercices, donne des indices, et tire d'un cours (page ouverte, PDF, vidéo, enregistrement, photos ou texte collé) un plan de révision, une carte mentale, un guide d'étude, des leçons, un podcast, un quiz, des fiches et des questions. Les 7 autres modules restent à construire.

## Vision

Iris observe l'écran en continu, écoute via micro, analyse le contexte en temps réel et intervient de façon proactive : alertes de portefeuille, résumés d'articles, tutorat, coaching email/écriture, gestion de la concentration, et — sur les plans supérieurs — actions autonomes (réservations, appels, paiements). Activable par hotword **"Hi Iris"** ou `Ctrl+Espace`.

## Architecture

Clean Architecture en modular monolith (un seul utilisateur, app desktop locale — pas de microservices).

```
iris_agent/
├── modules/
│   ├── portfolio/              # Plan Pro — un écran à onglets, ouvert depuis « Modules » ou l'Accueil : « Vue d'ensemble », une recherche, les idées du moment et ce qui bouge ; « Ton portefeuille », ce qu'il vaut, son risque et sa diversification, entré à la main ou depuis le relevé d'un courtier, chiffré sur le PC ; « Idées », des sociétés à étudier, avec leurs chiffres, leurs sources, ce qui les contredit et le bilan des anciennes ; « Tendances », les matières premières, secteurs, pays, obligations d'État et devises, ce qui bouge avec, de quoi se méfier et les ETF à étudier avec leurs frais ; « Actualité », les événements en cours et les sujets dont la presse parle, comparés à ce que les prix ont fait ; « Économie », les taux, la hausse des prix, la croissance et les paris des fonds, en chiffres officiels ; « Jeunes sociétés », les arrivées en bourse, les sociétés privées qui lèvent de l'argent et celles que l'Europe finance ; « Actions et ETF », retrouver un titre par quelques lettres de son nom ou par son code ISIN ; la fiche d'une société, à enregistrer en PDF, ouverte depuis une idée ou une recherche ; et la fiche de n'importe quel titre suivi, d'après ses cours (évolution, risque, monnaie, frais d'un ETF) ; tous les systèmes, sans IA. Lit les rapports annuels étiquetés, européens (format ESEF) et américains (SEC), et les contrôle ; calcule marges, dettes, trésorerie, multiples, tendances et anomalies, et compare une société à ses semblables, le tout sur le PC et sans IA ([architecture](docs/financial-intelligence-architecture.md), [indicateurs](docs/financial-metrics-catalog.md), [validation](docs/financial-intelligence-validation.md))
│   ├── finance_tracker/        # Plan Premium
│   ├── autonomous_actions/     # Plan Premium
│   ├── article_reader/         # Plan Pro — résume ou explique un passage sélectionné, un article web ou un PDF entier (Groq), puis répond aux questions dans le panneau à droite, phrase d'origine à l'appui, formules de maths dessinées (`ziamath`), lecture à voix haute (Pocket TTS, sur le PC), notes gardées (SQLite)
│   ├── tutor/                  # Plan Pro — reconnaît qu'on révise et aide sur la page ouverte (navigateur, PDF, Word, Windows) ou sur un cours ajouté (PDF, vidéo, enregistrement, photos, texte) : indices, plan de révision, carte mentale, guide d'étude, leçons, podcast à deux voix, quiz, fiches, questions ; IA au clic, après accord
│   ├── email_coach/            # Plan Pro — pièce jointe oubliée et ton trop familier pour le destinataire (Windows), affichés par Writing Coach
│   ├── call_assistant/         # Plan Premium
│   ├── writing_coach/          # Plan Free — souligne les fautes pendant l'écriture, dans toutes les applis (Windows) ; IA au clic, après accord
│   ├── focus_guard/            # Plan Free — fonctionnel (détection, Pomodoro, bilan, IA niveau 2)
│   ├── planner/                # Plan Free — tâches, devoirs, examens et agendas (SQLite, sur le PC), pages « À faire » et « Calendrier », synchronisation avec Google Agenda et Outlook ; tous les systèmes
│   └── meeting_prep/           # Plan Premium
├── shared/
│   ├── iris_memory/            # Consentements (SQLite) — `ConsentManager`, `ConsentFeature`
│   ├── event_bus/              # Communication inter-modules
│   ├── billing/                # Entitlements (Plan, CheckModuleAccess, Stripe)
│   ├── security/               # Secrets (`keyring_manager` — Windows Credential Manager / DPAPI)
│   ├── app_paths.py             # Dossier de données persistantes (`%APPDATA%/iris_agent`)
│   ├── app_autostart.py         # Lancement au démarrage de Windows (registre `HKCU...\Run`)
│   ├── app_settings.py          # Réglages conservés d'un lancement à l'autre (`settings.json`)
│   ├── appearance.py            # Thème et langue retrouvés au lancement
│   ├── ai_models.py             # Modèles Groq utilisés, à un seul endroit
│   ├── ai_client.py             # Accès à Groq : clé personnelle du trousseau, sinon relais (`relay/`)
│   ├── ask_ai.py                # Une demande à Groq, une réponse JSON (à n'appeler qu'après accord)
│   ├── mail_advice.py           # Ce qu'Email Coach remarque dans un mail, sous une forme que Writing Coach sait afficher
│   ├── module_status.py         # État d'un module affiché dans l'app (en pause, démarrage, en cours, indisponible)
│   ├── task_kind.py             # Sorte d'une tâche (tâche, devoir, examen), partagée par Planner et l'app
│   ├── launcher/                # Écran d'accueil PySide6 (home_window, icône système tray_icon) + présentation de premier lancement (onboarding_wizard) ; intégralement porté en Qt Quick/QML (launcher/qml/) — rangée héro, catalogue de modules, sidebar, barre de titre et journal du jour du Bilan
│   ├── ui_theme/                # Couleurs, icônes SVG et thèmes (clair/sombre/océan/contraste)
│   ├── pdf_text/                # Texte d'un PDF page par page (Qt), formules remises dans l'ordre et écrites en LaTeX (PDF faits avec Word/MathType), pages scannées lues par Windows (`Windows.Media.Ocr`), schémas repérés
│   ├── figure_explainer.py      # Fait expliquer des schémas par l'IA (Tutor, Aide à la lecture)
│   ├── figure_sheets.py         # Range deux figures au plus sur chaque image envoyée
│   ├── pdf_figures.py           # Schémas d'un PDF, rangés dans le texte de leur page
│   ├── web_figures.py           # Schémas d'une page web, sans ses photos ; web_images.py trouve ses images
│   ├── web_file.py              # Va chercher sur son site le PDF ou la page affichés, en mémoire
│   ├── page_corner/             # Pastille et carte en bas à droite, une seule pour toute l'app : réunit ce que chaque module propose sur la page (« Réviser », « Lire »)
│   ├── side_panel/              # Panneau flottant à droite de l'écran, commun aux modules ; suit le thème en direct (`ThemedView`)
│   ├── text_selection/          # Lit le texte sélectionné dans les autres applis (UI Automation, `comtypes`) et affiche une petite barre
│   ├── ui_automation.py         # Connexion à UI Automation (Windows, `comtypes`)
│   ├── voice/                   # Voix d'Iris (Pocket TTS, sur le PC) : fabrication, écoute, barre de lecture, textes et formules écrits comme on les dit (Aide à la lecture, podcast du Tutor)
│   ├── web_address.py          # Genre d'une page web d'après son adresse : accueil, messagerie, vidéo, recherche
│   ├── screen_area.py           # Rectangles à l'écran : pixels de Windows vers pixels de Qt
│   └── i18n/                    # Traduction FR/EN de l'interface, à bascule dynamique
├── relay/                      # Relais de l'IA (Cloudflare Workers) : garde la clé Groq hors de l'application
├── scripts/                    # dev_home_window, dev_onboarding_wizard, dev_focus_guard, grant_consent...
│   └── market_data/             # Tâche de nuit du Portfolio : cours d'Euronext, comptes français, puis comptes, prix et annonces de résultats américains, sociétés du reste du monde, les idées et les tendances qu'il en tire, ce dont parle la presse, les jeunes sociétés, un an et plus de cours par semaine, la liste des titres échangés en Europe et de quoi faire la fiche d'une société, vérifiés puis publiés par éditions, en fichiers communs à tous (pas dans l'app installée)
├── tests/
└── main.py                     # Racine de composition : démarre Focus Guard, Writing Coach, l'Aide à la lecture, Tutor, Portfolio et l'écran d'accueil
```

Détail complet : `.claude/projet.md`.

## Plans

| Plan | Modules inclus |
|---|---|
| **Free** | Writing Coach, Focus Guard, Planner (« À faire »), Iris Context Feed |
| **Pro** | Free + Portfolio, Article Reader, Tutor, Email Coach, Iris Memory long terme, Suggestions proactives, Iris Learn |
| **Premium** | Pro + Call Assistant, Meeting Prep, Finance Tracker, Autonomous Actions |

## Stack

Python 3.11+ · PySide6 (interface Qt Widgets + Qt Quick/QML, migration en cours depuis PyQt6 — LGPL, mieux adapté à une app payante) · LanguageTool (correcteur local) · SQLite/SQLCipher · icalendar (agendas .ics) · httpx (Google Agenda et Outlook, sans leurs bibliothèques ; PDF et images d'une page affichée) · Groq (LLM texte — `openai/gpt-oss-120b`, pas de vision pour Focus Guard : le titre de fenêtre suffit, voir `.claude/registry.md` ; `qwen/qwen3.8-27b` pour les schémas des PDF) · ziamath (formules de maths) · `Windows.Media.Ocr` (PDF scannés, via `winrt`) · Porcupine · onnx-asr (Parakeet de NVIDIA, sur le PC : programme MIT, modèle CC BY 4.0) · Pocket TTS (voix de Kyutai, sur le PC : programme MIT, modèles CC BY 4.0) · Stripe · Twilio · Cloudflare Workers (relais de l'IA, JavaScript) · keyring (Windows Credential Manager)

## Installation

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
python scripts/build_language_tool.py   # correcteur de Writing Coach (Windows, une fois : ~460 Mo téléchargés, ~160 Mo gardés dans %APPDATA%/iris_agent/language_tool)
python scripts/build_voice.py           # voix d'Iris : lecture à voix haute et podcast (Windows, une fois, à relancer si elles datent d'avant le podcast : ~450 Mo dans %APPDATA%/iris_agent/voice ; sans elles, ni bouton d'écoute ni podcast)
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

## CI

- **`.github/workflows/ci.yml`** : `ruff format --check` / `ruff check` / `mypy --strict` / `pytest` sur Windows/macOS/Linux à chaque push et PR (roadmap multi-plateforme).
- **`.github/workflows/pr-review.yml`** : revue de PR automatique avec orchestrateur petites/grosses corrections (retour de Gaston, 2026-12-16). `gemini-3.5-flash-lite` relit le diff à la lumière de `.github/pr-review-rules.md` (résumé condensé de `.claude/CLAUDE.md`, gitignored donc invisible en CI) et poste un commentaire, ou une remarque à résoudre s'il trouve un vrai problème. Dans ce cas, une décision **déterministe** (`review_pr._route`, jamais laissée au jugement du modèle) choisit qui corrige : diff court et aucun chemin sensible (Portfolio/Finance Tracker/Autonomous Actions/Billing/sécurité) touché → Gemini génère et pousse lui-même un correctif (cascade de modèles gratuits, le plus capable d'abord), mais seulement s'il repasse `ruff format`/`ruff check` en local, sinon rien n'est poussé ; diff large ou chemin sensible → `anthropics/claude-code-action` prend le relais avec l'abonnement Claude Pro de Gaston. Secrets requis : `GEMINI_API_KEY` (sinon le job échoue immédiatement) et `CLAUDE_CODE_OAUTH_TOKEN` (généré via `claude setup-token`, nécessaire seulement pour la route Claude). `pull_request` (pas `pull_request_target`) : une PR venant d'un fork ne reçoit jamais ces secrets. Tout échec Gemini (réseau/quota/réponse inexploitable) est best-effort — ne fait jamais échouer le job.
- **`.github/workflows/market-data.yml`** : chaque nuit, prépare les données communes du Portfolio et les dépose dans la version GitHub `market-data`. Une exécution sert à tout le monde : l'application, elle, n'a besoin d'aucune clé.
  - **Contenu** : dernier cours du jour sur les sept bourses d'Euronext (Paris, Amsterdam, Bruxelles, Lisbonne, Dublin, Oslo, Milan) ; comptes des sociétés cotées en France ; pour celles cotées aux États-Unis (source : la SEC), comptes de l'année (groupes étrangers compris), treize derniers trimestres, métier, pays et nature des titres (action ou certificat), texte des annonces de résultats et prix de référence en dollars, **incomplets** (certains jours seulement, deux à quatre semaines de retard) ; par Sparcero, clôture en euros des actions américaines échangées à Tradegate, Milan ou Amsterdam (les autres bourses interdisent de redonner leurs cours, le font payer, ou n'en disent rien) ; les **idées** du jour et le suivi des anciennes, calculés à partir de ces fichiers et, hors des États-Unis, de données lues mais jamais republiées : cours (six bourses) et comptes semestriels de Sparcero, taux de change de la BCE, adresses des documents français ; les **tendances**, mesurées avec les cours d'environ 80 ETF et produits cotés, les taux de la BCE et les frais relevés par Sparcero (seuls ceux de ces produits sont publiés) ; l'**actualité**, à partir des titres de presse relevés par GDELT (environ 250 Mo lus par nuit, 1,7 Go la première fois, 30 ko publiés) ; pour les portefeuilles, un **cours par semaine** de chaque titre suivi par Sparcero et tous les taux de change de la BCE depuis 1999 (moins de 2 Mo publiés) ; pour les **fiches des sociétés**, les comptes américains rangés par métier (71 fichiers, 13 Mo) et un répertoire de 40 ko ; la **liste des titres** échangés en Europe (environ 18 000 actions, 3 700 certificats et 8 400 ETF, par l'ESMA, l'autorité européenne des marchés), relue seulement quand une nouvelle sort, une fois par semaine.
  - **Publication** : `prepare` lit et vérifie tout sans pouvoir écrire dans le dépôt ; `publish` met l'édition en ligne sans voir aucun secret, `manifest.json` en dernier. Une source en panne garde ses fichiers précédents, et la tâche finit en rouge ; un plantage ne publie rien. Chaque fichier est contrôlé dans son contenu : une société fausse est laissée de côté, et nommée. État de chaque source : page de l'exécution, et `quality.json`.
  - **Lancement à la main** : `since` et `prices_since` pour rattraper le passé, à faire la première fois (historique des cours américains depuis 2025-09-10 ; deux mois d'annonces prennent environ une heure) ; `rollback_to` pour remettre en service une des sept dernières éditions.
  - **Secrets** : `SEC_CONTACT`, une adresse e-mail de contact, que la SEC exige de tout programme ; `SPARCERO_API_KEY`, la clé d'un compte gratuit Sparcero, réservée à cette tâche (leurs conditions interdisent de la partager). Les comptes hors des États-Unis n'ont droit qu'à cinq demandes par jour, et une nuit en fait quatre : relancer la tâche le même jour donne une liste du jour sans idées hors des États-Unis, sans rien changer au suivi des anciennes.
  - **Licences** : chaque source a son statut, sa page de preuve et sa date de vérification. Une licence incertaine, ou relue il y a plus de 180 jours, bloque la publication de sa source. Les cours d'Euronext et de Sparcero ne peuvent être redistribués que gratuitement, avec leurs mentions. **À régler avant toute offre payante** : voir [`DATA_LICENSES.md`](DATA_LICENSES.md). Détails techniques : [`docs/portfolio-market-data-hardening.md`](docs/portfolio-market-data-hardening.md).
- **Fusion d'une PR** (`.github/master-ruleset.json`, à importer dans *Settings > Rules > Rulesets*, avec *Settings > General > Allow auto-merge* coché) : une PR fusionne toute seule dans `master` quand `pipeline` (les 3 OS) et `review` sont au vert **et** que toutes les remarques sont résolues (« Resolve conversation »). Plus de push direct sur `master`. Un brouillon attend « Ready for review ». Un correctif poussé par Gemini ne relance pas la pipeline (limite de GitHub) : fermer puis rouvrir la PR la relance.

## Lancement

```powershell
python main.py                                        # démarre Iris (présentation au tout 1er lancement, puis les modules et l'écran d'accueil)
python main.py --fast [--fast-seconds 20]              # idem, mais seuils/Pomodoro raccourcis pour tester sans attendre
python scripts/dev_onboarding_wizard.py                # présentation de premier lancement seule, hors du reste de l'app
python scripts/dev_focus_guard.py [--pomodoro|--deep-work] [--fast]   # Focus Guard seul, sans l'écran d'accueil
python scripts/dev_text_selection.py                   # barre de sélection seule : sélectionner du texte ailleurs, le texte lu s'affiche (sans IA)
python scripts/dev_article_reader.py                   # Aide à la lecture seule, avec la vraie IA : résumer/expliquer une sélection, un article web ou un PDF ouvert (fleur en bas à droite) ; fermer Iris avant
python scripts/dev_writing_coach.py                    # Writing Coach seul, avec les réglages, le thème et l'accord IA d'Iris (fermer Iris avant)
python -m scripts.check_writing_coach                  # essaie Writing Coach dans les vrais Word, PowerPoint, Chrome, Edge et Firefox (Windows, moins d'une minute) : bureaux invisibles, rien d'enregistré ; fermer Word et PowerPoint avant
python scripts/dev_tutor.py [--demo]                   # Tutor seul (fermer Iris avant) ; --demo : page d'exemple, réponses d'IA écrites d'avance, rien n'est envoyé ni ajouté à ton carnet
python -m scripts.market_data dossier                  # prépare les fichiers communs du Portfolio (variables `SEC_CONTACT` et `SPARCERO_API_KEY` pour les données américaines, plus d'un Go à télécharger) ; --since et --prices-since AAAA-MM-JJ pour rattraper le passé ; l'édition prête est dans dossier/release, rien n'est publié
python scripts/grant_consent.py cloud_activity_classification --grant   # réactive la classification IA niveau 2 (--revoke pour la couper)
python scripts/import_api_key_from_env.py --service groq --env-var GROQ_API_KEY   # importe la clé Groq dans le trousseau
```

La classification IA (niveau 2) est **activée par défaut** : le titre des fenêtres inconnues est envoyé à Groq tant que l'utilisateur ne l'a pas refusée (présentation de premier lancement ou écran Consentements) — un refus est toujours respecté. L'Aide à la lecture a son propre accord (`cloud_reading`), **refusé par défaut** : le texte choisi et les questions ne partent à Groq qu'à la demande de l'utilisateur, après un accord donné dans la présentation du premier lancement ou les réglages du module, jamais dans le panneau. Sans accès à l'IA (ni clé Groq dans le trousseau, ni relais) ou après un refus, Focus Guard continue de fonctionner normalement avec ses seules règles locales.

Les sites et applications connus sont reconnus localement, sans IA : distractions (réseaux sociaux, streaming, jeux, achats) à leur nom dans le titre de fenêtre, outils de travail (développement, bureautique, finance, communication) au nom du logiciel ou du site. Les listes sont dans `modules/focus_guard/constants.py`. Discord, WhatsApp et les vidéos YouTube, Twitch ou Vimeo, à double usage, sont laissés à l'IA ; l'accueil et les fils de ces trois sites (abonnements, Shorts, tendances) comptent directement comme distraction. Une fenêtre inconnue restée quelques secondes à l'écran est envoyée à l'IA (sauf refus) en arrière-plan, sans figer l'interface ; le temps vu avant la réponse est rattrapé dans le bilan, et le verdict est gardé pour ne pas redemander.

Writing Coach relit le champ où l'on écrit dès qu'on clique dedans, puis après chaque courte pause, avec LanguageTool lancé **sur l'ordinateur** (LGPL 2.1, processus séparé, environ 400 Mo de mémoire, 550 après un premier texte en anglais, 25 à 30 s de démarrage, plus sur un ordinateur chargé) : pendant la frappe, aucun texte ne part sur Internet. Il corrige le français et l'anglais, sans réglage : Iris reconnaît la langue aux petits mots courants (`modules/writing_coach/text_language.py`) et ne dit rien dans les autres langues. L'anglais ne se charge qu'au premier texte en anglais, qui attend donc une dizaine de secondes. Il ne lit jamais les mots de passe, les barres d'adresse, les champs de recherche, les éditeurs de code, les terminaux ni les gestionnaires de mots de passe, et ignore le mail cité sous une réponse. Les mots anglais du travail (« trade », « hedge », « merge »…, liste dans `modules/writing_coach/work_words.py`) ne sont jamais remplacés, et Iris corrige lui-même quelques fautes que LanguageTool rate ou corrige mal (`modules/writing_coach/own_rules.py`). « Appliquer » retape chaque correction après avoir vérifié que le bon mot est sélectionné, puis remet le curseur où il était ; Iris n'appuie jamais sur « Entrée » ni sur « Envoyer ».

Où Writing Coach marche (Windows) :

| Application | État |
|---|---|
| Word | Oui, même dans un rapport de plus de cent pages : corps du texte, tableaux, suivi des modifications. Les équations ne sont jamais lues comme des mots. **Pas** dans les notes de bas de page ni les zones de texte |
| PowerPoint | Oui : titres, listes, tableaux, formes, groupes et notes. Les fautes d'un texte penché et des notes sont corrigées depuis le panneau, sans soulignement |
| Outlook, Gmail, Thunderbird | Oui |
| Sites dans Chrome, Edge, Brave, Firefox | Oui, messages et longs articles |
| Teams, Slack, Discord, WhatsApp, Notion | Devrait marcher (même moteur que Chrome), **pas essayé** |
| OneNote, Bloc-notes | **Pas essayé** |
| Google Docs, Slides | **Non** : la page est une image, son texte n'est pas donné aux autres programmes. Il faudrait une extension de navigateur |

Dans un long document Word ou Chrome, seul ce qui entoure le curseur est lu (`modules/writing_coach/windows_text_field.py`). PowerPoint passe par l'accès qu'Office ouvre aux autres programmes (`powerpoint_text_field.py`) : la correction y est écrite sans rien sélectionner, garde la mise en forme et s'annule avec Ctrl+Z.

La couleur dit la gravité, la même sous le mot, sur la pastille (celle de la pire faute) et dans le panneau : **rouge** pour une faute grave (accord, conjugaison, mot pris pour un autre), **orange** pour un mot mal écrit, **bleu** pour un accent, un trait d'union ou une apostrophe oubliés. Un mot trop familier pour le destinataire est surligné en **jaune** : ce n'est pas une faute. Le langage parlé (« j'ai pas », « t'es »), les majuscules et la ponctuation ne sont pas signalés.

L'IA de Writing Coach (Groq) cherche les fautes plus difficiles et reformule. L'accord (consentement `CLOUD_WRITING`) se demande dans la présentation du premier lancement, jamais dans le panneau ; sans réponse, c'est non. Après un oui, le texte part seulement quand on clique sur la pastille, une fois par version du texte, sans le mail cité. Si « Appliquer » est cliqué avant sa réponse, elle relit le texte corrigé, une fois. Si Groq demande une pause de moins d'une minute, Iris attend et redemande une fois. L'accord se retire dans les réglages du module ou dans l'écran Consentements. La reformulation remplace seulement les mots qui changent, ligne par ligne. Quand l'IA et le correcteur local corrigent pareil, l'explication locale reste ; quand ils corrigent différemment les mêmes mots, l'IA gagne.

Email Coach (`modules/email_coach`, relié à Writing Coach dans `main.py`) a sa tuile, sa page de réglages et s'allume ou s'éteint à part. Une pièce jointe est attendue quand le mail le dit (« ci-joint ») ou quand ça se devine (« voici mon CV », « je t'envoie le devis »), sauf s'il contient un lien ou parle d'un envoi plus tard. Il se sert du suivi de Writing Coach : l'allumer allume aussi Writing Coach. Il ne lit, sur l'ordinateur, que les noms affichés autour du message ; il n'ouvre aucun fichier et n'envoie rien. Dans le doute, il ne dit rien.

- **Pièce jointe oubliée** : si le message annonce un fichier (« en pièce jointe », « ci-joint », « attached »…) et qu'aucun n'est joint, un trombone apparaît sur la pastille et une carte dans le panneau, jusqu'à ce que le fichier soit là ou qu'on clique « Ignorer ».
- **Ton selon le destinataire** : « Salut », « A+ », « trucs », « stp » sont surlignés si le destinataire demande de la politesse (« Mme Laurent », « Dr Faure », `rh@…`), si la salutation le nomme (« Salut M. Petit », même sans destinataire et même tutoyé) ou si le texte vouvoie une seule personne. Rien n'est dit à un ami, à un groupe, ni à quelqu'un qu'on tutoie par son prénom. La version corrigée écrit « Bonjour Madame Laurent » et « Bien cordialement » ; « Ignorer » vaut pour ce destinataire. Le ton se décide sans IA, et le nom du destinataire ne lui est jamais envoyé : elle écrit « Bonjour, » et Iris ajoute le nom.

Email Coach est prévu dans le Plan Pro : tant que les plans payants n'existent pas, il marche pour tout le monde.

Writing Coach est allumé par défaut sous Windows. Il s'éteint depuis l'Accueil, l'écran Modules ou ses réglages, et reste éteint au lancement suivant. Les fautes ignorées sont gardées dans `settings.json` et se retirent dans ses réglages. Son panneau et sa pastille suivent le thème et la langue, même déjà ouverts.

Tutor remarque qu'on révise ou qu'on apprend (voir plus bas) et propose son aide, sur la page ou dans sa fenêtre. **Les indices ne concernent que les exercices** : sur un cours, il n'en propose aucun ; sur une feuille d'exercices, la carte a un bouton par exercice (ou une liste, s'il y en a plus de six), et chaque exercice garde ses propres indices. Si une question reste sans réponse un moment, il demande sur quel exercice on bloque. Quand un exercice a plusieurs questions, l'indice dit laquelle il vise et « Question suivante » passe à la suivante. Le panneau de droite ne donne jamais la réponse : une piste, puis une autre après chaque erreur, jusqu'à la bonne réponse. L'exercice réussi devient une fiche. La fenêtre Tutor a quatre espaces : **Mon plan** (quoi faire maintenant, et où on en est sur chaque thème), **Comprendre** (carte mentale, guide d'étude, explications, podcast), **Réviser** (fiches à revoir ; la date suivante dépend de « Je savais » ou « À revoir ») et **S'entraîner** (quiz, questions progressives, oral blanc, par écrit pour l'instant). Les points faibles sont à droite, si l'écran est assez large. Elle s'ouvre depuis la page, l'Accueil ou l'écran Modules.

Un cours arrive dans la fenêtre Tutor par la page ouverte (« Ouvrir le Tutor »), ou par l'écran « Ajoute ton cours » : un PDF, une vidéo ou un enregistrement, des photos, un texte collé, seuls ou ensemble (voir Notes de cours). Quand le navigateur affiche un PDF de l'ordinateur, c'est le fichier lui-même qui est lu. Iris prépare jusqu'à cinq fiches sur les premières pages (idée principale, pourquoi, que se passe-t-il si, différence, formule), chacune avec la page du cours et, pour un cours dans une autre langue, ses termes à connaître ; « Continuer le cours » passe aux pages suivantes. « Je n'ai pas compris, explique-moi » et l'onglet Explications expliquent une fiche, les pages étudiées ou une question libre, avec des mots simples puis ceux du cours. Si les pages lues n'en parlent pas, Iris le dit. Un PDF protégé ne peut pas être lu, ni un scan sans texte lisible : Iris propose de coller le texte.

**Carte mentale et guide d'étude** (`course_reading.py`, `mind_map.py`, `study_guide.py`) : au clic sur « Lire mon cours », Iris lit tout le cours, partie après partie, et garde ce qu'elle en retient dans `tutor.db`. Elle ne le lit qu'une fois : les deux vues viennent de la même lecture. Compter moins d'une minute par partie d'une dizaine de pages. La lecture continue si on révise ou si on ferme la fenêtre, laisse passer les demandes de l'élève, reprend où elle s'est arrêtée, et fait une pause toutes les huit parties, car la limite de l'IA est commune à tous. Sur la carte, un clic sur une idée donne ce qu'il faut retenir, la formule, la phrase du cours et sa page, et « Explique-moi ». Le guide se lit d'un trait et finit par des questions dont la réponse est cachée. Avec plusieurs cours dans une matière, on choisit lequel en haut de la vue.

**Plan de révision, leçons et quiz** (`plan_view.py`, `progress.py`, `learning_path.py`, `lesson_view.py`, `quiz_view.py`, `quiz.py`) : une fois le cours lu, « Mon plan » le montre thème par thème et propose une seule chose à faire : les fiches du jour, puis les erreurs à corriger, puis le thème suivant. Ce choix se fait sur l'ordinateur, sans l'IA.
- **Leçon** : chaque idée du thème expliquée simplement, avec un exemple et la phrase « À savoir par cœur ».
- **Quiz** : environ deux questions par idée, donc plus un cours est dense, plus il y en a. Une série porte sur six idées au plus, les ratées d'abord. Après une erreur, une question revient sur cette erreur ; une idée déjà acquise n'a plus que la question difficile. Chaque mauvaise réponse dit ce qu'on a confondu. Une question ratée revient un peu plus loin, trois fois au plus. L'IA refait ensuite chaque question sans connaître la réponse prévue : celles qui ont deux bonnes réponses, ou aucune, sont retirées.
- **Fiches** : une par idée du cours, rangées par thème. Une idée n'est « acquise » qu'une fois retrouvée de tête deux fois, à plusieurs jours d'écart.
- **Langue** : les réponses de l'IA suivent la langue d'Iris. Ce qui a été lu ou créé avant un changement de langue reste dans la sienne.

**Podcast** (`podcast.py`, `podcast_view.py`, `shared/voice/`) : un épisode par thème, d'environ cinq minutes, ou plusieurs si le thème a plus de cinq idées. Iris explique, Léa découvre la matière, se trompe comme un élève et se corrige ; l'épisode finit par des questions, avec cinq secondes de silence pour chercher la réponse. Si l'élève a des erreurs à corriger sur ce thème, Léa les fait à sa place. Le texte s'affiche et suit la voix.
- **Ce qui tient le dialogue** : l'IA n'écrit pas librement, elle remplit pour chaque idée les mêmes six répliques (question, comparaison de tous les jours, erreur, correction, lien avec le cours, idée du cours). Une scène incomplète est retirée. Les formules sont retirées des idées qu'on lui donne, et les lettres grecques de ses réponses : à l'oreille, personne ne les suit. Elles restent dans la leçon.
- **Coût** : une demande à l'IA par épisode, à la première écoute. Les deux voix sont fabriquées sur l'ordinateur, sans Internet, deux à trois fois plus vite qu'elles ne parlent.
- **Enregistrer** : le son n'est écrit sur le disque que si l'élève le demande, là où il le choisit (fichier WAV d'environ 15 Mo). Sinon, texte et son sont oubliés en quittant Iris.

**Notes de cours** (`course_draft.py`, `ear.py`, `note_taker.py`, `course_documents.py`, `computer_sound.py`) : Iris écrit ce que dit un cours, puis en fait les mêmes fiches, plan et quiz qu'avec un PDF.

- **Deux façons** : ajouter un fichier vidéo ou audio, ou écouter une vidéo en direct (« Écouter la vidéo », Windows seulement). En direct, la fenêtre laisse la place à un petit panneau où le texte s'écrit au fur et à mesure ; il prend tout ce que joue l'ordinateur, donc mieux vaut couper la musique et les notifications.
- **Plusieurs documents pour un seul cours** : un PDF, six photos au plus et autant d'enregistrements qu'on veut. Ce que dit le professeur est rangé sous la page du PDF dont il parle, les photos aussi. Un PDF est lu dès qu'il est ajouté, pendant que l'élève prépare la suite.
- **Tout se passe sur l'ordinateur** : le son n'est ni envoyé, ni enregistré sur le disque. Il faut installer une fois l'oreille d'Iris (Parakeet, 660 Mo dans `%APPDATA%/iris_agent/ear-parakeet`), depuis cet écran ; une coupure ne fait pas recommencer. Sur un PC portable récent, compter quatre à cinq minutes pour une heure de cours ; en direct, chaque phrase s'écrit deux à cinq secondes après avoir été dite. Vingt-cinq langues d'Europe, reconnues toutes seules.
- **Rien ne se perd** : on peut cliquer sur « Créer mon cours » avant la fin de l'écriture, fermer la fenêtre, ou quitter Iris. Le cours en préparation est gardé dans `tutor_draft.json`, à côté du carnet, et effacé quand le cours est créé.
- **Limites** : un mot est parfois pris pour un autre ; l'IA en est prévenue et corrige d'après le reste du cours. Seul le son d'une vidéo compte, pas ce qu'elle montre : ajouter le PDF des diapositives ou une photo. Le micro (cours en amphi) n'est pas couvert.

**Rien d'inutile dans les fiches, la carte et les questions** : trois barrières. (1) `course_text.py` retire du cours, avant l'IA, ce qui n'est pas de la matière : page de titre, plan, noms, adresses, en-têtes répétés, sources, bibliographie, devoirs à rendre. (2) Les consignes de `teacher_rules.py` demandent à l'IA ce qui serait à savoir pour l'examen, et si les noms et les dates comptent dans cette matière (histoire, droit) ou non. (3) `relevance.py` refuse ensuite les questions sur l'auteur, une date, « la page 4 » ou « l'exemple 3 » ; et une idée ou une fiche dont l'IA ne peut pas citer la phrase dans le cours est écartée (sauf une formule, souvent réécrite). `python scripts/check_tutor_quality.py cours.pdf` montre ce qui est retiré, et avec `--ai` ce que l'IA en fait.

**PDF scannés** (`shared/pdf_text/scanned_pages.py`, Tutor et Aide à la lecture) : sous Windows, une page qui n'est qu'une image est lue par le lecteur de texte fourni avec Windows, sur l'ordinateur, sans Internet et sans compter dans les demandes à l'IA. Compter environ 10 secondes pour 40 pages. Il lit avec la langue française si elle est installée dans Windows, sinon avec celle de l'utilisateur : sans le français, quelques accents sont faux. L'écriture à la main, les pages couchées sur le côté et les formules compliquées sont mal lues.

**Schémas, courbes et tableaux en image** (`shared/pdf_figures.py`, Tutor et Aide à la lecture) : Iris les repère sur l'ordinateur, sans Internet (une page dont il reste un dessin une fois son texte effacé), et envoie à l'IA l'image des plus utiles, six au plus par demande : ce qui a beaucoup de blanc, donc plutôt un schéma qu'une photo. L'explication rejoint le texte de sa page : le résumé, les réponses et les fiches s'en servent. Les autres sont regardés quand une question les nomme (« la page 12 », « la courbe »), et le Tutor regarde ceux des pages étudiées. Un point tiré d'un schéma le dit et demande de vérifier : l'IA lit parfois mal un dessin. L'IA regarde environ une demande par minute et une centaine d'images par jour, tous utilisateurs confondus ; Iris attend son tour une minute au plus, puis continue avec le texte seul. Pas couvert : les cours ajoutés au Tutor avant cette version, et les indices sur une feuille d'exercices.

- **PDF ouvert depuis un site** (`shared/web_file.py`) : au clic, Iris va chercher le même fichier sur le site, le garde en mémoire seulement, et le lit comme un fichier de l'ordinateur (schémas, vrais numéros de page, formules).
- **Article ou page de cours** (`shared/web_figures.py`) : au clic, Iris récupère les images de la page et n'envoie à l'IA que celles qui ressemblent à des schémas, c'est-à-dire dessinées sur un fond uni. Une photo n'est regardée que si une question parle d'une image. Les dessins au format SVG et les graphiques interactifs ne sont pas récupérés.
- **Site qui refuse** (mot de passe, abonnement, robots interdits) : Iris n'a ni les cookies ni le compte de l'utilisateur. Elle garde le texte lu par le navigateur et le dit. Wikipédia exige un contact : Iris lui donne, et à lui seul, l'adresse de ce dépôt.
- **Partout ailleurs** (`modules/article_reader/zone_picker.py`) : « Expliquer une image », sur la carte de la page ou au clic droit sur l'icône d'Iris. L'utilisateur entoure une zone de l'écran, dans n'importe quelle application (Word, PowerPoint, vidéo), et seule cette zone part à l'IA. La photo de l'écran est prise à ce moment-là, reste en mémoire et disparaît aussitôt. Une image qui ne fait qu'illustrer donne une phrase, sans points à retenir.

L'envie de réviser se reconnaît à plusieurs signes (`study_sites.py`, `study_signs.py`), sans rien envoyer :

- **Le site** : soutien scolaire, plateforme de l'école (Moodle, Canvas, Classroom…), cours en ligne, fiches, langues, code informatique, code de la route, certifications. Jamais sur leur page d'accueil.
- **Le nom du document** : « Lecture_chapter4.pdf », « TD3.docx », « Partiel macro 2025.pdf ».
- **Le titre** : « exercices corrigés », « fiche de révision », « Lecture 4 », y compris pour une vidéo.
- **Le contenu** : il faut deux indices différents (exercice numéroté, théorème, QCM, chapitre, corrigé…). Un seul suffit si l'on est déjà accompagné, ou si l'on vient de chercher un cours dans un moteur de recherche.

Iris se tait sur les messageries, pendant une épreuve chronométrée et pendant un quiz de l'école. Il n'écoute jamais une vidéo de lui-même : seulement après un clic sur « Écouter la vidéo », et jusqu'à « Terminer ».

**Une seule pastille** (`shared/page_corner`) sert au Tutor et à l'Aide à la lecture. Sur un cours en PDF, sa carte a deux rubriques, « Réviser » et « Lire » ; sur une page de cours, seulement réviser ; sur un article web ou un autre PDF, résumer ou expliquer. Un lien discret vers le Tutor s'ajoute sur un PDF, une encyclopédie ou une page qui parle un peu de cours. Elle disparaît tant qu'un panneau d'Iris est ouvert.

La page est lue **sur l'ordinateur**, et rien n'est enregistré tant qu'on n'ouvre pas le Tutor dessus. Un cours ouvert ou ajouté dans le Tutor est gardé dans `tutor.db`, et effacé avec sa matière (« Supprimer cette matière »). Seules les pages étudiées partent à l'IA (7 000 caractères au plus par demande), avec l'image de leurs schémas ; tout le cours part de la même façon, partie après partie, si on demande « Lire mon cours ». Pour un quiz, une leçon, un podcast ou un entraînement, partent aussi les idées du thème et les erreurs qu'on y a faites. Tutor ignore les pages avec un mot de passe. L'adresse d'une page n'est donnée qu'à son propre site, au clic, pour en lire le PDF ou les images ; jamais à l'IA, ni dans les journaux. L'IA (Groq) est **coupée par défaut** : elle s'allume dans les réglages du module ou dans l'écran Consentements (consentement `CLOUD_TUTORING`), jamais dans le panneau. Rien ne part avant un clic ; ensuite, les réponses à l'exercice où l'on a demandé de l'aide sont relues par l'IA jusqu'à la réussite ou la fermeture du panneau. Cours, fiches, notions et erreurs restent sur l'ordinateur. Si Groq demande d'attendre moins d'une minute, Iris le dit et reprend seule. Tutor est prévu dans le Plan Pro : tant que les plans payants n'existent pas, il marche pour tout le monde.

Aide à la lecture (« Article Reader » dans l'app, `modules/article_reader`) : allumée par défaut sous Windows, elle s'éteint et se rallume aux mêmes endroits. Sélectionner du texte dans une autre appli affiche une petite barre (« Résumer », « Expliquer ») ; un PDF ouvert affiche la pastille commune en bas à droite de sa fenêtre, tout comme un article web (Chrome, Edge, Firefox…), sans rien sélectionner. Iris reconnaît un article sur l'ordinateur, à ses vraies phrases : accueils, rubriques, boutiques, messageries, vidéos et recherches n'affichent rien. Son texte est relu au moment du clic, jamais gardé, et envoyé à l'IA seulement après l'accord. Si le site ne montre que le début (article réservé aux abonnés), Iris le dit. Éteinte, elle ne regarde plus ni la souris ni les fenêtres. Retirer l'accord `cloud_reading` (réglages du module ou écran Consentements) ferme le panneau et arrête une lecture en cours. Prévue dans le Plan Pro : tant que les plans payants n'existent pas, elle marche pour tout le monde. « Garder dans mes notes » enregistre un résumé et ses questions sur le PC (`article_reader_notes.db`, pas encore chiffré, comme les autres bases) ; les notes s'ouvrent et se suppriment dans les réglages du module, et rien n'est gardé sans ce clic. Le bouton de lecture dit le résumé à voix haute, en français ou en anglais selon la langue de la lecture : la voix est fabriquée sur l'ordinateur (Pocket TTS, processus séparé), aucun texte ne part sur Internet et le son n'est pas gardé. Un seul panneau est ouvert à la fois, tous modules confondus.

Un cycle Pomodoro compte 4 sessions de travail par défaut, puis une pause longue ; le nombre de sessions par cycle et de cycles se règle dans l'écran de Focus Guard. Après le dernier cycle, une popup demande s'il faut repartir et attend la réponse. En Pomodoro, l'alerte de distraction arrive au bout d'un cinquième de la session de travail, 5 minutes au plus. Le temps concentré ou distrait compte à toute heure, dans tous les modes. Seules les alertes du mode Libre suivent les horaires de bureau ; Pomodoro et Deep Work alertent à toute heure, et « Forcer inactive » arrête tout, comptage compris. Un PC Windows verrouillé ne compte rien. Sur l'Accueil, le graphique par heure est centré sur l'heure en cours (5 heures avant, 5 après) : après minuit, il montre aussi la fin de la veille. Le résumé de fin de journée ne change pas : une fois par jour, à la fin des horaires de bureau. Toutes les popups partagent le même style et le même emplacement (`modules/focus_guard/capsule.py`) et s'affichent une seule à la fois (`modules/focus_guard/popups.py`).

Si Iris prend une page ou une appli de travail pour une distraction, le bouton « C'est du travail » de l'alerte la retient pour toujours : dans un navigateur, cette page précise (son titre exact), ailleurs, toute l'appli. En Deep Work, le bouton est proposé quand la même page est rangée deux fois de suite. La liste se consulte et se corrige dans l'écran de Focus Guard, section « Toujours du travail » ; elle reste sur l'ordinateur (`focus_guard_work_list.db`).

Deep Work coupe les notifications du système et les rétablit en sortant. Si Iris s'arrête brutalement entre les deux, elles reviennent au lancement suivant.

Les réglages (horaires, forçage, durées et cycles Pomodoro, popups, rappel de pause, résumé de fin de journée, thème, langue, réduction à la fermeture) sont conservés d'un lancement à l'autre. Le mode en cours (Pomodoro/Deep Work) et la mise en pause ne le sont pas : Iris redémarre toujours en mode Libre, surveillance active.

La page « À faire » (`modules/planner`, `shared/launcher/todo_page.py`) garde les tâches, les devoirs et les examens, avec ou sans date, rangés par urgence. L'Accueil rappelle ce qui est en retard, ce qui est à faire dans les 7 jours et les examens des 14 prochains jours. Un examen passé se range tout seul dans « Terminé ». Tout est gardé sur le PC (`planner.db`, pas encore chiffré, comme les autres bases) ; rien n'est envoyé tant qu'aucun compte n'est connecté dans le Calendrier. Supprimer une tâche demande confirmation.

La page « Calendrier » (`shared/launcher/calendar_page.py`, `modules/planner/calendar_file.py`) montre, mois par mois, les tâches datées, les agendas en ligne et les agendas importés. Sous le mois, les tâches du jour choisi se cochent, se modifient et se suppriment comme dans « À faire » ; les évènements se modifient et se suppriment aussi, dans le compte connecté d'où ils viennent, ou seulement dans Iris s'ils viennent d'un fichier importé. « Importer un agenda » accepte un fichier .ics ou le .zip que donne Google Agenda, avec les cours répétés, les séances déplacées ou annulées et les fuseaux horaires ; Iris garde un an en arrière et deux ans en avant. Importer à nouveau le même agenda remplace l'ancien, après confirmation. « Exporter mes dates » écrit les tâches datées qui restent à faire dans un fichier .ics, en journées entières. Un fichier d'agenda vient d'Internet : sa taille (10 Mo), sa durée de lecture et son nombre d'évènements sont bornés, et ses textes sont toujours affichés en texte simple.

« Mes comptes », sur la même page, connecte jusqu'à cinq comptes Google et cinq comptes Outlook (`modules/planner/agenda_sync.py`), par exemple le personnel et celui de l'école. Chacun se connecte avec son propre compte, dans son navigateur : Iris ne voit jamais le mot de passe, et le PC parle directement à Google ou à Microsoft, sans serveur d'Iris. Ensuite tout se fait seul, au démarrage, toutes les demi-heures, à l'ouverture de la page et après un changement dans les tâches :

- **Du compte vers Iris** : tous les agendas affichés dans le compte, un an en arrière et deux ans en avant. Titre, lieu et heures seulement, jamais les invités ni les descriptions. Un agenda partagé entre deux comptes n'est montré qu'une fois.
- **D'Iris vers le compte** : les tâches, devoirs et examens datés, en journées entières, dans un agenda « Iris » créé pour ça. Une tâche cochée y prend un « ✓ », une tâche supprimée en disparaît. Seule, Iris ne modifie rien d'autre dans le compte, et n'y efface que ce que cet ordinateur a envoyé. Les tâches sans date restent dans Iris. Avec plusieurs comptes du même service, seul le premier reçoit les tâches, pour ne pas les voir en double sur un téléphone.
- **Un évènement changé à la main** : « Modifier » (titre, lieu, dates, heures) et « Supprimer », après confirmation, agissent tout de suite dans le compte. Seul ce qui a changé est envoyé. Dans une série, une seule séance change. Un évènement importé, copié ou reçu de quelqu'un ne change que chez l'utilisateur. Un vol ou une réservation que Google a lu dans un mail devient un évènement ordinaire quand on le modifie : Google refuse d'en changer le titre et les dates. Une réunion que l'utilisateur organise change aussi chez ses invités, qui reçoivent un mail de Google ou d'Outlook : la fenêtre et son bouton (« Enregistrer et prévenir ») le disent avant. Pas de bouton pour la réunion d'un autre que ses invités peuvent modifier pour tout le monde, un anniversaire ou un agenda en lecture seule.

L'accès est gardé dans le trousseau du système. « Se déconnecter » le rend à Google et retire les évènements d'Iris ; l'agenda « Iris » reste dans le compte. Un compte d'école ou d'entreprise peut être bloqué par son administrateur. Sans l'inscription décrite dans Packaging, « Mes comptes » n'apparaît pas.

Le Portfolio s'ouvre depuis « Modules » ou depuis sa tuile sur l'Accueil (`shared/launcher/portfolio_screen.py`) : ses pages sont des onglets de cet écran, pas des entrées de la barre latérale. Le choix de la devise, en haut (euro, dollar américain, livre, franc suisse, yen, dollar canadien, dollar australien ou yuan), vaut pour tous les onglets ; les idées, elles, restent calculées en euros ou en dollars.

L'onglet « Vue d'ensemble » (`shared/launcher/overview_page.py`) s'ouvre en premier : une recherche, les idées du moment à gauche, et à droite un sujet par famille, celui qui a le plus bougé par rapport à d'habitude. Chaque idée et chaque sujet y garde son argument contraire, et « Tout voir » ouvre l'onglet complet.

L'onglet « Ton portefeuille » (`shared/launcher/holdings_page.py`, `modules/portfolio/holdings.py`) dit ce que valent tes placements, ce qu'ils risquent et de quoi ils dépendent, sans IA.

- **Entrer ses achats** : à la main (quelques lettres du nom, la quantité, le prix payé, la date si elle est connue), ou en ouvrant le relevé de n'importe quel courtier (CSV, Excel ou PDF). Iris reconnaît les colonnes à leur intitulé, en français, en anglais ou en allemand, et chaque ligne se vérifie avant d'être enregistrée. Jamais d'identifiant de courtier.
- **Ce qu'il vaut** : gain ou perte, part due aux monnaies, et ce qu'aurait donné le même argent placé aux mêmes dates dans un fonds Monde. Huit devises au choix.
- **Risque** : huit mesures, chacune comparée au fonds Monde (variations, pire baisse, mauvaise semaine, rendement par unité de risque avec sa marge d'erreur, nombre de paris vraiment différents...), trois alertes au plus, et de quoi imaginer une mauvaise nouvelle : une société, une monnaie ou la Bourse entière qui tombe.
- **Avant d'acheter** : ce qu'un achat changerait au risque et à la diversification.
- **Rien ne sort du PC** : les achats sont chiffrés (AES-256), avec une clé rangée dans le trousseau du système. Iris télécharge les cours de tous les titres, jamais seulement des tiens : personne ne peut donc deviner ce que tu possèdes.
- **Limites** : les mesures rejouent la composition d'aujourd'hui depuis septembre 2025, faute d'historique gratuit plus long : elles décrivent le passé, elles ne prédisent rien. Le contenu exact d'un fonds n'a pas de source gratuite ; quand son nom ne suffit pas, Iris écrit « inconnu ».

L'onglet « Idées » (`modules/portfolio`, `shared/launcher/ideas_page.py`) montre des sociétés dont les ventes montent d'au moins un quart en un an et dont l'action a perdu au moins 30 %, sans qu'Iris en trouve la raison dans leurs comptes, ni, aux États-Unis, dans leurs annonces. **Iris n'est pas un conseiller financier** : la liste est la même pour tout le monde, et la page le rappelle.

- **Rien à demander, aucune donnée personnelle envoyée** : Iris télécharge toutes les quatre heures un petit fichier public, préparé une fois par nuit pour tous (voir CI). Aucun compte, aucune clé, aucune IA. Le PC en garde la dernière copie (`portfolio/` dans le dossier de données) et refuse un fichier abîmé.
- **Trois idées au plus**, jamais deux qui bougent ensemble, et d'abord dans des parties du monde différentes. « Rien de solide » est une réponse normale. Des cours de plus de dix jours : aucune idée.
- **Chaque fiche montre sans clic** l'argument le plus fort contre l'idée, ce qui prouverait qu'elle est fausse, la date du cours, la période des comptes et leurs sources. S'il en manque un, l'idée n'est pas publiée.
- **Hors des États-Unis**, les règles sont les mêmes, avec des comptes par semestre. Aucune source gratuite ne suffit seule, donc plusieurs sont réunies : cours et comptes de Sparcero, contrôlés par les comptes annuels officiels quand Iris les a (plus de 2 % d'écart sur les ventes : société écartée), et liens vers les documents officiels pour la France. Une perte avant impôt écarte aussi la société. La fiche dit ce qui manque : annonces non lues, rachats inconnus, pas de lien public ni de date de sortie des comptes hors de France.
- **Écartées** : beaucoup d'actions créées, croissance achetée en rachetant d'autres sociétés, marge en baisse, ventes qui ralentissent, plus d'argent qui sort que d'argent qui rentre, perte dans l'activité, prévisions ou commandes en baisse, banques, assureurs et foncières, comptes qu'Iris ne lit pas avec certitude. La page dit combien de sociétés sont tombées à chaque étape.
- **Suivi public** : toutes les idées du tri sont suivies un an, ratées comprises, et comparées à un fonds Monde. Tant qu'aucun cours n'est sorti depuis le jour où l'idée a été trouvée, la page écrit « trop tôt » au lieu de 0 %. Si, sur au moins 20 idées d'un an, elles ne font pas mieux que lui, Iris le dit et n'en montre plus.
- **Résultats incertains** : quand une action saute en un jour sans explication, son résultat est compté au pire et le dit ; quand ses cours s'arrêtent, il est daté. Les deux restent dans la moyenne.
- **Prévisions de la direction** : abaissées, annoncées vers le bas de la fourchette, plus petites que les précédentes, ou « révisées » sans dire qu'elles montent, elles écartent la société.
- **Marchés et thèmes** : le bouton « Filtrer » permet de choisir ce qui intéresse (France, Asie, santé, énergie…). Cela cache des idées, sans en changer aucune.
- **Euro ou dollar** : la recherche est faite deux fois chaque nuit, avec les cours en euros puis en dollars (chaque cours converti au taux de la BCE de son propre jour). Chaque devise a donc sa liste et son bilan, les mêmes pour tous ceux qui la choisissent. Les ventes restent dans la devise des comptes. Sans liste en dollars, la page montre celle en euros et le dit.
- **Limites** : aux États-Unis, seulement les sociétés qui publient chaque trimestre et dont l'action s'échange aussi en Europe ; ailleurs, celles qui ont un cours en euros dans une bourse qui permet de le redonner, et les 300 plus échangées parmi celles qui ont chuté. Un marché sans idée reste vide : aucune règle ne baisse pour le remplir. Iris lit des titres de presse, mais ni les articles, ni les décisions de justice ou des autorités (un médicament refusé, une enquête) : la page le dit, montre les titres de la semaine qui citent la société, et ouvre une recherche d'articles d'un clic.

L'onglet « Tendances » (`shared/launcher/trends_page.py`, `modules/portfolio/use_cases/measure_trends.py`) suit 54 sujets : matières premières, secteurs, pays, obligations d'État et devises. Il est préparé chaque nuit, comme les idées, et le même pour tout le monde.

- **Visible sans clic** : l'évolution sur un mois, six mois et un an, à côté de celle d'un fonds Monde, et l'argument le plus fort contre le sujet (déjà beaucoup monté, retombé, moins bien que le fonds Monde, contrats à terme, thème à la mode…).
- **Ordre** : ce qui a bougé plus que d'habitude ce mois-ci d'abord, deux sujets par famille, puis tous en un clic. Aucun sujet n'est retiré quand il baisse.
- **Ce qui bouge en même temps** : liens mesurés sur un an, une fois retirés les mouvements de toute la bourse, et gardés seulement s'ils tiennent dans chaque moitié de l'année.
- **Produits à étudier** : ETF et produits cotés, du moins cher au plus cher, avec leur code ISIN et leurs frais annuels, ou « frais à vérifier ». Jamais de produit qui multiplie les gains et les pertes.
- **Liens vérifiés** : douze liens qu'on lit partout (pétrole et dollar canadien, or et taux américains, puces et intelligence artificielle…), mesurés sur trois mois, six mois et un an, avec leur marge d'erreur, sans les journées extrêmes, et une deuxième fois dans une autre devise. Iris dit si chacun tient, s'il s'est défait, s'il est récent, trop faible, à l'envers, ou s'il ne vient que de la monnaie choisie. Il cherche aussi si l'un annonce l'autre, et ne le croit que s'il le voit deux fois. Un lien n'est pas une cause : la page le rappelle.
- **Huit devises** : tout est mesuré dans chacune.
- **Limites** : l'évolution ne compte pas les dividendes versés. Iris ne sait pas pourquoi un prix bouge : l'onglet « Actualité » donne des pistes, pas des preuves. Des cours de plus de dix jours : aucune tendance.

L'onglet « Actualité » (`shared/launcher/news_page.py`, `modules/portfolio/use_cases/measure_attention.py`) dit de quoi parle la presse économique mondiale, et ce que les prix en ont fait. Il est préparé chaque nuit, le même pour tout le monde, sans IA.

- **Trois choses séparées** : ce que la presse rapporte (des titres, avec leur lien), ce qu'on peut en supposer (écrit d'avance, avec les gagnants, les perdants et ce qui rendrait la suite fausse), et ce que les prix ont fait depuis.
- **Événements suivis** : route du pétrole, dépenses dans l'IA, taux qui baissent ou qui montent, guerre commerciale, limites sur les puces, réarmement. Un événement n'est montré que si au moins deux sites reconnus en parlent cette semaine.
- **« Comme prévu », « À l'inverse » ou « Pas net »** : le mouvement du prix est comparé à ses mouvements habituels, une fois retiré celui de toute la bourse. Une supposition contredite reste affichée.
- **Vingt et un sujets** : leur part dans tous les titres, semaine par semaine sur un an, à côté de leur prix. Beaucoup de bruit et un prix déjà très haut donnent « Emballement », une mise en garde.
- **Limites** : des titres en anglais, reconnus par des mots, jamais le texte des articles. Un même texte repris par plusieurs sites n'est compté qu'une fois.

L'onglet « Économie » (`shared/launcher/economy_page.py`, `modules/portfolio/use_cases/update_economy.py`) donne les chiffres officiels qui pèsent sur presque tous les placements, et ce qu'ils changent d'habitude. Il est préparé chaque nuit, sans IA.

- **Taux** : ce que rapporte l'argent prêté aux États, dans la zone euro et aux États-Unis, à trois mois, deux ans et dix ans, comparé à l'an dernier (Banque centrale européenne, Trésor américain).
- **Hausse des prix** : zone euro, cinq pays européens et États-Unis (Eurostat, BLS). **Croissance** : quinze pays (Banque mondiale).
- **Paris des fonds** : ce que les fonds spéculatifs ont acheté ou vendu à terme sur sept matières premières et huit monnaies, comparé à leurs trois dernières années (CFTC). Un camp très chargé est une mise en garde, jamais une annonce ; elle est rappelée dans le détail de la tendance. **Gaz en réserve** aux États-Unis (EIA).
- **Limites** : chaque chiffre a sa date, et disparaît s'il devient trop vieux. Il manque les réserves de pétrole, les prix à terme et les taux des autres pays, faute de source gratuite utilisable pour tout le monde.

L'onglet « Jeunes sociétés » (`shared/launcher/young_page.py`, `scripts/market_data/young_companies.py`) montre des sociétés à surveiller, à part des idées. Il est préparé chaque nuit, sans IA.

- **D'abord une mise en garde** : sur 9 195 arrivées en bourse américaines de 1975 à 2021, 60 % valaient moins trois ans après leur premier jour (étude de Jay Ritter, université de Floride).
- **Arrivées en bourse** : les sociétés dont l'action s'échange depuis moins de deux ans, avec leurs ventes, leur résultat, l'argent qui leur reste, et tout ce qui doit alerter : aucune vente, des pertes, moins d'un an d'argent devant elles, un prix très élevé.
- **Sociétés privées** : ce qu'elles déclarent avoir levé auprès de la SEC, et celles que l'Europe finance (EIC Accelerator). On ne peut pas en acheter l'action ; leur valeur, leurs ventes et leurs pertes sont inconnues, et la page l'écrit au lieu de les deviner.
- **Limites** : les arrivées en bourse d'Europe et d'Asie manquent, faute de date fiable. La SEC ne contrôle pas les montants déclarés. Rien ne relie ces sociétés à un sujet à la mode.

L'onglet « Actions et ETF » (`shared/launcher/securities_page.py`, `modules/portfolio/security_catalog.py`) retrouve un titre parmi les 30 000 qui s'échangent en Europe.

- **Pas besoin du nom exact** : quelques lettres suffisent (« sp500 », « total energies », « bmw »), sans accent ni ponctuation. Une faute de frappe est rattrapée seulement si rien ne correspond à ce qui est écrit, et la page le dit.
- **Code ISIN** : tapé en entier ou en partie. Une erreur dans le code est signalée grâce à son chiffre de contrôle.
- **Pour ne pas confondre deux ETF** : chaque ligne montre le code et ce que l'ETF fait de ses dividendes (il les garde ou les verse). Si la liste officielle n'est pas claire, « à vérifier ». Les ETF qui multiplient les pertes ou parient sur la baisse sont signalés.
- **Ce qui est tapé reste sur le PC** : la liste entière (environ 0,5 Mo) est téléchargée à la première ouverture de la page, puis au plus une fois par jour.
- **Limite** : les titres échangés en Europe seulement. Ni les fonds des banques, ni les obligations, ni les cryptomonnaies. Le symbole boursier (« AAPL ») n'est pas dans la liste.

La **fiche d'une société** (`shared/launcher/company_page.py`, `modules/portfolio/company_sheets.py`) s'ouvre avec « Voir sa fiche », sur une idée ou un résultat de recherche. Elle est calculée sur le PC, sans IA, à partir des rapports officiels.

- **Ce qu'elle dit** : son cours et sa valeur en bourse ; ce qu'il faut regarder d'abord dans son métier (une banque ne se lit pas comme une usine) ; ce qui s'améliore et ce qui se dégrade, en un an et au dernier trimestre ; ce qui mérite d'être vérifié dans ses comptes ; ses derniers exercices ; et 65 indicateurs, chacun expliqué, comparé à son passé et aux sociétés du même métier.
- **Un chiffre lu juste, ou pas du tout** : un chiffre absent est un tiret, avec la raison ; un chiffre approché porte « ≈ », avec la raison. La fiche ne dit ni d'acheter ni de vendre, ne donne ni note ni prix cible.
- **Rapport en PDF** : « Enregistrer en PDF » écrit la même chose, sources comprises, là où on le demande.
- **Personne ne sait laquelle est lue** : le PC télécharge les comptes de tout un métier, pas ceux d'une société.
- **Limite** : 1 851 sociétés américaines et 288 françaises au 26 décembre 2026. Les comptes des autres pays ne peuvent pas être redonnés gratuitement : ces sociétés n'ont que la fiche de leur cours (voir ci-dessous). Les comptes français ne disent pas le métier : seules les banques et les assurances françaises sont comparées à d'autres.

La **fiche d'un titre d'après ses cours** (`shared/launcher/price_page.py`, `modules/portfolio/price_sheets.py`) existe pour chaque titre dont Iris suit le cours : 8 437 au 26 décembre 2026, dont 3 080 ETF et des actions de dizaines de pays (Norvège, Japon, Canada…). Elle s'ouvre depuis une recherche, un produit des tendances, une ligne du portefeuille ou la fiche d'une société.

- **Ce qu'elle montre** : le dernier cours, une courbe d'un an à côté de celle d'un fonds Monde, l'évolution sur un mois, six mois et un an, la monnaie et l'endroit dont le titre dépend (même s'il s'achète en euros), ce qu'il a perdu dans les mauvaises semaines, sa pire baisse et la part de ses mouvements qui suit la bourse mondiale. Les règles sont celles du portefeuille : un titre est mesuré comme s'il y était seul.
- **Pour un ETF** : ce qu'il fait des dividendes, ses frais quand Iris les connaît (76 des 79 produits suivis dans les tendances), et une mise en garde s'il multiplie les mouvements de la bourse ou parie sur sa baisse.
- **Ce qu'elle ne sait pas** est écrit sur la page, avec l'endroit où le trouver : composition, taille et écart avec l'indice n'ont pas de source gratuite. Moins d'un an de cours : pas de mesure du risque.
- **Rien n'est envoyé** : Iris télécharge les cours de tous les titres une fois par jour (moins de 2 Mo), les mêmes que pour le portefeuille.

Au tout premier lancement (avant la toute première ouverture de l'écran d'accueil), une présentation (`shared/launcher/onboarding_wizard.py`, entièrement en QML — `shared/launcher/qml/Onboarding.qml`) s'affiche en 4 écrans : Découvrir (ce qu'Iris fait, selon les modules disponibles sur ce système), Les modules (une scène animée par module du catalogue, textes issus de `module_catalog.py`, jamais de copie inventée en double ; chaque scène ne montre que ce que le module fait vraiment), L'IA (un Oui/Non par module qui envoie des données à Groq, avec ce qui est envoyé ; seul Focus Guard a déjà « Oui ») et C'est prêt (horaires de surveillance, modules aidés par l'IA, interrupteur de lancement au démarrage — même réglage que le menu de l'icône système). Choix de langue FR/EN dès le premier écran. Elle se ferme (quel que soit le bouton utilisé) en posant un marqueur dans `app_data_dir()` et ne réapparaît plus ensuite, sauf une fois sur l'écran « L'IA » si une mise à jour ajoute un module dont l'accord n'a jamais été demandé. Fermer sans répondre vaut « non ». Un nouveau module qui utilise l'IA ajoute sa ligne dans `shared/launcher/ai_uses.py`.

Fermer la fenêtre principale ne quitte pas Iris : elle se masque, Focus Guard continue de tourner en arrière-plan, et une icône apparaît dans la barre d'état système (clic pour rouvrir, menu pour activer le lancement au démarrage de Windows ou quitter réellement). Les deux réglages correspondants ("Lancer Iris au démarrage de Windows", "Réduire dans la barre des tâches à la fermeture") sont dans l'écran Réglages. "Lancer au démarrage" est activé automatiquement à la toute première exécution (`shared/app_autostart.py::ensure_autostart_default_on_first_run`, marqueur dans `app_data_dir()`) — le désactiver depuis les Réglages est définitif, jamais réactivé tout seul ensuite. Relancer `main.py` pendant qu'une instance tourne déjà ramène simplement la fenêtre existante au premier plan, sans démarrer un second Focus Guard.

## Packaging

Linux (AppImage + .deb) et Windows (NSIS) — macOS reste à faire, voir Roadmap.

**Linux**, doit tourner sur un vrai Linux (PyInstaller ne fait pas de cross-compilation) :

```bash
pip install -r requirements.txt pyinstaller pillow
bash packaging/linux/build_all.sh   # gèle avec PyInstaller, puis construit les 2 formats dans dist/
```

Produit `dist/Iris-Agent-<version>-x86_64.AppImage` et `dist/iris-agent_<version>_amd64.deb`. Les deux ont été vérifiés pour de vrai (pas seulement « ça build ») : AppImage lancée sous un vrai serveur X (Xvfb) ; `.deb` installé via `apt-get install ./iris-agent_*.deb` sur un conteneur Ubuntu 24.04 neuf, sans aucune des libs Qt6/XCB préinstallées — `apt` les a toutes résolues depuis `Depends:` (`packaging/linux/deb/control.template`) et l'app démarre sans erreur de plugin manquant. Détail de la vérification : `.claude/registry.md`.

**Windows**, doit tourner sur un vrai Windows, environnement Python activé, avec `pyinstaller` (`requirements-dev.txt`) et NSIS (`makensis.exe` — `winget install NSIS.NSIS`) :

```powershell
powershell -ExecutionPolicy Bypass -File packaging\windows\build_installer.ps1
```

Prépare d'abord le correcteur de Writing Coach (`scripts/build_language_tool.py`) et les voix d'Iris (`scripts/build_voice.py`) s'ils manquent, puis produit `dist\Iris-Agent-Setup-<version>.exe`, qui contient tout : LanguageTool, son Java, Pocket TTS, les polices des formules et les écrans QML (`packaging/iris_agent.spec`). L'utilisateur n'a rien d'autre à installer, ni compte à créer, ni Internet à avoir pour les fautes et la lecture à voix haute. Les composants sont pris seulement dans Python et Windows, jamais dans un autre logiciel du PC. Les licences des logiciels embarqués sont dans `packaging/THIRD_PARTY_NOTICES.txt`. Un fichier ajouté à côté du code, ou un nouveau module QML, doit être dans la recette : `tests/test_packaging.py` échoue sinon.

Si Iris est ouvert, l'installeur et la désinstallation demandent de le quitter, sans jamais le fermer de force. Une mise à jour efface les fichiers de la version précédente. La désinstallation n'efface que ce qu'Iris a installé, jamais le reste du dossier choisi ; les réglages et l'historique restent dans `%APPDATA%/iris_agent`.

**L'IA, sans clé dans l'application.** Une clé mise dans un exécutable peut toujours en être extraite, même chiffrée : cet installeur n'en contient aucune. Ceux qui reçoivent Iris n'ont pourtant rien à entrer : l'application parle à un relais (`relay/worker.mjs`, Cloudflare Workers, offre gratuite), seul à connaître la clé. Il se cache derrière un code d'accès et n'accepte que les demandes d'Iris (deux modèles, taille limitée, 20 par minute et 50 par jour pour une même connexion Internet) et ne garde ni texte ni réponse, seulement le nombre de demandes du jour, effacé à minuit. Sans relais, les fautes, le ton et les pièces jointes marchent quand même. Mise en ligne, avec Node.js et un compte Cloudflare :

```powershell
cd relay
npx wrangler login                      # ouvre le navigateur
npx wrangler deploy                     # affiche l'adresse du relais (quelques minutes avant qu'elle réponde, la première fois)
npx wrangler secret put GROQ_API_KEY    # demande la clé ; personne ne peut la relire ensuite
npx wrangler secret put ACCESS_CODE     # un code au hasard : python -c "import secrets; print(secrets.token_urlsafe(24))"
```

Écrire ensuite l'adresse suivie du code (`https://…workers.dev/<code>`) dans `relay/address.txt`, puis fabriquer l'installeur : il l'embarque. Ce fichier n'est jamais envoyé dans git, qui est public. Changer de clé : relancer `secret put GROQ_API_KEY`, sans refaire l'installeur. Quelqu'un abuse du relais : changer le code, puis redonner un installeur. Une clé personnelle dans le trousseau passe toujours avant le relais. Les limites de Groq se comptent par compte : tout le monde partage les mêmes demandes par jour.

**Google Agenda et Outlook : inscrire Iris une fois.** Ceux qui reçoivent Iris n'ont qu'à cliquer « Se connecter ». Avant, Iris doit être connue des deux services ; un seul suffit pour commencer.

1. **Google**, gratuit, sur [console.cloud.google.com](https://console.cloud.google.com) : créer un projet, activer « Google Calendar API », puis remplir l'écran d'accord (« Google Auth Platform ») avec le nom d'Iris, une adresse de contact et le public « Externe ». Dans « Accès aux données », ajouter `calendar.calendarlist.readonly`, `calendar.events` et `calendar.app.created`. Dans « Clients », créer un client de type **Application de bureau** : il donne un identifiant et un code.
2. **Microsoft**, sur [entra.microsoft.com](https://entra.microsoft.com), avec un abonnement Azure (l'offre étudiante ne demande pas de carte bancaire, mais l'université peut bloquer les inscriptions d'applications ; sinon, un compte Microsoft personnel et l'offre gratuite, carte demandée) : inscrire une application ouverte à tous les comptes, professionnels, scolaires et personnels ; plateforme « Applications mobiles et de bureau » avec l'adresse de retour `http://localhost` ; autorisations déléguées `Calendars.ReadWrite` et `offline_access`. Elle donne un identifiant, sans code.
3. Écrire le tout dans `accounts/identity.json`, puis relancer Iris ou refaire l'installeur, qui l'embarque :

```json
{"google": {"client_id": "…", "client_secret": "…"}, "outlook": {"client_id": "…"}}
```

Ce fichier n'est jamais envoyé dans git : une copie d'Iris pourrait se faire passer pour elle. Il est lisible dans l'application installée, comme pour toute application de bureau (Google le prévoit et ne considère pas ce code comme secret) : il n'ouvre l'agenda de personne, seul l'accord de l'utilisateur dans son navigateur le fait.

Limites de Google : en mode « Test », 100 personnes ajoutées à la main, à reconnecter tous les 7 jours ; en « Production » sans validation, un écran d'avertissement et 100 personnes en tout. Au-delà, il faut la validation de Google (voir Phase 4).

Ancienne méthode, à éviter, avec la clé dans l'installeur :

```powershell
powershell -ExecutionPolicy Bypass -File packaging\windows\build_installer.ps1 -WithSharedKey
```

La clé est demandée sans s'afficher, gardée dans le trousseau à part de la clé personnelle, et livrée dans `dist\Iris-Agent-Setup-<version>-prive.exe`. Au premier lancement, Iris la range dans le trousseau de la personne et efface le fichier (`shared/security/shared_key.py`) ; une clé personnelle passe toujours avant. **Ne jamais publier cet installeur** : la clé peut en être extraite. Utiliser une clé réservée à cet usage, pour pouvoir la supprimer chez Groq sans couper la sienne.

Installeur par utilisateur (`$LOCALAPPDATA\Programs\IrisAgent`, pas de prompt UAC, cohérent avec le lancement au démarrage déjà en `HKEY_CURRENT_USER`). Environ 480 Mo à télécharger, 830 Mo installés, dont 450 pour la voix ; compter une vingtaine de minutes pour le construire. Contenu vérifié depuis un paquet construit avec cette recette : voix, son, formules, présentation. Installation et désinstallation, avant l'ajout de la voix, vérifiées pour de vrai sur une vraie machine Windows, sans Python et avec un dossier de données vide : correcteur prêt en 20 s, installation silencieuse (`/S`), lancement de l'exécutable installé (reste bien en vie), raccourcis Menu Démarrer + Bureau créés (y compris quand le Bureau est redirigé vers OneDrive), entrée dans "Applications" (registre `Uninstall\IrisAgent`), puis désinstallation silencieuse — dossier d'installation, raccourcis, entrée registre et entrée de lancement au démarrage (si active) tous correctement supprimés.

## Sécurité

Règles non négociables : secrets uniquement via `keyring`, aucune clé dans l'application (relais), adresse du relais et identité d'Iris chez Google et Microsoft (`accounts/identity.json`) jamais dans git, accès aux agendas dans le trousseau et droits réduits au strict nécessaire, évènements de l'utilisateur changés seulement quand il clique, adresses des demandes jamais dans le journal, portefeuille chiffré sur le PC et jamais envoyé, même à l'IA, installeur `-prive` (clé Groq incluse) jamais publié, jamais de carte bancaire brute (tokenisation Stripe), audio 100% local, screenshots en RAM uniquement, confirmation explicite avant tout paiement, entitlements vérifiés côté serveur. Détail : `.claude/security.md`.

## Roadmap

- [x] Phase 0 — Reset : arborescence Clean Architecture posée
- [x] Phase 1 — MVP : coquille UI posée (`shared/launcher/home_window.py`) — 6 écrans navigables (Accueil, Bilan, Modules, Consentements, Réglages, détail Focus Guard), 4 thèmes et FR/EN à bascule dynamique (`shared/ui_theme/theme.py`, `shared/i18n/`) ; présentation de premier lancement faite (`shared/launcher/onboarding_wizard.py`, demande de Gaston, 2026-12-16) ; **Focus Guard (détection, Pomodoro, bilan réel) branché pour de vrai** — `main.py` (racine de composition) injecte un `FocusGuard` réel (détection, Pomodoro, bilan quotidien/hebdo/mensuel, popups d'alerte/pause/fin de journée, icône de la zone de notification, garde mono-instance, démarrage auto, consentement IA) dans tous les providers/callbacks de `HomeWindow` — les chiffres/réglages affichés ne sont des gabarits de présentation que si aucun provider n'est fourni (ex. `scripts/dev_home_window.py`, les tests). Migration PyQt6 → PySide6 faite (décision avec Gaston, 2026-12-16, voir `.claude/registry.md`) ; portage en Qt Quick/QML pour un rendu plus soigné terminé : la rangée héro de l'Accueil (anneau de concentration, courbe horaire, applis/distractions), le catalogue de modules ("Tes modules"), la sidebar de navigation, le "Journal du jour" du Bilan et la barre de titre sont tous en QML (`shared/launcher/qml/`) — `shared/launcher/widgets.py` ne garde plus que les blocs d'habillage Qt Widgets encore utilisés (carte, interrupteur, corps de fenêtre sans bordure...)
- [x] Phase 1 (suite) — premier module Free fonctionnel : **Focus Guard**, de bout en bout sur Windows et Linux (macOS en no-op volontaire, voir ligne Support multi-plateforme ci-dessous) 
- [~] Phase 1 (suite) — **Writing Coach** (Windows) : soulignement, pastille, panneau, IA au clic avec accord, réglages et branchement dans l'app faits ; correction vérifiée dans Chrome, Edge, Brave, Firefox, Thunderbird, Word (rapport de plus de cent pages) et PowerPoint (`scripts/check_writing_coach`), reformulation dans Chrome, Edge et Firefox (réponses d'IA simulées), qualité des réponses vérifiée avec 12 vrais appels sur des textes inventés, fautes colorées selon leur gravité, correcteur embarqué dans l'installeur Windows, essayé par Gaston dans le vrai Outlook et le vrai Gmail
- [x] Phase 1 (suite) — **Planner** (plan Free) : page « À faire » (tâches, devoirs, examens, rappel sur l'Accueil) et page « Calendrier », avec import et export de fichiers .ics
- [~] Phase 1 (suite) — **Synchronisation avec Google Agenda et Outlook** : faite, dans les deux sens, et vérifiée contre de faux serveurs ; Google : Iris inscrite et connexion essayée avec un vrai compte (2026-12-25) ; Outlook : Iris inscrite chez Microsoft (2026-12-25), reste l'essai avec un vrai compte
- [~] Phase 2 — Plan Pro : **Aide à la lecture** (Windows) faite et branchée dans l'app (sélection, article web et PDF entier avec leurs schémas, image entourée à l'écran, questions, écoute, notes, réglages, accord) ; **Email Coach** (Windows : pièce jointe oubliée et ton selon le destinataire faits, vérifiés dans Chrome, Firefox et Thunderbird, essayés par Gaston) ; Portfolio ; Iris Memory long terme
- [~] Phase 2 — **Tutor** (Windows) : détection de l'envie de réviser, pastille commune avec l'Aide à la lecture, offre d'aide, indices, relecture des réponses, cours en PDF ou page web (schémas compris) ou en texte, plan de révision, carte mentale, guide d'étude, leçons, quiz, fiches, explications, questions, points faibles, réglages et branchement dans l'app faits ; parcours vérifié dans Chrome, Edge et Firefox, page web et PDF (réponses d'IA simulées) ; qualité des fiches, explications et corrections relue sur un vrai cours avec de vrais appels ; indices par exercice, relus sur de vraies feuilles (22 documents de cours et d'exercices, vrais appels) ; podcast à deux voix, essayé sur un vrai cours, en français et en anglais ; notes de cours (vidéo, enregistrement, photos, réunis avec un PDF) ; restent Word, PowerPoint et les lecteurs PDF comme Acrobat, l'oral blanc à voix haute
- [~] Phase 2 — **Portfolio** : tâche de nuit faite (cours d'Euronext, comptes français ; comptes annuels et trimestriels, cours et annonces de résultats américains), vérifiée en entier sur de vraies données ; moteur d'analyse des comptes fait (65 indicateurs, comparaisons, fiche exportée), validé sur 17 rapports annuels imprimés ; page « Idées » faite et branchée dans l'app (tri, fiche, garde-fous, suivi), remplie chaque nuit depuis le 26 décembre 2026 ; tri aux États-Unis et dans le reste du monde, en euros ou en dollars ; recherche d'une action ou d'un ETF par son nom ou son code ISIN faite ; onglet « Tendances » fait (prix, liens mesurés, frais) ; onglet « Actualité » fait (presse, événements, effets mesurés) ; onglet « Économie » fait (sept sources officielles) ; onglet « Jeunes sociétés » fait (arrivées en bourse, levées de fonds, aides européennes) ; onglet « Ton portefeuille » fait (valeur, risque, diversification, relevés de n'importe quel courtier, huit devises) ; fiche d'une société faite, à l'écran et en PDF ; **avis de l'AMF ou d'un juriste à obtenir avant de l'ouvrir à beaucoup de monde** ; restent les fiches hors de France et des États-Unis, les autres bourses et les plug-ins
- [ ] Phase 3 — Plan Premium : Autonomous Actions, Finance Tracker, backend entitlements
- [ ] Phase 4 — **Publier Iris en téléchargement libre** (l'installeur actuel, avec le code du relais partagé, est réservé à des proches) :
  - [ ] Un compte par personne : le relais compte les demandes de chacun et peut couper un compte ; plus de code commun dans l'installeur. Même système que les entitlements Pro/Premium
  - [ ] Une IA qui suit : offre payante de Groq avec un plafond de dépense, ou le serveur de Gaston avec ses modèles. Seul le relais change, pas l'application
  - [ ] Installeur Windows signé (certificat payant), pour éviter l'avertissement de Windows
  - [ ] Page de téléchargement et politique de confidentialité (RGPD) : quelles données partent à l'IA
  - [ ] Validation de Google pour lire les agendas de plus de 100 personnes : un site avec la page de confidentialité, une vidéo de démonstration et un dossier ; gratuit, plusieurs jours d'attente
  - [ ] Vérification d'éditeur de Microsoft, pour que les comptes d'école et d'entreprise soient moins souvent bloqués
  - [ ] Mises à jour automatiques
- [~] Packaging — **Linux (AppImage + .deb) et Windows (NSIS, correcteur compris) faits et vérifiés pour de vrai** ; voix ajoutée au paquet Windows, installation à revérifier avec elle (voir section Packaging ci-dessus) ; relais qui garde la clé Groq hors de l'application en ligne (à terme le serveur de Gaston, avec ses propres modèles) ; reste, avant une vraie diffusion, la signature de l'installeur Windows ; macOS reste à faire
- [~] Support multi-plateforme (Windows/macOS/Linux) — démarré le 2026-12-15 (demande de Gaston) : CI GitHub Actions sur les 3 OS (`.github/workflows/ci.yml`) en place, vraiment verte sur les 3 ; `shared/app_autostart.py`, `modules/focus_guard/window_watcher.py`/`window_actions.py` et `modules/focus_guard/adapters/*_notifications_gateway.py` abstraits en Strategy (`Protocol` + implémentation réelle Windows/Linux — X11/EWMH pour la détection/action sur les fenêtres via `python-xlib`, `gsettings`/GNOME pour couper les notifications — macOS en no-op volontaire tant qu'aucun Mac n'est disponible pour le tester) : **Focus Guard est désormais fonctionnel de bout en bout sur Linux** (détection, actions, notifications, popups d'alerte — rendu visuel vérifié par capture d'écran réelle sous X11/Xvfb, pas seulement en mode offscreen), mots-clés de catégorisation niveau 1 complétés côté Linux (Steam, Zoom, terminaux, gestionnaires de fichiers) ; reste à faire : implémentation macOS réelle (dès qu'un Mac est disponible pour tester) — détail dans `.claude/projet.md`
- [x] Agent IA de revue de PR en CI — démarré le 2026-12-16 (demande de Gaston, gratuit) : **revue + orchestrateur faits** (`.github/workflows/pr-review.yml`, voir section CI ci-dessus) ; **les deux routes dry-run réelles pour de vrai** sur des PR jetables. Route Gemini : a révélé un bug réel (le marqueur `ISSUES:` n'était pas toujours émis par le modèle, corrigé en le répétant juste après le diff dans le prompt), re-vérifié après correction : routage et auto-fix corrects, correctif poussé par `iris-agent-pr-bot` après passage du vrai lint `ruff`. Route Claude : a d'abord révélé qu'`anthropics/claude-code-action@v1` a besoin, en plus de `CLAUDE_CODE_OAUTH_TOKEN`, que la GitHub App "Claude Code" soit installée sur le dépôt (`https://github.com/apps/claude`) pour l'échange de jeton côté GitHub — une fois l'app installée par Gaston, correctif complet poussé par `claude[bot]` (logger, type hints, docstring), relu et conforme — détail dans `.claude/registry.md`
