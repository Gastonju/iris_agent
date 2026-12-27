"""Ce que le prix d'une société raconte : pourquoi il a bougé, et ce qu'il suppose de la suite.

Les nombres viennent de la fiche. Iris dit ce qui est arrivé et ce qu'il faudrait croire, jamais si
le prix est bon : cela dépend de l'avenir, que personne ne connaît.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from shared.i18n import long_date, month_and_year, tr
from shared.launcher.ideas_page import big_money, money, number, percent

_YEAR = 52
# En dessous, la monnaie ou le nombre d'actions n'ont presque rien changé.
_NOTABLE = 0.01
_MILLION, _DOLLAR = 1_000_000, "USD"
_CASH, _PROFIT, _CAPITAL = "cash", "profit", "capital"

Row = Mapping[str, Any]

# Textes sources en français, à traduire avec `tr()`.
_MOVES = {
    "profit": (
        "{start}, son cours a {moved} de {change} (en {currency}). Dans le même temps, ses "
        "bénéfices ont fait {results}, et le prix payé pour un même bénéfice {multiple} : de "
        "{before} à {now} fois."
    ),
    "sales": (
        "{start}, son cours a {moved} de {change} (en {currency}). Dans le même temps, ses ventes "
        "ont fait {results}, et le prix payé pour les mêmes ventes {multiple} : de {before} à "
        "{now} fois. Elle n'a pas de bénéfice à comparer."
    ),
}
# Ce qui est dessiné à côté du cours : les résultats, puis le prix payé pour eux.
_MOVE_PARTS = {
    "profit": ("Ses bénéfices", "Le prix payé pour un même bénéfice"),
    "sales": ("Ses ventes", "Le prix payé pour les mêmes ventes"),
}
_FALL_CAUSES = {
    "multiple": (
        "Ses résultats publiés n'expliquent donc pas cette baisse : les acheteurs attendent moins "
        "de la suite, ou trouvaient l'action trop chère. Iris ne sait pas s'ils ont raison."
    ),
    "results": "Cette baisse suit donc surtout celle de ses résultats.",
}
_RISE_CAUSES = {
    "multiple": (
        "Cette hausse vient donc surtout d'un prix payé plus cher, pas de ses résultats : elle "
        "repose sur ce que les acheteurs attendent."
    ),
    "results": "Cette hausse suit donc surtout celle de ses résultats.",
}
_BOTH = "Ses résultats et ce que les acheteurs acceptent de payer y sont tous deux pour beaucoup."
_RANGES = {
    "profit": (
        "Depuis un an, elle s'est payée entre {low} et {high} fois ses bénéfices, et la moitié du "
        "temps plus de {middle}. Aujourd'hui : {now} fois."
    ),
    "sales": (
        "Depuis un an, elle s'est payée entre {low} et {high} fois ses ventes, et la moitié du "
        "temps plus de {middle}. Aujourd'hui : {now} fois."
    ),
}
# Pour une personne, pour plusieurs, et pour aucune.
_INSIDERS = {
    "buyers": (
        "Un dirigeant ou administrateur a acheté des actions, pour {value}.",
        "{n} dirigeants ou administrateurs ont acheté des actions, pour {value}.",
        "Aucun dirigeant ni administrateur n'a acheté d'actions.",
    ),
    "sellers": (
        "Un dirigeant ou administrateur en a vendu, pour {value}.",
        "{n} dirigeants ou administrateurs en ont vendu, pour {value}.",
        "Aucun n'en a vendu.",
    ),
}
_NEEDS = {
    _CASH: (
        "Un acheteur paie aujourd'hui pour l'argent que la société laissera demain. Voici de "
        "combien cet argent libre doit grandir chaque année pendant {years} ans, puis de {later} "
        "ensuite, pour que le prix d'aujourd'hui rapporte :"
    ),
    _PROFIT: (
        "Ses comptes ne donnent pas son argent libre : Iris part de ses bénéfices. Voici de "
        "combien ils doivent grandir chaque année pendant {years} ans, puis de {later} ensuite, "
        "pour que le prix d'aujourd'hui rapporte :"
    ),
    _CAPITAL: (
        "Une banque ou un assureur se compare à son capital. Voici ce que ce capital doit "
        "rapporter durablement, avec une croissance de {later} par an, pour que le prix "
        "d'aujourd'hui rapporte :"
    ),
}
_NO_EXPECTATION = {
    "not_enough_figures": (
        "Données insuffisantes : il manque un cours récent, ou un bénéfice, pour lire ce que le "
        "prix suppose."
    ),
    "spends_more_than_it_earns": (
        "La société dépense plus d'argent qu'elle n'en encaisse. Son prix repose entièrement sur "
        "des gains à venir, qu'Iris ne sait pas chiffrer."
    ),
    "property_purchases_distort_cash": (
        "Dans l'immobilier, les achats d'immeubles faussent ce calcul : Iris ne le fait pas."
    ),
    "price_too_far_from_cash": (
        "Son prix est trop loin de ce qu'elle gagne aujourd'hui pour que ce calcul ait un sens."
    ),
}


@dataclass(frozen=True)
class NeedTexts:
    """Ce que le prix suppose.

    Attributes:
        intro: Ce qui est calculé, ou pourquoi rien ne l'est.
        cases: Gain voulu, et ce qu'il faut pour l'avoir. Vide sans résultat.
        notes: Ce qui permet de juger si c'est plausible, et les limites.
    """

    intro: str
    cases: tuple[tuple[str, str], ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class MoveTexts:
    """Un mouvement du cours, à dessiner à côté de celui des résultats.

    Attributes:
        since: Depuis quand.
        parts: Nom, évolution et évolution écrite : le cours, les résultats, le prix payé.
        reading: Ce que cela veut dire.
    """

    since: str
    parts: tuple[tuple[str, float, str], ...]
    reading: str


@dataclass(frozen=True)
class VoiceTexts:
    """Ce que d'autres font de l'action, sans dire ce qu'il faudrait en conclure.

    Attributes:
        title: Qui.
        sentences: Les faits.
        caution: Le piège à éviter en les lisant, en une phrase.
        note: Comment les lire, et ce qui n'y est pas.
        link: Ce que dit le lien vers la source.
        source: Son adresse.
    """

    title: str
    sentences: tuple[str, ...]
    caution: str
    note: str
    link: str
    source: str


class StudyTexts:
    """Les phrases sur le prix, sa vie en bourse et la suite."""

    def __init__(self, document: Row) -> None:
        """Garde la fiche.

        Args:
            document: La fiche, avec ou sans sa vie en bourse.
        """
        self._outlook: Row = document["outlook"]
        self._market: Row | None = document.get("market")
        self._insiders: Row | None = document.get("insiders")
        self._holders: Row | None = document.get("holders")
        self._currency: str = document["company_overview"]["currency"]

    def shares(self) -> str:
        """Ce que devient la part de chaque action, vide si rien ne change."""
        growth = _number(self._outlook["share_growth"])
        if growth is None or abs(growth) < _NOTABLE:
            return ""
        text = (
            tr("Nombre d'actions : {change} en un an. Chacune donne droit à une part plus petite.")
            if growth > 0
            else tr(
                "Nombre d'actions : {change} en un an. Chacune donne droit à une part plus grande."
            )
        )
        return text.format(change=_signed(growth))

    def behaviour(self) -> list[str]:
        """Sa vie en bourse, d'après ses seuls cours."""
        texts = self.falls()
        if self._market and (year := self.last_year()) is not None:
            text = tr(
                "En un an, en {currency} : {own}, contre {world} pour un fonds Monde. L'action est "
                "comptée sans ses dividendes, alors que le fonds garde les siens : c'est un peu "
                "sévère avec elle."
            )
            own, world = (_signed(gain) for gain in year)
            texts.insert(0, text.format(currency=self.currency, own=own, world=world))
        return texts

    @property
    def currency(self) -> str:
        """Devise des cours, vide sans cours."""
        return str(self._market["currency"]) if self._market else ""

    def last_year(self) -> tuple[float, float] | None:
        """Ce que l'action et un fonds Monde ont fait en un an, `None` si l'un manque."""
        known = self._market and self._market["behaviour"]
        if not known:
            return None
        year = next(s for s in known["stretches"] if s["weeks"] == _YEAR)
        own, world = _number(year["own"]), _number(year["world"])
        return None if own is None or world is None else (own, world)

    def falls(self) -> list[str]:
        """Sa pire baisse et la taille de ses mouvements, ou pourquoi Iris n'en dit rien."""
        known = self._market and self._market["behaviour"]
        if not known:
            return [tr("Iris n'a pas de cours récent de cette action.")]
        texts = []
        if (fall := known["worst_fall"]) is not None:
            text = (
                tr("Pire baisse : {share}, du {start} au {end}. Rattrapée depuis.")
                if fall["recovered_on"]
                else tr("Pire baisse : {share}, du {start} au {end}. Pas encore rattrapée.")
            )
            start, end = _day(fall["start"]), _day(fall["end"])
            texts.append(text.format(share=percent(-float(fall["share"])), start=start, end=end))
        if (shake := _number(known["shake"])) is not None:
            text = tr("Ses mouvements valent {n} fois ceux d'un fonds Monde.")
            texts.append(text.format(n=number(shake, 1)))
        else:
            texts.append(tr("Moins d'un an de cours : Iris ne mesure pas encore son risque."))
        return texts

    def voices(self) -> tuple[VoiceTexts, ...]:
        """Ce que ses dirigeants et les grands fonds font de ses actions, quand Iris le sait."""
        found = []
        if self._insiders is not None:
            found.append(
                VoiceTexts(
                    title=tr("Ce que font ses dirigeants"),
                    sentences=self._insider_texts(self._insiders),
                    caution=tr(
                        "Un dirigeant vend pour bien des raisons : payer un impôt, acheter une "
                        "maison, ne pas tout garder au même endroit."
                    ),
                    note=tr(
                        "Un achat en dit un peu plus qu'une vente, sans rien garantir. Iris ne "
                        "compte ni les actions reçues comme salaire, ni les opérations de moins de "
                        "10 000 dollars. Un administrateur déclare aussi celles d'un fonds qu'il "
                        "représente."
                    ),
                    link=tr("Voir leurs déclarations"),
                    source=str(self._insiders["source"]),
                )
            )
        if self._holders is not None:
            found.append(
                VoiceTexts(
                    title=tr("Ce que font les grands fonds"),
                    sentences=_holder_texts(self._holders),
                    caution=tr(
                        "Un gérant donne sa liste jusqu'à 45 jours après la fin du trimestre : "
                        "tout a pu changer depuis."
                    ),
                    note=tr(
                        "Beaucoup suivent un indice et achètent sans juger la société. N'y sont ni "
                        "les paris à la baisse, ni la plupart des fonds européens."
                    ),
                    link=tr("Voir les listes officielles"),
                    source=str(self._holders["source"]),
                )
            )
        return tuple(found)

    @staticmethod
    def _insider_texts(known: Row) -> tuple[str, ...]:
        period = tr("Du {start} au {end}, d'après leurs déclarations :")
        texts = [period.format(start=_day(known["since"]), end=_day(known["until"]))]
        for side, (one, many, nobody) in _INSIDERS.items():
            found = known[side]
            if found is None:
                texts.append(tr(nobody))
                continue
            text = tr(one if found["people"] == 1 else many)
            text = text.format(n=found["people"], value=_dollars(found["value"]))
            if found["planned"] >= _NOTABLE:
                planned = tr("Part prévue à l'avance par un calendrier : {share}.")
                text = f"{text} {planned.format(share=percent(found['planned']))}"
            texts.append(text)
        return tuple(texts)

    def ahead(self) -> list[str]:
        """Ce qui peut changer, et ce qu'Iris ne voit pas."""
        texts = []
        if (day := self._outlook["next_report"]) is not None:
            text = tr("Prochains comptes : vers {month}, si elle garde son rythme habituel.")
            texts.append(text.format(month=month_and_year(date.fromisoformat(day))))
        texts.append(
            tr(
                "Iris ne voit ni ses parts de marché, ni ses commandes, ni un procès, un rachat ou "
                "une nouvelle règle. Son rapport officiel et l'actualité en parlent."
            )
        )
        return texts

    def usual_price(self) -> str:
        """Où se place son prix parmi ceux d'un an, vide si Iris ne le sait pas."""
        known = self._market and self._market["usual_multiple"]
        if not known:
            return ""
        return tr(_RANGES[known["base"]]).format(
            **{name: _times(known[name]) for name in ("low", "middle", "high", "now")}
        )

    def moves(self) -> list[str]:
        """Pourquoi son cours a bougé, un paragraphe par départ."""
        return [self._move(move) for move in self._market["moves"]] if self._market else []

    def drawn_moves(self) -> list[MoveTexts]:
        """Les mêmes mouvements que `moves`, avec leurs nombres."""
        return [self._drawn_move(move) for move in self._market["moves"]] if self._market else []

    def _drawn_move(self, move: Row) -> MoveTexts:
        results, multiple = _MOVE_PARTS[move["base"]]
        paid = tr("{change}, de {before} à {now} fois").format(
            change=_signed(float(move["multiple_change"])),
            before=_times(move["multiple_before"]),
            now=_times(move["multiple_now"]),
        )
        name = tr("Son cours, en {currency}").format(currency=self._currency)
        return MoveTexts(
            _move_start(move),
            (
                (name, float(move["change"]), _signed(float(move["change"]))),
                (
                    tr(results),
                    float(move["results_change"]),
                    _signed(float(move["results_change"])),
                ),
                (tr(multiple), float(move["multiple_change"]), paid),
            ),
            " ".join(self._move_causes(move)),
        )

    def _move(self, move: Row) -> str:
        change = float(move["change"])
        texts = [
            tr(_MOVES[move["base"]]).format(
                start=_move_start(move),
                moved=tr("baissé") if change < 0 else tr("monté"),
                change=percent(abs(change)),
                currency=self._currency,
                results=_signed(float(move["results_change"])),
                multiple=_signed(float(move["multiple_change"])),
                before=_times(move["multiple_before"]),
                now=_times(move["multiple_now"]),
            )
        ]
        return " ".join([*texts, *self._move_causes(move)])

    def _move_causes(self, move: Row) -> list[str]:
        """Ce qui explique ce mouvement, et la part de la monnaie."""
        texts, change = [], float(move["change"])
        causes = _FALL_CAUSES if change < 0 else _RISE_CAUSES
        if move["cause"] != "none":
            texts.append(tr(causes.get(move["cause"], _BOTH)))
        gained = float(move["currency_change"])
        if self._market and abs(gained) >= _NOTABLE:
            text = (
                tr("Pour qui compte en {currency}, la monnaie a ajouté {part} : {total} en tout.")
                if gained > 0
                else tr("Pour qui compte en {currency}, la monnaie a ôté {part} : {total} en tout.")
            )
            texts.append(
                text.format(
                    currency=self._market["currency"],
                    part=percent(abs(gained)),
                    total=_signed(float(move["total_change"])),
                )
            )
        return texts

    def needs(self) -> NeedTexts:
        """Ce que le prix d'aujourd'hui suppose de la suite."""
        known: Row = self._outlook["expectation"]
        if known["reason"] is not None:
            return NeedTexts(tr(_NO_EXPECTATION[known["reason"]]), (), ())
        intro = tr(_NEEDS[known["method"]]).format(
            years=known["growth_years"], later=percent(float(known["later_growth"]))
        )
        cases = tuple(
            (
                tr("{share} par an").format(share=percent(float(case["wanted"]))),
                _signed(float(case["needed"]), 1)
                if known["method"] != _CAPITAL
                else percent(float(case["needed"]), decimals=1),
            )
            for case in known["cases"]
        )
        return NeedTexts(intro, cases, tuple(_need_notes(known)))


def _move_start(move: Row) -> str:
    start = "Depuis son plus haut du {day}" if move["is_from_peak"] else "Depuis le {day}"
    return tr(start).format(day=_day(move["since"]))


def _need_notes(known: Row) -> list[str]:
    """De quoi juger, puis ce que le calcul laisse de côté."""
    notes = []
    if (actual := _number(known["actual"])) is not None:
        years = known["actual_years"]
        if known["method"] == _CAPITAL:
            text = tr("Son capital rapporte aujourd'hui {actual}.")
        elif years > 1:
            text = tr("Ses ventes ont fait {actual} par an depuis {years} ans.")
        else:
            text = tr("Ses ventes ont fait {actual} depuis un an.")
        is_capital = known["method"] == _CAPITAL
        shown = percent(actual, decimals=1) if is_capital else _signed(actual, 1)
        notes.append(text.format(actual=shown, years=years))
    if (unusual := _number(known["unusual"])) is not None:
        text = tr(
            "Attention : sa part d'argent libre vaut {n} fois son habitude cette année. Avec une "
            "année ordinaire, le résultat serait très différent."
        )
        notes.append(text.format(n=number(unusual, 1)))
    if known["is_cyclical"]:
        notes.append(
            tr(
                "Attention : ses bénéfices suivent le prix d'une matière première. Une seule année "
                "est un mauvais point de départ."
            )
        )
    if known["method"] == _PROFIT:
        notes.append(
            tr(
                "Une partie du bénéfice doit être réinvestie : la croissance nécessaire est donc "
                "plus haute que ces chiffres."
            )
        )
    notes.append(
        tr(
            "Si tu penses qu'elle fera durablement moins, ce calcul dit que son prix est trop haut "
            "pour ce gain. Ce n'est ni une prévision ni un prix juste : tout dépend de ces "
            "hypothèses."
        )
    )
    return notes


def _number(text: str | None) -> float | None:
    return None if text is None else float(text)


def _signed(share: float, decimals: int = 0) -> str:
    return percent(share, signed=True, decimals=decimals)


def _times(text: str) -> str:
    value = float(text)
    return number(value, 0 if value >= 10 else 1)


def _holder_texts(known: Row) -> tuple[str, ...]:
    held = tr(
        "Au {day}, {n} grands gérants de fonds déclaraient en détenir, pour {value} en tout. Les "
        "plus gros : {names}."
    ).format(
        day=_day(known["day"]),
        n=number(known["managers"], 0),
        value=_dollars(known["value"]),
        names=", ".join(f"{h['name']} ({_dollars(h['value'])})" for h in known["largest"]),
    )
    moves = known["moves"]
    if moves is None:
        return held, tr(
            "L'action a été divisée, a changé de forme ou est arrivée en bourse pendant ce "
            "trimestre : Iris ne compare pas avec le précédent."
        )
    return held, tr(
        "En trois mois, {more} en ont pris davantage et {fewer} ont réduit leur part. Nombre "
        "d'actions qu'ils détiennent ensemble : {change}."
    ).format(
        more=number(moves["more"], 0),
        fewer=number(moves["fewer"], 0),
        change=percent(moves["change"], signed=True, decimals=1),
    )


def _dollars(value: int) -> str:
    """Montant approché : il vient de plusieurs opérations, chacune à son prix."""
    if value >= _MILLION:
        return f"≈ {big_money(value, _DOLLAR)}"
    return f"≈ {money(round(value, -3), _DOLLAR, 0)}"


def _day(text: str) -> str:
    return long_date(date.fromisoformat(text))
