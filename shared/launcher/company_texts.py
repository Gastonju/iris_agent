"""Les phrases de la fiche d'une société, les mêmes à l'écran et dans le rapport à enregistrer.

La fiche arrive en données simples, déjà calculée. Rien n'est recalculé ici : les nombres sont
seulement écrits comme dans la langue de la personne.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from shared.i18n import long_date, tr
from shared.launcher.company_study import StudyTexts
from shared.launcher.ideas_page import big_money, money, number, one_line, percent

DASH = "–"
# Seule version de la fiche que cet écran sait lire.
_FORMAT_VERSION = 1
_YEARS_SHOWN = 5
_PEERS_NAMED = 5
_FOUND, _NOT_CHECKED = "found", "not_checked"
_NOT_APPLICABLE, _ESTIMATED = "not_applicable", "estimated"
_MISSING_FIGURE, _UNKNOWN_BUSINESS = "missing_figure", "unknown"
_TRAILING_YEAR = "trailing_year"
_US_GAAP = "us-gaap"

Row = Mapping[str, Any]

# Textes sources en français, à traduire avec `tr()`. Parties de la fiche, dans l'ordre des choix.
CATEGORY_LABELS = {
    "profitability": "Rentabilité",
    "growth": "Croissance",
    "cash_flow": "Trésorerie",
    "solvency": "Dette",
    "liquidity": "Paiements de l'année",
    "valuation": "Prix en bourse",
}
# Montants d'un exercice, chacun avec les lignes de comptes qui peuvent le donner.
_YEARLY_FIGURES = (
    ("Ventes", ("revenue",)),
    ("Résultat opérationnel", ("operating_profit",)),
    ("Bénéfice", ("net_income_group", "net_income")),
    ("Argent encaissé par l'activité", ("operating_cash_flow",)),
    ("Total de ce que la société possède", ("assets",)),
)
# Trois des cinq angles, avec ce qui se regarde dans tous les métiers, en plus des indicateurs du
# sien. Les deux autres, la bourse et la suite, sont des phrases.
_ANGLES = {
    "activity": (
        ("profitability", "growth", "cash_flow"),
        (
            "revenue_growth",
            "operating_margin",
            "return_on_invested_capital",
            "free_cash_flow_margin",
        ),
    ),
    "health": (
        ("solvency", "liquidity"),
        ("net_debt_to_ebitda", "interest_coverage", "current_ratio"),
    ),
    "price": (
        ("valuation",),
        ("price_to_earnings", "ev_to_ebitda", "free_cash_flow_yield"),
    ),
}
_FACT_METRIC = "market_cap"


@dataclass(frozen=True)
class FigureTexts:
    """Une ligne d'un tableau d'indicateurs.

    Attributes:
        name: Nom de l'indicateur.
        meaning: Ce qu'il veut dire.
        value: Sa valeur, ou un tiret.
        usual: Milieu de ses exercices précédents, ou un tiret.
        peers: Milieu des sociétés du même métier, ou un tiret.
        note: Pourquoi il manque, ou ce qui le rend approché. Vide s'il n'y a rien à dire.
        levels: Les trois valeurs en nombres, pour les dessiner. `None` pour un tiret.
    """

    name: str
    meaning: str
    value: str
    usual: str
    peers: str
    note: str
    levels: tuple[float | None, float | None, float | None] = (None, None, None)


@dataclass(frozen=True)
class ChangeTexts:
    """Un indicateur qui a bougé.

    Attributes:
        title: Son nom et ses deux valeurs.
        reading: Ce que ce changement veut dire.
        is_better: Bon signe, mauvais signe, ou `None`.
        name: Son nom seul.
        values: Ses deux valeurs seules.
    """

    title: str
    reading: str
    is_better: bool | None
    name: str = ""
    values: str = ""


@dataclass(frozen=True)
class YearlyAmount:
    """Un montant, exercice par exercice, à dessiner.

    Attributes:
        title: Ce que c'est.
        years: Les exercices, du plus ancien au plus récent.
        amounts: Ses montants, `None` quand les comptes ne le donnent pas.
        texts: Les mêmes, écrits.
    """

    title: str
    years: tuple[str, ...]
    amounts: tuple[float | None, ...]
    texts: tuple[str, ...]


@dataclass(frozen=True)
class WarningTexts:
    """Un point à vérifier.

    Attributes:
        title: Ce qui est constaté.
        reading: Ce que cela peut indiquer.
        limits: Ce qui peut le relativiser.
    """

    title: str
    reading: str
    limits: str


class CompanyTexts:
    """Tout ce que dit une fiche, prêt à être affiché."""

    def __init__(self, document: Row, earlier: Row | None = None) -> None:
        """Range la fiche pour la lire vite.

        Args:
            document: La fiche.
            earlier: Ce que ses comptes disaient le jour qui intéresse la personne (voir `since`).

        Raises:
            ValueError: Elle est écrite pour une autre version d'Iris.
        """
        if document.get("format_version") != _FORMAT_VERSION:
            raise ValueError("fiche d'une autre version")
        self._document = document
        self._overview: Row = document["company_overview"]
        self._findings: Row = document["financial_insights"]
        self._metrics: dict[str, Row] = {
            metric["id"]: metric
            for category in CATEGORY_LABELS
            for metric in document[category]["metrics"]
        }
        self._quarter_metrics: dict[str, Row] = {
            metric["id"]: metric
            for category in CATEGORY_LABELS
            for metric in document[category]["latest_quarter"]
        }
        self._usual = {
            trend["id"]: trend["past"]["median"]
            for trend in document["historical_trends"]
            if trend["past"]
        }
        peers = self._findings["peers"] or {"metrics": (), "companies": (), "caveats": ()}
        self._peers: Row = peers
        self.study = StudyTexts(document)
        # Absent quand les comptes viennent d'Iris.
        self._own_report: Row | None = document.get("own_report")
        self._earlier = earlier
        self._peer_values = {m["id"]: m["peers"]["median"] for m in peers["metrics"] if m["peers"]}

    # ─── Qui et quand ─────────────────────────────────────────────────────────

    @property
    def name(self) -> str:
        """Nom de la société."""
        return one_line(self._overview["name"])

    @property
    def subtitle(self) -> str:
        """Son métier s'il est connu, sa devise et sa norme comptable."""
        business = tr(self._overview["business"]["name"]) if self.has_known_business else ""
        standard = (
            tr("normes comptables américaines")
            if self._overview["accounting_standard"] == _US_GAAP
            else tr("normes comptables internationales")
        )
        accounts = tr("comptes en {currency}").format(currency=self._overview["currency"])
        texts = " · ".join(filter(None, (business, accounts, standard)))
        return texts[:1].upper() + texts[1:]

    @property
    def has_known_business(self) -> bool:
        """Faux pour une société française : ses comptes ne disent pas son métier."""
        return bool(self._overview["business"]["id"] != _UNKNOWN_BUSINESS)

    @property
    def period(self) -> str:
        """Douze mois sur lesquels porte la fiche, jour de leur publication, et leur retard."""
        period = self._overview["period"]
        if self._own_report is not None:
            text = tr("Exercice terminé le {end}, lu dans le rapport que tu as ouvert.")
            checked = (
                tr("Le numéro officiel écrit dedans est bien celui de cette société.")
                if self._own_report["is_verified"]
                else tr("Iris n'a pas pu vérifier que c'est bien celui de cette société.")
            )
            newer = tr(
                "Un rapport plus récent est déjà sorti : tant que tu ne l'as pas ouvert, Iris ne "
                "compare pas le cours à ces comptes."
            )
            parts = [text.format(end=_day(period["end"])), checked]
            return " ".join([*parts, newer] if self._own_report["is_outdated"] else parts)
        text = (
            tr("Douze mois jusqu'au {end}, d'après ses derniers trimestres. Publiés le {day}.")
            if period["kind"] == _TRAILING_YEAR
            else tr("Exercice terminé le {end}, comptes publiés le {day}.")
        )
        text = text.format(end=_day(period["end"]), day=_day(period["published"]))
        newer = self._document["data_quality"]["dates"]["newer_period_end"]
        if newer is None:
            return text
        late = tr(
            "Iris connaît aussi ses chiffres jusqu'au {day}, mais il lui manque une période "
            "d'avant pour en faire douze mois : cette fiche est donc en retard."
        )
        return f"{text} {late.format(day=_day(newer))}"

    @property
    def calculated(self) -> str:
        """Jour du calcul : une fiche enregistrée vieillit."""
        day = _day(self._document["calculated_on"])
        return tr("Fiche calculée par Iris le {day}.").format(day=day)

    @property
    def report(self) -> str:
        """Adresse du rapport officiel, vide si la personne l'a ouvert elle-même."""
        return "" if self._own_report is not None else str(self._overview["period"]["source"])

    @property
    def source(self) -> str:
        """D'où viennent les chiffres."""
        return f"{tr('Rapport officiel :')} {self.report or tr('un fichier ouvert sur ce PC.')}"

    def facts(self) -> list[tuple[str, str, str]]:
        """Les quatre montants à connaître d'abord : nom, valeur, précision."""
        price, value = self._overview["price"], self._metrics[_FACT_METRIC]
        is_old = self._own_report is not None and self._own_report["is_outdated"]
        missing = tr("comptes trop anciens") if is_old else tr("aucun récent")
        found = [
            (
                tr("Dernier cours"),
                money(float(price["value"]), price["currency"]) if price else DASH,
                tr("le {day}").format(day=_day(price["day"])) if price else missing,
            ),
            (
                tr("Valeur en bourse"),
                self._value(value),
                tr("valeur approchée") if value["status"] == _ESTIMATED else self._note(value),
            ),
        ]
        statement = self._current_statement()
        for title, figures in (_YEARLY_FIGURES[0], _YEARLY_FIGURES[2]):
            amount = _figure(statement, figures)
            shown = DASH if amount is None else big_money(amount, statement["currency"])
            found.append((tr(title), shown, tr("sur douze mois")))
        return found

    def _current_statement(self) -> Row:
        statements = self._document["financial_statements"]
        trailing = statements["trailing_year"]
        is_trailing = self._overview["period"]["kind"] == _TRAILING_YEAR
        found: Row = trailing if is_trailing and trailing else statements["years"][0]
        return found

    # ─── Indicateurs ──────────────────────────────────────────────────────────

    def angle(self, angle: str) -> list[FigureTexts]:
        """Ce qu'il faut regarder d'abord sous un angle : d'abord ce qui compte dans son métier.

        Args:
            angle: L'un de `_ANGLES`.
        """
        return self._rows(self._angle_metrics(angle))

    def _angle_metrics(self, angle: str) -> list[Row]:
        categories, common = _ANGLES[angle]
        known = {m["id"] for category in categories for m in self._document[category]["metrics"]}
        wanted = dict.fromkeys((*self._overview["key_metrics"], *common))
        return [self._metrics[name] for name in wanted if name in known]

    def since(self) -> tuple[list[tuple[str, str, str]], str]:
        """Ses comptes connus le jour où la personne a écrit sa raison, et ceux d'aujourd'hui.

        Returns:
            Nom, valeur d'alors et valeur d'aujourd'hui des indicateurs à regarder d'abord, puis une
            phrase qui dit quelles périodes sont comparées. Aucun indicateur s'il n'y a rien à
            comparer.
        """
        if self._earlier is None:
            return [], tr("Iris ne connaît pas les comptes publiés à cette date.")
        then, now = self._earlier["period"]["end"], self._overview["period"]["end"]
        if then >= now:
            return [], tr("Aucun nouveau compte n'est sorti depuis.")
        before = {metric["id"]: metric for metric in self._earlier["metrics"]}
        rows = [
            (tr(metric["name"]), self._value(old), self._value(metric))
            for angle in ("activity", "health")
            for metric in self._angle_metrics(angle)
            if metric["value"] is not None
            and (old := before.get(metric["id"])) is not None
            and old["value"] is not None
        ]
        text = tr("Comptes connus ce jour-là : douze mois jusqu'au {then}. Aujourd'hui : {now}.")
        return rows, text.format(then=_day(then), now=_day(now))

    def ahead(self) -> list[str]:
        """Ce qui peut changer, et combien de points sont à vérifier dans ses comptes."""
        found = sum(check["outcome"] == _FOUND for check in self._findings["anomalies"])
        if not found:
            return self.study.ahead()
        text = tr("Points à vérifier dans ses comptes : {n}, détaillés plus bas.")
        return [text.format(n=found), *self.study.ahead()]

    def category(self, category: str) -> list[FigureTexts]:
        """Tous les indicateurs d'une partie de la fiche.

        Args:
            category: L'une de `CATEGORY_LABELS`.
        """
        return self._rows(self._document[category]["metrics"])

    def _rows(self, metrics: Iterable[Row]) -> list[FigureTexts]:
        """Une ligne par indicateur qui a un sens dans ce métier."""
        return [
            FigureTexts(
                tr(metric["name"]),
                tr(metric["meaning"]),
                self._value(metric),
                self._median(metric, self._usual),
                self._median(metric, self._peer_values),
                self._note(metric),
                (
                    _number(metric["value"]),
                    _number(self._usual.get(metric["id"])),
                    _number(self._peer_values.get(metric["id"])),
                ),
            )
            for metric in metrics
            if metric["status"] != _NOT_APPLICABLE
        ]

    def _value(self, metric: Row) -> str:
        if metric["value"] is None:
            return DASH
        text = _write(metric["value"], metric["unit"], metric["currency"])
        return f"≈ {text}" if metric["status"] == _ESTIMATED else text

    def _median(self, metric: Row, known: Mapping[str, str]) -> str:
        value = known.get(metric["id"])
        return DASH if value is None else _write(value, metric["unit"], metric["currency"])

    def _note(self, metric: Row) -> str:
        if metric["value"] is None:
            if metric["reason"] == _MISSING_FIGURE and metric["missing"]:
                names = ", ".join(tr(figure["name"]) for figure in metric["missing"])
                return tr("Absent des comptes publiés : {names}.").format(names=names)
            return tr(metric["reason_text"] or "")
        if metric["status"] == _ESTIMATED:
            return " ".join(tr(caveat["text"]) for caveat in metric["caveats"])
        return ""

    # ─── Ce qui change ────────────────────────────────────────────────────────

    def year_changes(self) -> list[ChangeTexts]:
        """Ce qui a bougé en un an, sur douze mois."""
        return self._changes(self._metrics)

    def quarter_changes(self) -> list[ChangeTexts]:
        """Ce qui a bougé au dernier trimestre, comparé au même un an plus tôt."""
        return self._changes(self._quarter_metrics)

    def _changes(self, metrics: Mapping[str, Row]) -> list[ChangeTexts]:
        """Constats qui portent sur la même période que ces indicateurs."""
        found = []
        for change in self._findings["observations"]:
            metric = metrics.get(change["metric"])
            if metric is None or metric["start"] != change["start"]:
                continue
            name = tr(metric["name"])
            before = _write(change["previous"], metric["unit"], metric["currency"])
            now = _write(change["current"], metric["unit"], metric["currency"])
            title = tr("{name} : de {before} à {now}").format(name=name, before=before, now=now)
            reading, values = tr(change["interpretation"]), f"{before} → {now}"
            found.append(ChangeTexts(title, reading, change["is_better"], name, values))
        return found

    def warnings(self) -> list[WarningTexts]:
        """Ce qui mérite d'être vérifié dans les comptes, le plus marqué d'abord."""
        order = ("high", "medium", "low")
        found = [check for check in self._findings["anomalies"] if check["outcome"] == _FOUND]
        found.sort(key=lambda check: order.index(check["severity"]))
        return [
            WarningTexts(tr(check["name"]), tr(check["explanation"]), tr(check["limits"]))
            for check in found
        ]

    def checks_text(self) -> str:
        """Combien de vérifications ont été faites, et combien n'ont pas pu l'être."""
        outcomes = [check["outcome"] for check in self._findings["anomalies"]]
        found, missed = outcomes.count(_FOUND), outcomes.count(_NOT_CHECKED)
        text = tr("Vérifications faites : {n}. Points signalés : {found}.").format(
            n=len(outcomes) - missed, found=found
        )
        if missed:
            rest = tr("Vérifications impossibles, faute de chiffres : {n}.").format(n=missed)
            text = f"{text} {rest}"
        return text

    # ─── Ses exercices ────────────────────────────────────────────────────────

    def years(self) -> tuple[list[str], list[tuple[str, list[str]]]]:
        """Montants des derniers exercices : leurs années, puis une ligne par montant.

        Un exercice publié dans une autre devise n'est pas montré à côté des autres.
        """
        found = self.yearly_amounts()
        years = [str(date.fromisoformat(year["end"]).year) for year in self._own_years()]
        return years, [(amount.title, list(amount.texts)) for amount in found]

    def _own_years(self) -> list[Row]:
        """Derniers exercices, du plus ancien au plus récent, dans la devise d'aujourd'hui."""
        every_year: Sequence[Row] = self._document["financial_statements"]["years"]
        currency = self._overview["currency"]
        kept = [year for year in every_year if year["currency"] == currency][:_YEARS_SHOWN]
        kept.reverse()
        return kept

    def yearly_amounts(self) -> list[YearlyAmount]:
        """Les mêmes montants que `years`, avec leurs nombres, pour les dessiner."""
        kept, currency = self._own_years(), self._overview["currency"]
        years = tuple(str(date.fromisoformat(year["end"]).year) for year in kept)
        found = []
        for title, figures in _YEARLY_FIGURES:
            amounts = tuple(_figure(year, figures) for year in kept)
            if any(amount is not None for amount in amounts):
                texts = tuple(DASH if a is None else big_money(a, currency) for a in amounts)
                found.append(YearlyAmount(tr(title), years, amounts, texts))
        return found

    # ─── Limites et sources ───────────────────────────────────────────────────

    def peers_text(self) -> str:
        """À qui la société est comparée, et avec quelles réserves."""
        names = [one_line(peer["name"]) for peer in self._peers["companies"]]
        if not names and not self.has_known_business:
            return tr("Ses comptes ne disent pas son métier : Iris ne la compare à aucune autre.")
        if not names:
            return tr(
                "Aucune société comparable : même métier et mêmes dates, parmi celles dont Iris a "
                "les comptes."
            )
        shown, others = names[:_PEERS_NAMED], len(names) - _PEERS_NAMED
        # « Apple Inc. » finit déjà par un point.
        listed = ", ".join(shown)
        text = (
            tr("Ses semblables : {names} et {n} autres.").format(names=listed, n=others)
            if others > 0
            else tr("Ses semblables : {names}.").format(names=listed.removesuffix("."))
        )
        caveats = " ".join(tr(caveat["text"]) for caveat in self._peers["caveats"])
        return f"{text} {caveats}".strip()

    def limits(self) -> list[str]:
        """Ce qui manque à cette fiche, et ce qui rend certains chiffres approchés."""
        unknown = [
            tr("{name} : {state}").format(name=tr(missing["name"]), state=tr(missing["why"]))
            for missing in self._overview["impossible_metrics"]
        ]
        doubts = [tr(caveat["text"]) for caveat in self._document["data_quality"]["caveats"]]
        return [*unknown, *doubts]

    @property
    def disclaimer(self) -> str:
        """Ce que la fiche n'est pas."""
        return tr(self._document["disclaimer"])


def _figure(statement: Row, wanted: Sequence[str]) -> float | None:
    """Premier de ces montants que contient un relevé."""
    known = {figure["id"]: figure["value"] for figure in statement["figures"]}
    return next((float(known[name]) for name in wanted if name in known), None)


def _number(text: str | None) -> float | None:
    return None if text is None else float(text)


def _write(value: str, unit: str, currency: str | None) -> str:
    amount = float(value)
    if unit == "percent":
        return percent(amount, decimals=1)
    if unit == "points":
        return tr("{n} pts").format(n=number(amount * 100, 1, signed=True))
    if unit == "money":
        return big_money(amount, currency or "")
    return tr("{n} fois").format(n=number(amount, 1 if abs(amount) >= 10 else 2))


def _day(text: str) -> str:
    return long_date(date.fromisoformat(text))
