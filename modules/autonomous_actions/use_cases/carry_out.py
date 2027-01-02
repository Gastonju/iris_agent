"""Ce que fait une fiche confirmée : ouvrir, copier, noter.

Rien ici ne décide d'agir : la façade n'appelle ces fonctions qu'après le clic de la personne. Une
fiche entre, la même ressort avec son nouvel état.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from modules.autonomous_actions.use_cases.hold_call import PROBLEMS, CallEnd, CallResult
from modules.autonomous_actions.use_cases.links import (
    Link,
    booking_link,
    call_link,
    mail_link,
    whatsapp_link,
)
from modules.autonomous_actions.use_cases.ports import Desktop, Diary
from shared.action_texts import booking_request, booking_subject, spoken, title_of
from shared.actions import (
    Action,
    Booking,
    Message,
    NewEvent,
    NewTask,
    PastAction,
    Step,
    StepProblem,
    StepStatus,
    Way,
    moment_of,
)
from shared.agenda import Event, Saved


def carry_out(step: Step, booking_name: str, desktop: Desktop, diary: Diary) -> Step:
    """Fait ce que dit une fiche, sauf un évènement, que l'agenda enregistre à son rythme.

    Args:
        step: Fiche complète, que la personne vient de confirmer, sans problème en cours.
        booking_name: Au nom de qui réserver, vide s'il n'est pas choisi.
        desktop: Ce qui ouvre un lien et remplit le presse-papiers.
        diary: La liste des tâches.

    Returns:
        La fiche terminée ou ouverte, ou de nouveau à confirmer si rien n'a marché.
    """
    action = step.action
    if isinstance(action, NewTask):
        if diary.add_task(title_of(action), action.kind, action.due):
            return replace(step, status=StepStatus.DONE)
        return replace(step, status=StepStatus.DRAFT, problem=StepProblem.NOT_SAVED)
    if isinstance(action, Booking) and action.way is Way.PHONE:
        # D'abord ce qu'il faut dire. L'appel part d'un autre clic.
        return replace(step, status=StepStatus.OPENED)
    shown = show(step, booking_name, desktop)
    if shown.problem is not None:
        return replace(shown, status=StepStatus.DRAFT)
    is_copy = isinstance(action, Message) and action.way is Way.COPY
    return replace(shown, status=StepStatus.DONE if is_copy else StepStatus.OPENED)


def show(step: Step, booking_name: str, desktop: Desktop) -> Step:
    """Ouvre la page ou l'appli d'une fiche, ou copie son texte, sans changer son état.

    Un évènement et une tâche n'ouvrent rien.
    """
    action = step.action
    if isinstance(action, Message) and action.way is Way.COPY:
        desktop.copy(action.text)
        return replace(step, problem=None)
    link, text = _way_out(action, booking_name)
    if link is None:
        return step
    if not desktop.open(link.address):
        return replace(step, problem=StepProblem.NOT_OPENED)
    if link.is_text_left_out:
        desktop.copy(text)
    return replace(step, problem=None, is_text_copied=link.is_text_left_out)


def leaves_text_out(action: Action, booking_name: str) -> bool:
    """Le texte est trop long pour le lien : il sera copié, à coller par la personne."""
    link, _ = _way_out(action, booking_name)
    return link is not None and link.is_text_left_out


def _way_out(action: Action, booking_name: str) -> tuple[Link | None, str]:
    """Le lien à ouvrir, et le texte qu'il contient."""
    if isinstance(action, Booking | Message) and action.way is Way.PHONE:
        return call_link(action.phone), ""
    if isinstance(action, Booking) and action.way is Way.ONLINE:
        return booking_link(action), ""
    if isinstance(action, Booking) and action.way is Way.EMAIL:
        request = booking_request(action, booking_name)
        return mail_link(action.email, booking_subject(action), request), request
    if isinstance(action, Message) and action.way is Way.WHATSAPP:
        return whatsapp_link(action.phone, action.text), action.text
    if isinstance(action, Message) and action.way is Way.EMAIL:
        return mail_link(action.email, action.subject, action.text), action.text
    return None, ""


def event_of(action: Action) -> Event | None:
    """Ce qu'il faut mettre dans l'agenda. `None` si l'action n'a pas de date."""
    moment = moment_of(action)
    if moment is None or not isinstance(action, Booking | NewEvent):
        return None
    starts, ends, is_all_day = moment
    place = spoken(action.place)
    if isinstance(action, Booking):
        place = ", ".join(part for part in (action.place, action.city) if part)
    return Event(title_of(action), place, starts, ends, is_all_day)


def after_saving(step: Step, saved: Saved, retry: StepStatus) -> Step:
    """La fiche une fois l'agenda servi.

    Args:
        step: Fiche en cours d'enregistrement, sans problème en cours.
        saved: Ce que répond l'agenda.
        retry: État auquel revenir si rien n'est enregistré.
    """
    if saved is Saved.NOWHERE:
        return replace(step, status=retry, problem=StepProblem.NOT_SAVED)
    is_only_here = saved is Saved.ONLY_HERE
    return replace(step, status=StepStatus.DONE, is_only_on_this_pc=is_only_here)


def after_talking(step: Step, result: CallResult) -> Step:
    """La fiche une fois l'appel fini : terminée, ou de nouveau à confirmer.

    Args:
        step: Fiche de l'appel, sans problème en cours.
        result: Ce que l'appel a donné.
    """
    if result.end in (CallEnd.DONE, CallEnd.TAKEN_OVER):
        return replace(step, status=StepStatus.DONE, result=result.text)
    return replace(step, status=StepStatus.DRAFT, problem=PROBLEMS.get(result.end))


def past_of(action: Action, done_at: datetime) -> PastAction:
    """La ligne de l'historique : un titre et une date, jamais le texte d'un message."""
    moment = moment_of(action)
    if moment is None:
        return PastAction(done_at, title_of(action))
    starts, _, is_all_day = moment
    return PastAction(done_at, title_of(action), starts, is_all_day)
