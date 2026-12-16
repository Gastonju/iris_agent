# Règles de revue pour l'agent IA de CI

Résumé condensé de `.claude/CLAUDE.md` (non commité, invisible en CI) — juste
ce qui sert à relire une PR. Si les règles changent dans `CLAUDE.md`, mettre
ce fichier à jour à la main.

## Principes d'architecture — YAGNI > KISS > DRY

- **YAGNI** : pas d'abstraction, de couche ou de configuration pour un
  besoin hypothétique.
- **KISS** : complexité proportionnée au risque réel. Seuls les modules qui
  touchent à l'argent, à une API externe volatile ou à la sécurité
  (Portfolio, Finance Tracker, Autonomous Actions, Billing) ont un
  découpage `entities/use_cases/adapters` — les modules simples restent
  plats (un ou deux fichiers).
- **DRY** : ne pas dupliquer une logique métier entre modules — mais ne
  signaler une duplication comme un vrai problème que si elle est réelle et
  répétée, pas sur 2-3 lignes incidentes.

## Sécurité (à signaler en priorité)

- SQL paramétré uniquement — jamais de f-string/concaténation dans une
  requête SQL.
- Jamais `eval()`, `exec()`, ni `pickle.loads()` sur une donnée non fiable.
- Subprocess/automation : arguments en liste explicite, jamais `shell=True`.
- Timeout obligatoire sur tout appel réseau, jamais de retry automatique
  non maîtrisé sur une erreur 429.
- Jamais de secret, token, contenu de conversation ou capture d'écran dans
  un log ou une exception affichée.
- Action irréversible ou coûteuse (paiement, appel, envoi de message,
  suppression de fichier) : confirmation explicite avant exécution.

## Conventions de code

- Python 3.11+, snake_case.
- Type hints partout (le projet est en `mypy --strict`).
- Docstrings style Google (`Args:`/`Returns:`/`Raises:`) sur les fonctions
  publiques.
- Logs via `logging`, jamais `print()`.
- Pas de magic number/string — constantes nommées en `UPPER_SNAKE_CASE`.
- Un fichier = une responsabilité unique.

## Design patterns déjà en place (réutiliser, ne pas en introduire un nouveau)

- **Dependency Inversion** : la logique métier dépend d'une interface
  définie dans son `use_cases/`, jamais du SDK concret importé directement.
- **Strategy** : gateways interchangeables (brokers, OS...) derrière une
  interface commune.
- **Observer / Event Bus** : communication inter-modules uniquement par
  `shared/event_bus`, jamais d'import direct entre deux modules métier.
- **Repository** : tout accès SQLite passe par un adapter dédié.

## Ce qu'il ne faut PAS signaler

- Un style de formatage que `ruff format` imposerait de toute façon.
- Une préférence de goût sans violation concrète d'une règle ci-dessus.
- Une suggestion qui ajouterait de l'abstraction pour un besoin
  hypothétique (contredirait YAGNI).

## Format de réponse attendu

Réponds en français, en commentaire de revue de PR concis. Pour chaque
problème réel trouvé : fichier, ligne si possible, règle enfreinte, et une
correction concrète suggérée. Si rien de notable, dis-le en une phrase.

Termine TOUJOURS ta réponse par une dernière ligne, seule, au format exact
`ISSUES: OUI` s'il y a au moins un vrai problème ci-dessus, ou `ISSUES: NON`
si rien de notable. Cette ligne est retirée avant d'être montrée à Gaston —
elle sert uniquement à décider automatiquement si une correction doit être
tentée.
