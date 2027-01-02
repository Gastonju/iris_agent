"""Revue de PR par Gemini, avec orchestrateur petites/grosses modifications.

Lancé par `.github/workflows/pr-review.yml`. Lit le diff de la PR, l'envoie à
l'API Gemini avec les règles condensées de `.github/pr-review-rules.md`
(`.claude/CLAUDE.md` est gitignored, invisible en CI — voir ce fichier), et
poste la revue : un commentaire s'il n'y a rien à faire, sinon une remarque à
résoudre, qui bloque la fusion (`.github/master-ruleset.json`).

Orchestrateur (retour de Gaston, 2026-12-16) : si la revue signale un vrai
problème (marqueur `ISSUES: OUI`, voir `_parse_issue_marker`), une décision
déterministe (`_route`, PAS laissée au jugement du modèle) choisit qui
corrige :
- diff court et aucun chemin sensible touché → Gemini corrige et pousse
  lui-même (cascade de modèles gratuits, le plus capable d'abord — voir
  `FIX_MODEL_CASCADE`), mais seulement si le correctif repasse `ruff` en
  local ; sinon rien n'est poussé.
- diff large ou chemin sensible (voir `SENSITIVE_PATH_PREFIXES`) → la
  décision `route=claude` est écrite dans `GITHUB_OUTPUT`, et une étape
  séparée du workflow déclenche Claude Code (abonnement Pro de Gaston) pour
  corriger.

Best-effort et fail-open partout sauf la configuration (voir `security.md`) :
un échec Gemini (réseau, quota, timeout, réponse inexploitable) ne doit
jamais faire échouer ce job, juste sauter l'étape concernée. Un secret
manquant échoue fort, lui, pour que Gaston le remarque tout de suite.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

REVIEW_MODEL = "gemini-3.5-flash-lite"
# Cascade pour générer un correctif (pas pour la revue, laissée sur le
# modèle lite, moins coûteux et déjà vérifié) : le plus capable d'abord,
# repli sur le suivant si indisponible/quota épuisé (retour de Gaston,
# 2026-12-16 : "pour la correction avec gemini utiliser les gros model
# gratuit d'abord").
FIX_MODEL_CASCADE = ("gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite")

GEMINI_TIMEOUT_S = 60
GITHUB_TIMEOUT_S = 30
MAX_DIFF_CHARS = 60_000
RULES_PATH = Path(__file__).resolve().parent.parent / "pr-review-rules.md"

# Un correctif automatique ne part chez Gemini que si le diff est court ET
# qu'aucun chemin ci-dessous n'est touché — sinon c'est Claude (voir
# `_route`). Modules qui touchent à l'argent/une API volatile/la sécurité
# (mêmes raisons que le découpage entities/use_cases/adapters, voir
# CLAUDE.md), jamais corrigés tout seuls par un modèle gratuit. Un chemin
# cité qui n'existe plus fait échouer `tests/test_pr_review_script.py`.
SENSITIVE_PATH_PREFIXES = (
    "modules/portfolio/",
    "modules/finance_tracker/",
    "modules/autonomous_actions/",
    "shared/billing/",
    "shared/security/",
    "shared/iris_memory/",  # les accords de l'utilisateur
    "shared/ai_client.py",  # ce qui part vers l'IA, et la clé
    # Ce qui demande l'accord de la personne, ou le vérifie avant d'envoyer.
    "shared/ask_ai.py",
    "shared/figure_explainer.py",
    "shared/web_figures.py",
    "shared/launcher/onboarding_wizard.py",
    "shared/launcher/ai_uses.py",
    "modules/article_reader/article_reader.py",
    "modules/focus_guard/adapters/groq_activity_classifier.py",
    "modules/focus_guard/use_cases/classify_activity.py",
    "modules/tutor/ai_desk.py",
    "modules/writing_coach/writing_coach.py",
    "modules/planner/agenda_sync.py",
    # À qui part un message, ce que l'IA n'en voit pas, et le micro.
    "shared/actions.py",
    "shared/phone_number.py",
    "shared/email_address.py",
    "shared/voice/microphone.py",
    "iris_mcp.py",  # ce que Claude peut lire dans Iris
    # Le programme à part où s'ouvrent les relevés et les cours en PDF, et ce qui l'arrête.
    "iris_pdf.py",
    "shared/pdf_program.py",
    "shared/pdf_answers.py",
    "shared/process_limits.py",
    "modules/planner/adapters/",  # les agendas Google et Outlook
    "shared/accounts/",  # l'accès aux comptes en ligne
    # L'argent de la personne : ce qu'Iris lit dans ses relevés, la forme
    # gardée sur le PC, et l'accord donné pour lire sa banque.
    "shared/bookkeeping.py",
    "shared/clean_text.py",
    "shared/pdf_text/pdf_rows.py",
    "shared/pdf_text/pdf_table.py",
    "shared/pdf_text/pdf_words.py",
    "shared/pdf_text/short_days.py",
    "shared/table_cells.py",
    "shared/table_file.py",
    "shared/typed_json.py",
    "shared/workbook.py",
    "shared/launcher/finance_connection.py",
    "shared/launcher/finance_draft.py",
    "shared/launcher/finance_words.py",
    "scripts/import_bank_key.py",
    "scripts/export_shared_key.py",
    "scripts/import_api_key_from_env.py",
    "scripts/grant_consent.py",
    "relay/",  # le serveur qui détient la clé de l'IA
    "scripts/market_data/",  # publie chaque nuit, avec les clés du dépôt
    "packaging/",  # ce qui entre dans l'installeur, dont la clé partagée
    ".github/",  # les contrôles eux-mêmes, dont cette liste
    ".gitignore",  # ce qui n'est jamais envoyé
    ".pre-commit-config.yaml",
    ".secrets.baseline",
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "tests/__init__.py",
    "tests/conftest.py",
    "tests/test_pr_review_script.py",
    "tests/test_real_data_is_safe.py",
)
SMALL_FIX_MAX_CHANGED_LINES = 40
# `git diff --numstat` rapporte "-\t-\tchemin" pour un fichier binaire (pas
# de compte de lignes) — compté comme largement "gros" pour forcer la route
# Claude : un modèle texte ne peut de toute façon pas corriger un binaire.
BINARY_FILE_LINE_WEIGHT = 1_000

# La revue se termine par cette ligne (voir `pr-review-rules.md`), jamais
# montrée à Gaston (retirée avant de poster, voir `_parse_issue_marker`) —
# sert uniquement à l'orchestrateur à décider s'il y a quelque chose à
# corriger du tout.
_ISSUE_MARKER_PATTERN = re.compile(
    r"^[ \t]*ISSUES:[ \t]*(OUI|NON)[ \t]*$", re.IGNORECASE | re.MULTILINE
)


def _event_payload() -> dict[str, Any]:
    """Charge l'événement GitHub Actions (numéro de PR, SHAs/branche de base/tête)."""
    event_path = os.environ["GITHUB_EVENT_PATH"]
    with open(event_path, encoding="utf-8") as f:
        payload: dict[str, Any] = json.load(f)
        return payload


def _pr_diff(base_sha: str, head_sha: str) -> str:
    """Diff de la PR entre les deux commits, tronqué si trop volumineux.

    Args:
        base_sha: SHA de la branche cible avant la PR.
        head_sha: SHA de la tête de la PR.

    Returns:
        Le diff texte, tronqué à `MAX_DIFF_CHARS` avec une mention si coupé.
    """
    result = subprocess.run(
        ["git", "diff", f"{base_sha}...{head_sha}"],
        capture_output=True,
        text=True,
        check=True,
    )
    diff = result.stdout
    if len(diff) > MAX_DIFF_CHARS:
        diff = diff[:MAX_DIFF_CHARS] + "\n\n[... diff tronqué, trop volumineux ...]"
    return diff


def _diff_stats(base_sha: str, head_sha: str) -> tuple[list[str], int]:
    """Fichiers touchés et nombre total de lignes changées (`git diff --numstat`).

    Args:
        base_sha: SHA de la branche cible avant la PR.
        head_sha: SHA de la tête de la PR.

    Returns:
        `(chemins touchés, lignes ajoutées + supprimées)` — un fichier
        binaire compte pour `BINARY_FILE_LINE_WEIGHT` lignes (pas de vrai
        compte possible, voir la constante).
    """
    result = subprocess.run(
        # Sans `--no-renames`, un fichier déplacé s'écrit `{ancien => nouveau}/x` : ni son
        # ancien chemin ni le nouveau ne seraient reconnus comme sensibles.
        # Sans `-z`, un nom accentué arrive entre guillemets et codé : même problème.
        ["git", "diff", "--numstat", "-z", "--no-renames", f"{base_sha}...{head_sha}"],
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    files: list[str] = []
    total_lines = 0
    for line in filter(None, result.stdout.split("\0")):
        added, deleted, path = line.split("\t", 2)
        files.append(path)
        if added == "-" or deleted == "-":
            total_lines += BINARY_FILE_LINE_WEIGHT
        else:
            total_lines += int(added) + int(deleted)
    return files, total_lines


def _route(changed_files: list[str], changed_lines: int, has_issues: bool) -> str:
    """Décide qui corrige, de façon déterministe (jamais laissé au jugement du modèle).

    Args:
        changed_files: Chemins touchés par la PR.
        changed_lines: Lignes ajoutées + supprimées au total.
        has_issues: La revue a-t-elle signalé un vrai problème.

    Returns:
        `"none"` (rien à corriger), `"gemini"` (petit, pas de chemin
        sensible) ou `"claude"` (gros diff ou chemin sensible).
    """
    if not has_issues:
        return "none"
    if changed_lines > SMALL_FIX_MAX_CHANGED_LINES:
        return "claude"
    # Sous Windows et macOS, `Shared/Security/` est le même dossier que `shared/security/`.
    if any(f.casefold().startswith(SENSITIVE_PATH_PREFIXES) for f in changed_files):
        return "claude"
    return "gemini"


def _parse_issue_marker(review_text: str) -> tuple[bool, str]:
    """Extrait le marqueur `ISSUES: OUI|NON` et le retire du texte affiché.

    Args:
        review_text: Réponse brute de Gemini.

    Returns:
        `(y a-t-il un vrai problème, texte de revue sans le marqueur)`. Si
        le marqueur est absent (modèle qui n'a pas suivi le format), `False`
        par défaut — mieux vaut ne rien corriger tout seul qu'agir à tort.
    """
    match = _ISSUE_MARKER_PATTERN.search(review_text)
    cleaned = _ISSUE_MARKER_PATTERN.sub("", review_text).rstrip()
    if match is None:
        return False, cleaned
    return match.group(1).upper() == "OUI", cleaned


def _build_prompt(diff: str) -> str:
    """Assemble les règles condensées du projet et le diff en un seul prompt.

    Le rappel du marqueur `ISSUES:` est répété ici, APRÈS le diff (déjà
    demandé dans `pr-review-rules.md`, mais noyé avant le diff) : constaté en
    dry-run (2026-12-16) que `gemini-3.5-flash-lite` peut sinon l'omettre —
    la dernière instruction lue avant de répondre compte plus que celle
    enterrée au milieu du prompt.
    """
    rules = RULES_PATH.read_text(encoding="utf-8")
    return (
        f"{rules}\n\n## Diff de la pull request à relire\n\n```diff\n{diff}\n```\n\n"
        "Rappel impératif : la toute dernière ligne de ta réponse doit être "
        "exactement `ISSUES: OUI` ou `ISSUES: NON`, rien d'autre après."
    )


def _build_fix_prompt(rules: str, diff: str, review_text: str, changed_files: list[str]) -> str:
    """Prompt dédié à la génération d'un correctif (appel séparé de la revue).

    Args:
        rules: Contenu de `pr-review-rules.md`.
        diff: Diff original de la PR.
        review_text: Revue déjà postée (les problèmes à corriger).
        changed_files: Seuls chemins que le correctif a le droit de toucher.
    """
    files_list = "\n".join(f"- {f}" for f in changed_files)
    return (
        f"{rules}\n\n"
        "## Revue déjà faite de cette pull request\n\n"
        f"{review_text}\n\n"
        "## Diff original\n\n"
        f"```diff\n{diff}\n```\n\n"
        "## Tâche\n\n"
        "Corrige les problèmes réels listés dans la revue ci-dessus. Réponds "
        'UNIQUEMENT avec un objet JSON de la forme {"files": {"chemin/fichier.py": '
        '"contenu complet et corrigé du fichier"}}. N\'inclus que des fichiers '
        f"parmi ceux-ci, jamais un autre chemin :\n{files_list}\n"
        "Pas de texte avant ou après le JSON, pas de balises ```."
    )


def _strip_code_fence(text: str) -> str:
    """Retire un éventuel bloc ```...``` autour du JSON (habitude fréquente des LLM)."""
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines)


def _parse_fix_response(text: str, changed_files: list[str]) -> dict[str, str] | None:
    """Valide et extrait `{chemin: contenu}` de la réponse de correctif.

    Args:
        text: Réponse brute du modèle.
        changed_files: Chemins autorisés — un seul chemin hors de cette
            liste rejette TOUT le correctif (jamais une application
            partielle d'une réponse partiellement invalide).

    Returns:
        Le dict fichier → contenu, ou `None` si la réponse est inexploitable
        ou touche un chemin non autorisé.
    """
    try:
        payload = json.loads(_strip_code_fence(text))
        files = payload["files"]
    except (json.JSONDecodeError, KeyError, TypeError):
        logger.warning("Réponse de correctif Gemini mal formée — correctif sauté.")
        return None
    if not isinstance(files, dict) or not files:
        logger.warning("Réponse de correctif Gemini sans fichier exploitable — correctif sauté.")
        return None
    changed_set = set(changed_files)
    for path in files:
        if path not in changed_set:
            logger.warning(
                "Correctif Gemini a proposé un chemin hors diff (%s) — tout sauté.", path
            )
            return None
    return {str(path): str(content) for path, content in files.items()}


def _call_gemini(prompt: str, api_key: str, model: str) -> str | None:
    """Appelle l'API Gemini pour `model`, retourne le texte généré ou `None` en cas d'échec.

    Args:
        prompt: Prompt déjà assemblé.
        api_key: Clé `GEMINI_API_KEY` (jamais loggée).
        model: Identifiant du modèle Gemini à appeler.

    Returns:
        Le texte généré, ou `None` si l'appel échoue (réseau, quota,
        réponse tronquée ou inattendue) — jamais d'exception qui ferait
        échouer le job.
    """
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            # Réponse coupée net après "**Fichier :" en dry-run (2026-12-16)
            # avec le défaut (pas de `maxOutputTokens` du tout) — juste une
            # limite généreuse en filet de sécurité. `thinkingConfig.
            # thinkingBudget: 0` essayé en premier, rejeté en HTTP 400
            # "invalid argument" par ce modèle — retiré.
            "generationConfig": {"maxOutputTokens": 8192},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        # Adresse toujours en https vers un serveur fixe, jamais lue dans la PR.
        # nosemgrep: dynamic-urllib-use-detected
        with urllib.request.urlopen(request, timeout=GEMINI_TIMEOUT_S) as response:  # noqa: S310
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Lu à part (avant le cas générique ci-dessous, `HTTPError` hérite
        # de `URLError`) : le corps de l'erreur Gemini (ex. requête
        # malformée) est la seule façon de savoir CE QUI cloche, pas
        # seulement QUE ça cloche.
        error_body = exc.read().decode("utf-8", errors="replace")
        logger.warning(
            "Appel Gemini (%s) en échec (HTTP %s) — revue sautée. %s", model, exc.code, error_body
        )
        return None
    except (urllib.error.URLError, TimeoutError):
        logger.warning(
            "Appel Gemini (%s) en échec (réseau/timeout/quota) — revue sautée.",
            model,
            exc_info=True,
        )
        return None

    try:
        candidate = payload["candidates"][0]
        text = str(candidate["content"]["parts"][0]["text"])
    except (KeyError, IndexError, TypeError):
        logger.warning("Réponse Gemini (%s) de forme inattendue — revue sautée. %s", model, payload)
        return None

    finish_reason = candidate.get("finish_reason") or candidate.get("finishReason")
    usage = payload.get("usageMetadata", {})
    logger.info("Gemini (%s) finish_reason=%s usage=%s", model, finish_reason, usage)
    if finish_reason == "MAX_TOKENS":
        logger.warning(
            "Réponse Gemini (%s) tronquée (MAX_TOKENS) — sautée plutôt que postée coupée.", model
        )
        return None
    return text


def _call_gemini_cascade(
    prompt: str, api_key: str, models: tuple[str, ...]
) -> tuple[str, str] | None:
    """Essaie chaque modèle de `models` dans l'ordre, retourne le premier succès.

    Args:
        prompt: Prompt à envoyer, identique pour chaque tentative.
        api_key: Clé `GEMINI_API_KEY`.
        models: Modèles à essayer dans l'ordre (le plus capable d'abord) —
            un échec (quota, erreur, réponse inexploitable) passe au suivant.

    Returns:
        `(texte, modèle qui a répondu)`, ou `None` si aucun modèle de la
        cascade n'a fonctionné.
    """
    for model in models:
        text = _call_gemini(prompt, api_key, model)
        if text is not None:
            return text, model
        logger.info("Modèle %s indisponible/échec — passage au suivant de la cascade.", model)
    return None


def _post_comment(repo: str, pr_number: int, body: str, github_token: str) -> None:
    """Poste `body` en commentaire sur la PR via l'API GitHub.

    Args:
        repo: Dépôt `owner/name` (`GITHUB_REPOSITORY`).
        pr_number: Numéro de la PR.
        body: Corps du commentaire.
        github_token: Jeton `GITHUB_TOKEN` fourni par Actions (jamais loggé).
    """
    _post(f"repos/{repo}/issues/{pr_number}/comments", {"body": body}, github_token)


def _open_remark(
    repo: str, pr_number: int, body: str, *, path: str, head_sha: str, github_token: str
) -> None:
    """Pose `body` en remarque à résoudre : la fusion attend le clic « Resolve conversation ».

    Args:
        repo: Dépôt `owner/name` (`GITHUB_REPOSITORY`).
        pr_number: Numéro de la PR.
        body: Corps de la remarque.
        path: Fichier de la PR où l'accrocher (GitHub en exige un).
        head_sha: SHA de la tête de la PR.
        github_token: Jeton `GITHUB_TOKEN` fourni par Actions (jamais loggé).
    """
    remark = {"body": body, "commit_id": head_sha, "path": path, "subject_type": "file"}
    _post(f"repos/{repo}/pulls/{pr_number}/comments", remark, github_token)


def _post(path: str, content: dict[str, str], github_token: str) -> None:
    request = urllib.request.Request(
        f"https://api.github.com/{path}",
        data=json.dumps(content).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {github_token}",
            "Accept": "application/vnd.github+json",
        },
        method="POST",
    )
    # Adresse toujours en https vers un serveur fixe, jamais lue dans la PR.
    # nosemgrep: dynamic-urllib-use-detected
    with urllib.request.urlopen(request, timeout=GITHUB_TIMEOUT_S) as response:  # noqa: S310
        response.read()


def _write_github_output(name: str, value: str) -> None:
    """Expose `name=value` aux étapes suivantes du workflow (ex. déclencher Claude).

    Sans effet si `GITHUB_OUTPUT` n'est pas défini (exécution locale/tests).
    """
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(f"{name}={value}\n")


def _checkout_pr_head_branch(head_ref: str, head_sha: str) -> None:
    """Bascule sur un vrai nom de branche à `head_sha`.

    `actions/checkout` sur un événement `pull_request` récupère le commit de
    fusion en HEAD détachée, pas la branche de la PR — nécessaire avant de
    committer, sinon le correctif partirait sur ce commit de fusion au lieu
    de la vraie tête de la PR.
    """
    subprocess.run(["git", "checkout", "-B", head_ref, head_sha], check=True)


def _run_lint_gate(paths: list[str]) -> bool:
    """Reformate et relit les fichiers corrigés avant de les pousser.

    Returns:
        `True` si `ruff format` + `ruff check` passent sur ces fichiers —
        un correctif qui ne passe pas ce filtre n'est jamais poussé.
    """
    try:
        subprocess.run(
            [sys.executable, "-m", "ruff", "format", *paths],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [sys.executable, "-m", "ruff", "check", *paths],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        logger.warning(
            "Correctif rejeté : ruff en échec sur %s.\n%s", paths, exc.stdout + exc.stderr
        )
        return False
    return True


def _commit_and_push_fix(paths: list[str], model: str, head_ref: str) -> str | None:
    """Committe et pousse le correctif sur la branche de la PR.

    Returns:
        Le SHA du nouveau commit, ou `None` si le commit/push échoue (jamais
        d'exception propagée — best-effort, voir le docstring du module).
    """
    try:
        subprocess.run(["git", "add", *paths], check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=iris-agent-pr-bot",
                "-c",
                "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                "commit",
                "-m",
                f"fix(auto): apply {model}'s suggested fix\n\n"
                "Voir le commentaire de revue sur cette PR pour le détail "
                "des problèmes corrigés.",
            ],
            check=True,
        )
        subprocess.run(["git", "push", "origin", f"HEAD:{head_ref}"], check=True)
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        )
    except subprocess.CalledProcessError:
        logger.warning("Échec du commit/push du correctif automatique — ignoré.", exc_info=True)
        return None
    return result.stdout.strip()


def _attempt_gemini_autofix(
    *,
    api_key: str,
    rules: str,
    diff: str,
    review_text: str,
    changed_files: list[str],
    head_ref: str,
    head_sha: str,
    repo: str,
    pr_number: int,
    github_token: str,
) -> None:
    """Tente de générer et pousser un correctif pour un problème "petit" (best-effort).

    N'importe quel échec (aucun modèle de la cascade ne répond, réponse
    invalide, fichier hors diff, `ruff` en échec, push en échec) laisse
    juste la revue déjà postée telle quelle — jamais de correctif appliqué
    à moitié, jamais d'échec de job à cause de ça.
    """
    fix_prompt = _build_fix_prompt(rules, diff, review_text, changed_files)
    result = _call_gemini_cascade(fix_prompt, api_key, FIX_MODEL_CASCADE)
    if result is None:
        logger.info("Aucun modèle de la cascade n'a produit de correctif exploitable.")
        return
    fix_text, model = result

    files = _parse_fix_response(fix_text, changed_files)
    if files is None:
        return

    _checkout_pr_head_branch(head_ref, head_sha)
    for path, content in files.items():
        Path(path).write_text(content, encoding="utf-8")

    if not _run_lint_gate(list(files)):
        return

    commit_sha = _commit_and_push_fix(list(files), model, head_ref)
    if commit_sha is None:
        return

    note = (
        f"**Correction automatique appliquée par {model}**\n\n"
        f"Fichier(s) corrigé(s) : {', '.join(files)}  \n"
        f"Commit : `{commit_sha[:12]}`"
    )
    _post_comment(repo, pr_number, note, github_token)
    logger.info("Correctif de %s poussé sur %s (%s).", model, head_ref, commit_sha[:12])


def main() -> None:
    """Point d'entrée : lit la PR, poste la revue, et route la correction si besoin."""
    api_key = os.environ.get("GEMINI_API_KEY")
    github_token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not api_key:
        logger.error("GEMINI_API_KEY absent — ajoute-le dans Settings > Secrets > Actions.")
        sys.exit(1)
    if not github_token or not repo:
        logger.error("GITHUB_TOKEN ou GITHUB_REPOSITORY absent — contexte Actions incomplet.")
        sys.exit(1)

    event = _event_payload()
    pull_request = event["pull_request"]
    pr_number = int(pull_request["number"])
    base_sha = str(pull_request["base"]["sha"])
    head_sha = str(pull_request["head"]["sha"])
    head_ref = str(pull_request["head"]["ref"])

    diff = _pr_diff(base_sha, head_sha)
    if not diff.strip():
        logger.info("Diff vide — rien à relire.")
        _write_github_output("route", "none")
        return

    raw_review = _call_gemini(_build_prompt(diff), api_key, REVIEW_MODEL)
    if raw_review is None:
        _write_github_output("route", "none")
        return

    has_issues, review_text = _parse_issue_marker(raw_review)
    body = f"**Revue automatique (Gemini {REVIEW_MODEL})**\n\n{review_text}"
    changed_files, changed_lines = _diff_stats(base_sha, head_sha)
    if has_issues:
        _open_remark(
            repo,
            pr_number,
            body,
            # GitHub ne connaît plus l'ancien chemin d'un fichier déplacé.
            path=next((file for file in changed_files if Path(file).exists()), changed_files[0]),
            head_sha=head_sha,
            github_token=github_token,
        )
    else:
        _post_comment(repo, pr_number, body, github_token)
    logger.info("Revue postée sur la PR #%d.", pr_number)

    route = _route(changed_files, changed_lines, has_issues)
    logger.info(
        "Décision d'orchestrateur : route=%s (fichiers=%d, lignes=%d, issues=%s)",
        route,
        len(changed_files),
        changed_lines,
        has_issues,
    )
    _write_github_output("route", route)

    if route == "gemini":
        _attempt_gemini_autofix(
            api_key=api_key,
            rules=RULES_PATH.read_text(encoding="utf-8"),
            diff=diff,
            review_text=review_text,
            changed_files=changed_files,
            head_ref=head_ref,
            head_sha=head_sha,
            repo=repo,
            pr_number=pr_number,
            github_token=github_token,
        )


if __name__ == "__main__":
    main()
