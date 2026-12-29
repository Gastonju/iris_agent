"""Ce qu'Iris répond quand une demande a changé des fiches. À lire à voix haute."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import datetime

from shared.action_texts import TELL_THE_PLACE, question_about, title_of
from shared.actions import Step, StepStatus, missing_fields
from shared.i18n import tr

# Textes sources en français, à traduire avec `tr()`.
_READY = "C'est prêt. Relis, puis confirme."
_CORRECTED = "C'est corrigé."
_DROPPED = "C'est retiré."


def reply_about(
    steps: Iterable[Step], touched: Collection[int], dropped: Collection[Step], now: datetime
) -> str:
    """Dit ce qui a changé, puis ce qui manque à la première fiche incomplète.

    Args:
        steps: Toutes les fiches, une fois changées.
        touched: Numéros de celles que la demande a corrigées ou ajoutées.
        dropped: Celles qu'elle a retirées.
        now: Moment présent.

    Returns:
        La réponse, vide si la demande n'a rien changé.
    """
    if not touched and not dropped:
        return ""
    said: list[str] = []
    if any(step.status is StepStatus.OPENED for step in dropped):
        # Iris n'annule rien là-bas, et ne sait pas si c'était déjà réservé.
        said += [tr(_DROPPED), tr(TELL_THE_PLACE)]
    elif not touched:
        said.append(tr(_DROPPED))
    drafts = [step for step in steps if step.status is StepStatus.DRAFT]
    is_to_confirm = any(step.id in touched for step in drafts)
    if touched and not is_to_confirm:
        said.append(tr(_CORRECTED))
    # Les fiches dont la demande parle d'abord. Si une plus ancienne attend encore son heure,
    # « C'est prêt » serait faux.
    for step in sorted(drafts, key=lambda step: step.id not in touched):
        if missing := missing_fields(step.action, now):
            said.append(f"{title_of(step.action)}. {question_about(step.action, missing)}")
            break
    else:
        if is_to_confirm:
            said.append(tr(_READY))
    return " ".join(said)
