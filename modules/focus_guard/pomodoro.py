"""Minuteur Pomodoro : logique pure pilotée par horodatage.

Pas de `QTimer` ni de thread dédié ici (décision du projet : un seul
`QTimer` sur le thread Qt principal pilote le poll de `FocusGuard`, qui
appelle `advance_if_elapsed()` à chaque tick — voir `focus_guard.py`). Un
minuteur piloté par horodatage plutôt que par décompte reste exact même si
des polls sont retardés (ex. machine en veille), contrairement à un simple
compteur décrémenté à chaque tick.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from modules.focus_guard import constants
from modules.focus_guard.detector import format_duration
from shared.i18n import tr


class PomodoroPhase(StrEnum):
    """Phase courante du Pomodoro.

    `FINISHED` : les cycles demandés sont terminés, le minuteur attend que
    l'utilisateur choisisse de repartir ou d'arrêter.
    """

    IDLE = "idle"
    WORK = "work"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"
    FINISHED = "finished"


_PHASE_DURATIONS_S: dict[PomodoroPhase, int] = {
    PomodoroPhase.WORK: constants.POMODORO_WORK_MIN * 60,
    PomodoroPhase.SHORT_BREAK: constants.POMODORO_SHORT_BREAK_MIN * 60,
    PomodoroPhase.LONG_BREAK: constants.POMODORO_LONG_BREAK_MIN * 60,
}


@dataclass
class PomodoroTimer:
    """Minuteur Pomodoro à état (sessions de travail, pauses, cycles).

    Un cycle = `sessions_per_cycle` sessions de travail séparées par des pauses
    courtes, puis une pause longue. `cycles` cycles s'enchaînent, puis le
    minuteur attend en `FINISHED`.

    Attributes:
        session: Rang de la session de travail en cours (ou qui vient de finir)
            dans son cycle, à partir de 1 — 0 si le minuteur est arrêté.
        cycle: Rang du cycle en cours, à partir de 1 — 0 si arrêté.
    """

    phase: PomodoroPhase = PomodoroPhase.IDLE
    session: int = 0
    cycle: int = 0
    sessions_per_cycle: int = constants.POMODORO_SESSIONS_PER_CYCLE
    cycles: int = constants.POMODORO_CYCLES
    phase_started_at: datetime | None = None
    phase_duration_s: int = 0
    # Copie par instance (pas une référence directe à `_PHASE_DURATIONS_S`) :
    # `set_durations()` doit pouvoir changer les durées d'UN minuteur sans
    # affecter les autres (ex. plusieurs `FocusGuard` en test). Lue au moment
    # de la construction, pas à la définition de la classe, pour que
    # `dev_fast_mode.apply_fast_test_overrides()` (qui mute le dict module,
    # appelé avant la construction dans `main.py`) reste pris en compte.
    phase_durations_s: dict[PomodoroPhase, int] = field(
        default_factory=lambda: dict(_PHASE_DURATIONS_S)
    )

    @property
    def work_duration_s(self) -> int:
        """Durée de la session de travail en cours, sinon de la prochaine."""
        if self.phase is PomodoroPhase.WORK:
            return self.phase_duration_s
        return self.phase_durations_s[PomodoroPhase.WORK]

    def set_durations(self, *, work_min: int, short_break_min: int, long_break_min: int) -> None:
        """Change les durées des 3 phases (réglage utilisateur, écran détail Focus Guard).

        N'affecte pas la phase en cours (`phase_duration_s` déjà figée) : la
        nouvelle durée ne s'applique qu'à partir de la prochaine entrée dans
        cette phase — pas de retour en arrière ni d'avance surprise sur un
        minuteur déjà en train de tourner.

        Args:
            work_min: Durée de la phase de travail, en minutes (>= 1).
            short_break_min: Durée de la pause courte, en minutes (>= 1).
            long_break_min: Durée de la pause longue, en minutes (>= 1).

        Raises:
            ValueError: Si une des 3 durées est inférieure à 1 minute.
        """
        if work_min < 1 or short_break_min < 1 or long_break_min < 1:
            raise ValueError(
                "Les durées Pomodoro doivent être >= 1 minute "
                f"(reçu travail={work_min}, pause courte={short_break_min}, "
                f"pause longue={long_break_min})."
            )
        self.phase_durations_s[PomodoroPhase.WORK] = work_min * 60
        self.phase_durations_s[PomodoroPhase.SHORT_BREAK] = short_break_min * 60
        self.phase_durations_s[PomodoroPhase.LONG_BREAK] = long_break_min * 60

    def set_cycles(self, *, sessions_per_cycle: int, cycles: int) -> None:
        """Change la longueur d'un cycle et le nombre de cycles enchaînés.

        Pris en compte à la fin de la phase en cours, qui n'est jamais coupée.

        Args:
            sessions_per_cycle: Sessions de travail avant la pause longue.
            cycles: Cycles enchaînés avant d'attendre l'utilisateur.

        Raises:
            ValueError: Si une valeur est hors de `1..POMODORO_MAX_COUNT`.
        """
        for count in (sessions_per_cycle, cycles):
            if not 1 <= count <= constants.POMODORO_MAX_COUNT:
                raise ValueError(
                    f"Nombre de sessions ou de cycles hors plage 1-{constants.POMODORO_MAX_COUNT}"
                    f" (reçu {count})."
                )
        self.sessions_per_cycle = sessions_per_cycle
        self.cycles = cycles

    def start(self, now: datetime) -> None:
        """Démarre (ou redémarre) à la 1re session de travail du 1er cycle."""
        self.session = 1
        self.cycle = 1
        self._enter_phase(PomodoroPhase.WORK, now)

    def stop(self) -> None:
        """Arrête le Pomodoro — retour à `IDLE`, compteurs perdus."""
        self.session = 0
        self.cycle = 0
        self._leave_timed_phases(PomodoroPhase.IDLE)

    def remaining_s(self, now: datetime) -> int:
        """Secondes restantes dans la phase courante (0 si `IDLE` ou `FINISHED`)."""
        if self.phase_started_at is None:
            return 0
        elapsed = (now - self.phase_started_at).total_seconds()
        return max(0, int(self.phase_duration_s - elapsed))

    def advance_if_elapsed(self, now: datetime) -> bool:
        """Passe à la phase suivante si la phase courante est épuisée.

        Travail -> pause courte, ou pause longue si le cycle est complet.
        Pause courte -> session suivante. Pause longue -> cycle suivant, ou
        `FINISHED` après le dernier cycle demandé.

        Args:
            now: Horodatage courant.

        Returns:
            `True` si une transition de phase a eu lieu.
        """
        if self.phase_started_at is None or self.remaining_s(now) > 0:
            return False
        if self.phase is PomodoroPhase.WORK:
            cycle_complete = self.session >= self.sessions_per_cycle
            self._enter_phase(
                PomodoroPhase.LONG_BREAK if cycle_complete else PomodoroPhase.SHORT_BREAK, now
            )
        elif self.phase is PomodoroPhase.SHORT_BREAK:
            self.session += 1
            self._enter_phase(PomodoroPhase.WORK, now)
        elif self.cycle < self.cycles:
            self.cycle += 1
            self.session = 1
            self._enter_phase(PomodoroPhase.WORK, now)
        else:
            self._leave_timed_phases(PomodoroPhase.FINISHED)
        return True

    def _enter_phase(self, phase: PomodoroPhase, now: datetime) -> None:
        self.phase = phase
        self.phase_started_at = now
        self.phase_duration_s = self.phase_durations_s[phase]

    def _leave_timed_phases(self, phase: PomodoroPhase) -> None:
        self.phase = phase
        self.phase_started_at = None
        self.phase_duration_s = 0


def build_phase_change_message(
    phase: PomodoroPhase, duration_s: int, session: int, sessions_per_cycle: int
) -> tuple[str, str]:
    """Construit le titre et la phrase annoncés à chaque changement de phase Pomodoro.

    Args:
        phase: Phase qui vient de démarrer.
        duration_s: Durée totale de cette phase, en secondes — pas le temps
            restant, déjà entamé au moment de l'affichage ("9 s" au lieu de 10).
        session: Rang de la session de travail dans son cycle.
        sessions_per_cycle: Nombre de sessions par cycle.

    Returns:
        Le couple (titre, phrase). Les deux types de pause sont distingués.
    """
    duration = format_duration(duration_s)
    if phase is PomodoroPhase.SHORT_BREAK:
        phrase = tr("{duration} pour souffler avant de reprendre.")
        return tr("Pause courte"), phrase.format(duration=duration)
    if phase is PomodoroPhase.LONG_BREAK:
        phrase = tr("{duration} de vraie coupure, bien mérité.")
        return tr("Pause longue"), phrase.format(duration=duration)
    phrase = tr("Session {session} sur {total} : {duration} de concentration.")
    return tr("Au travail"), phrase.format(
        session=session, total=max(session, sessions_per_cycle), duration=duration
    )


def build_cycles_finished_message(cycles: int) -> tuple[str, str]:
    """Construit le titre et la question posée une fois les cycles demandés terminés.

    Args:
        cycles: Nombre de cycles qui viennent de s'enchaîner.

    Returns:
        Le couple (titre, question).
    """
    if cycles == 1:
        return tr("Cycle terminé"), tr("Bravo ! On repart pour un nouveau cycle ?")
    return (
        tr("{cycles} cycles terminés").format(cycles=cycles),
        tr("Bravo ! On repart pour une nouvelle série ?"),
    )
