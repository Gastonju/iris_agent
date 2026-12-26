"""Podcast d'un cours : ses épisodes, et ce que disent les deux voix."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from modules.tutor.outline import Theme
from shared.voice.listening import Listening
from shared.voice.spoken_text import spoken
from shared.voice.voice import Line, Voice

# Au-delà, l'épisode est trop long pour être retenu, et pour une seule réponse de l'IA.
IDEAS_PER_EPISODE = 5
# Le temps de chercher la réponse dans sa tête.
_THINKING_S = 5.0
# L'IA raconte parfois la réplique au lieu de la dire : « Elle pense que les prix montent ».
_REPORTED_RE = re.compile(
    r"^(?:elle|il|léa|she|he) (?:"
    r"(?:pense|croit|suppose|affirme|imagine|conclut|dit|comprend|voit|réalise|constate|trouve)"
    r" (?:que |qu['’])|"
    r"(?:thinks|believes|assumes|says|concludes|understands|sees|realizes) (?:that )?)",
    re.IGNORECASE,
)
# « avec un taux φ » : à l'oreille, « avec un taux » suffit.
_GREEK_RE = re.compile(r"\s*\(?[α-ωΑ-Ω]\)?(?!\w)")


@dataclass(frozen=True)
class Reply:
    """Une réplique, telle qu'elle s'affiche."""

    text: str = field(repr=False)
    # Voix de celle qui apprend : elle doute et se trompe, l'autre explique.
    is_learner: bool = False
    # Question posée à l'élève : un silence le laisse chercher.
    is_question: bool = False


@dataclass(frozen=True)
class Episode:
    """Un dialogue, puis des questions posées à l'élève, chacune suivie de sa réponse."""

    talk: tuple[Reply, ...]
    recall: tuple[Reply, ...]
    # Langue du texte (`fr` ou `en`) : celle d'Iris peut changer ensuite.
    language: str

    @property
    def replies(self) -> tuple[Reply, ...]:
        """Tout l'épisode, dans l'ordre."""
        return self.talk + self.recall


def episodes_of(themes: Sequence[Theme]) -> tuple[Theme, ...]:
    """Ce que couvre chaque épisode, dans l'ordre du cours : un thème, ou une partie d'un long."""
    return tuple(part for theme in themes for part in _parts(theme))


def without_symbols(text: str) -> str:
    """`text` sans les lettres grecques, que personne ne suit à l'oreille."""
    return _GREEK_RE.sub("", text)


def as_said(text: str) -> str:
    """Une réplique telle qu'on la prononce : sans symbole, et à la première personne."""
    said = _REPORTED_RE.sub("", without_symbols(text))
    return said[:1].upper() + said[1:]


def has_voices(language: str) -> bool:
    """Indique si les deux voix de cette langue sont installées."""
    return Voice().speaks(language, with_second=True)


def listening_to(episode: Episode) -> Listening:
    """Prépare l'écoute d'un épisode (voir `has_voices`)."""
    lines = []
    for reply in episode.replies:
        # Une réplique muette garde sa place : le rang entendu est celui de la réplique affichée.
        text = spoken(reply.text, episode.language) or reply.text
        line = Line(text, reply.is_learner)
        lines.append(replace(line, pause_s=_THINKING_S) if reply.is_question else line)
    return Listening(lines, episode.language, Voice())


def _parts(theme: Theme) -> list[Theme]:
    count = -(-len(theme.ideas) // IDEAS_PER_EPISODE)
    if count <= 1:
        return [theme]
    # Des parties de même taille, plutôt qu'une dernière avec une seule idée.
    cuts = [len(theme.ideas) * number // count for number in range(count + 1)]
    return [
        replace(theme, title=f"{theme.title} ({number}/{count})", ideas=theme.ideas[start:end])
        for number, (start, end) in enumerate(zip(cuts, cuts[1:], strict=False), start=1)
    ]
