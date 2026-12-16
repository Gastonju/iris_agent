"""Poste une revue de PR générée par Gemini (étape 1 : un seul modèle, commentaire seul).

Lancé par `.github/workflows/pr-review.yml`. Lit le diff de la PR, l'envoie à
l'API Gemini avec les règles condensées de `.github/pr-review-rules.md`
(`.claude/CLAUDE.md` est gitignored, invisible en CI — voir ce fichier), et
poste la réponse en commentaire sur la PR via l'API GitHub.

Best-effort et fail-open (voir `security.md`) : un échec de l'appel Gemini
(réseau, quota, timeout) ne doit jamais faire échouer ce job — juste sauter
la revue pour ce passage. Une mauvaise configuration (secret manquant)
échoue bien fort, elle, pour que Gaston la remarque tout de suite.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_TIMEOUT_S = 60
GITHUB_TIMEOUT_S = 30
MAX_DIFF_CHARS = 60_000
RULES_PATH = Path(__file__).resolve().parent.parent / "pr-review-rules.md"


def _event_payload() -> dict[str, Any]:
    """Charge l'événement GitHub Actions (numéro de PR, SHAs de base/tête)."""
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


def _build_prompt(diff: str) -> str:
    """Assemble les règles condensées du projet et le diff en un seul prompt."""
    rules = RULES_PATH.read_text(encoding="utf-8")
    return f"{rules}\n\n## Diff de la pull request à relire\n\n```diff\n{diff}\n```\n"


def _call_gemini(prompt: str, api_key: str) -> str | None:
    """Appelle l'API Gemini, retourne le texte généré ou `None` en cas d'échec.

    Args:
        prompt: Règles du projet + diff, déjà assemblés.
        api_key: Clé `GEMINI_API_KEY` (jamais loggée).

    Returns:
        Le texte de la revue, ou `None` si l'appel échoue (réseau, quota,
        réponse inattendue) — jamais d'exception qui ferait échouer le job.
    """
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            # Sans ça, une partie du budget de tokens part dans le
            # "thinking" interne du modèle (jamais visible dans la réponse)
            # avant même de générer le texte — constaté en dry-run (2026-
            # 12-16) : réponse coupée net après "**Fichier :" alors que le
            # modèle avait clairement encore des choses à écrire.
            # `thinkingBudget: 0` désactive ce raisonnement caché pour un
            # modèle "lite" qui n'en a pas besoin ; `maxOutputTokens` généreux
            # en filet de sécurité pour un gros diff.
            "generationConfig": {
                "maxOutputTokens": 4096,
                "thinkingConfig": {"thinkingBudget": 0},
            },
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=GEMINI_TIMEOUT_S) as response:  # noqa: S310
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Lu à part (avant le cas générique ci-dessous, `HTTPError` hérite
        # de `URLError`) : le corps de l'erreur Gemini (ex. requête
        # malformée) est la seule façon de savoir CE QUI cloche, pas
        # seulement QUE ça cloche.
        error_body = exc.read().decode("utf-8", errors="replace")
        logger.warning("Appel Gemini en échec (HTTP %s) — revue sautée. %s", exc.code, error_body)
        return None
    except (urllib.error.URLError, TimeoutError):
        logger.warning(
            "Appel Gemini en échec (réseau/timeout/quota) — revue sautée.", exc_info=True
        )
        return None

    try:
        candidate = payload["candidates"][0]
        text = str(candidate["content"]["parts"][0]["text"])
    except (KeyError, IndexError, TypeError):
        logger.warning("Réponse Gemini de forme inattendue — revue sautée. %s", payload)
        return None

    finish_reason = candidate.get("finish_reason") or candidate.get("finishReason")
    usage = payload.get("usageMetadata", {})
    logger.info("Gemini finish_reason=%s usage=%s", finish_reason, usage)
    if finish_reason == "MAX_TOKENS":
        logger.warning(
            "Réponse Gemini tronquée (MAX_TOKENS) — revue sautée plutôt que postée coupée."
        )
        return None
    return text


def _post_comment(repo: str, pr_number: int, body: str, github_token: str) -> None:
    """Poste `body` en commentaire sur la PR via l'API GitHub.

    Args:
        repo: Dépôt `owner/name` (`GITHUB_REPOSITORY`).
        pr_number: Numéro de la PR.
        body: Corps du commentaire.
        github_token: Jeton `GITHUB_TOKEN` fourni par Actions (jamais loggé).
    """
    url = f"https://api.github.com/repos/{repo}/issues/{pr_number}/comments"
    data = json.dumps({"body": body}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {github_token}",
            "Accept": "application/vnd.github+json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=GITHUB_TIMEOUT_S) as response:  # noqa: S310
        response.read()


def main() -> None:
    """Point d'entrée : lit la PR, appelle Gemini, poste la revue."""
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

    diff = _pr_diff(base_sha, head_sha)
    if not diff.strip():
        logger.info("Diff vide — rien à relire.")
        return

    review = _call_gemini(_build_prompt(diff), api_key)
    if review is None:
        return

    body = f"**Revue automatique (Gemini {GEMINI_MODEL})**\n\n{review}"
    _post_comment(repo, pr_number, body, github_token)
    logger.info("Revue postée sur la PR #%d.", pr_number)


if __name__ == "__main__":
    main()
