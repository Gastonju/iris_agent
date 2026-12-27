"""Fiche d'un titre d'après ses cours : un ETF, ou une action dont Iris n'a pas les comptes.

La page montre ce que contient un fonds quand Iris reconnaît son indice, et dit ce qu'Iris ne sait
pas. Rien n'y est jugé bon à acheter ou à vendre.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.dashboard import (
    Figure,
    RankedBar,
    make_chart_card,
    make_figure_card,
    make_legend,
    make_ranked_bars,
    make_row,
)
from shared.launcher.fund_cards import (
    HIDDEN_HEDGE,
    build_index_price_card,
    build_inside_card,
    build_peers_card,
    currency_name,
)
from shared.launcher.holdings_cards import PLACE_LABELS
from shared.launcher.ideas_page import CURRENCY_LABELS, money, number, percent
from shared.launcher.live_price import build_live_link
from shared.launcher.own_report_card import OwnReportCard
from shared.launcher.plugin_card import build_plugin_cards
from shared.launcher.price_chart import PriceChart
from shared.launcher.price_controls import PriceSheetItem
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.securities_page import DAILY_BET, INCOME_LABELS, KIND_LABELS
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_label,
    make_paragraph,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

FUND, _SHARE = "fund", "share"
_MONTH, _YEAR = 4, 52
_DASH = "–"
# Au-delà, deux placements montent et baissent presque ensemble (part des mouvements expliquée).
_ALMOST_THE_SAME = 0.9
_LOOSE = 0.25

# Textes sources en français, à traduire avec `tr()`.
STRETCH_LABELS = {_MONTH: "Un mois", 26: "Six mois", _YEAR: "Un an"}


@dataclass(frozen=True)
class Title:
    """Un titre à montrer.

    Attributes:
        isin: Son code.
        name: Son nom.
        kind: Sa nature, parmi `KIND_LABELS`.
        income: Ce qu'un ETF fait des dividendes, `None` si la page d'avant ne le sait pas.
    """

    isin: str
    name: str
    kind: str
    income: str | None = None


class PricePage(QWidget):
    """Une fiche, calculée à l'ouverture et à chaque changement de devise."""

    def __init__(
        self,
        theme: Theme,
        portfolio: PortfolioControls,
        title: Title,
        *,
        on_back: Callable[[], None],
        on_company: Callable[[], None],
    ) -> None:
        """Construit la page, et demande les cours du jour au module.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            title: Le titre à montrer.
            on_back: Appelé pour revenir à la page d'avant.
            on_company: Appelé pour voir les comptes de la société.
        """
        super().__init__()
        self._theme, self._portfolio, self._title = theme, portfolio, title
        self._on_company = on_company
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(14)
        back = make_button(
            tr("← Retour"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        back.clicked.connect(on_back)
        self._layout.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._layout.addStretch(1)
        portfolio.changed.connect(self._show)
        portfolio.price_sheets.changed.connect(self._show)
        portfolio.price_sheets.open()
        if title.kind != FUND:
            # Ses comptes, s'ils existent : une fiche de société va plus loin que des cours.
            portfolio.companies.changed.connect(self._show)
            portfolio.companies.open()
            # Elle dit le numéro officiel de chaque société, pour reconnaître son rapport.
            portfolio.securities.open()
        self._show()

    def _show(self) -> None:
        """Remplace tout ce qui est sous le bouton de retour."""
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        for widget in self._content():
            layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _content(self) -> list[QWidget]:
        title, sheets = self._title, self._portfolio.price_sheets
        sheet = sheets.read(title.isin, title.name, title.kind)
        if sheet is not None:
            cards = [
                self._header(),
                self._facts(sheet),
                *self._path(sheet),
                make_row(self._exposure(sheet), self._risk(sheet)),
            ]
            if sheet.inside is not None:
                cards.append(build_inside_card(self._theme, sheet.inside))
                if sheet.index_price is not None:
                    cards.append(
                        build_index_price_card(
                            self._theme,
                            sheet.priced_index,
                            sheet.index_price,
                            sheet.other_multiples,
                            sheet.inside.index.name,
                        )
                    )
            if sheet.peers is not None and sheet.peers.others:
                cards.append(build_peers_card(self._theme, sheet.peers))
            if self._can_open_accounts():
                reports = self._portfolio.companies.own_reports
                cards.append(OwnReportCard(self._theme, reports, title.isin, title.name))
            names = {"isin": title.isin, "name": title.name}
            cards.append(self._to_check(sheet))
            cards += build_plugin_cards(self._theme, self._portfolio.plugins, title.isin, names)
            return [*cards, self._small_print(sheet)]
        if sheets.status is ModuleStatus.STARTING:
            return [build_message_card(self._theme, tr("Iris va chercher les cours…"), "")]
        if sheets.status is ModuleStatus.UNAVAILABLE:
            button = make_button(tr("Réessayer"), bg=self._theme.teal, fg=self._theme.white)
            button.clicked.connect(sheets.open)
            return [
                build_message_card(
                    self._theme,
                    tr("Les cours ne sont pas arrivés"),
                    tr("Vérifie que ton ordinateur est connecté à Internet, puis réessaie."),
                    button,
                )
            ]
        return [
            build_message_card(
                self._theme,
                tr("Pas de cours récent"),
                tr(
                    "Iris n'en a pas reçu depuis deux semaines pour ce titre. Un prix plus vieux "
                    "ne dirait plus rien."
                ),
            )
        ]

    def _can_open_accounts(self) -> bool:
        """Vrai pour une action dont la personne a ouvert le rapport, ou pourrait l'ouvrir."""
        title, companies = self._title, self._portfolio.companies
        if title.kind != _SHARE:
            return False
        reports = companies.own_reports
        is_missing = not companies.knows(title.isin) and reports.is_possible(title.isin)
        return is_missing or bool(reports.years(title.isin))

    def _header(self) -> QWidget:
        theme, title = self._theme, self._title
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card, spacing=12)
        top = QHBoxLayout()
        top.setSpacing(16)
        names = QVBoxLayout()
        names.setSpacing(2)
        names.addWidget(make_paragraph(title.name, theme.slate_900, size=19, bold=True))
        nature = [tr(KIND_LABELS[title.kind]), title.isin]
        if title.income is not None:
            nature.insert(1, tr(INCOME_LABELS[title.income]))
        names.addWidget(make_paragraph(" · ".join(nature), theme.slate_600))
        top.addLayout(names, 1)
        if self._portfolio.companies.knows(title.isin):
            accounts = make_button(tr("Voir ses comptes"), bg=theme.teal, fg=theme.white)
            accounts.clicked.connect(self._on_company)
            top.addWidget(accounts, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        if self._portfolio.securities.is_daily_bet(title.name, title.kind):
            layout.addWidget(make_paragraph(tr(DAILY_BET), theme.amber_dark, bold=True))
        if live := build_live_link(theme, title.isin):
            layout.addWidget(live)
        return card

    def _facts(self, sheet: PriceSheetItem) -> QWidget:
        cards = [
            make_figure_card(self._theme, Figure(*fact), is_strong=index == 0)
            for index, fact in enumerate(_facts(sheet))
        ]
        return make_row(*cards)

    # ─── Son évolution ────────────────────────────────────────────────────────

    def _path(self, sheet: PriceSheetItem) -> list[QWidget]:
        """Sa courbe, puis ses gains à côté de ceux d'un fonds Monde."""
        theme = self._theme
        parts: list[QWidget] = []
        names = [(tr("Ce titre"), theme.chart[0])]
        if not sheet.is_world:
            names.append((tr("Fonds Monde"), theme.slate_400))
        note = tr(
            "En {currency}, sans les dividendes versés par ce titre. Le fonds Monde, lui, garde "
            "les siens."
        ).format(currency=tr(CURRENCY_LABELS[sheet.currency]).lower())
        if len(sheet.weeks) > 1:
            card, layout = make_chart_card(theme, tr("Son évolution"), info=note)
            layout.addWidget(make_legend(theme, names))
            layout.addWidget(PriceChart(theme, sheet.weeks, sheet.own_path, sheet.world_path))
            layout.addStretch(1)
            parts.append(card)
        parts.append(self._own_gains(sheet) if sheet.is_world else self._gains(sheet, names))
        cards = [make_row(*parts, stretches=(2, 1) if len(parts) > 1 else ())]
        if sheet.broken_on is not None:
            text = tr(
                "Son cours a fait un saut que rien n'explique le {day} : tout ce qui est avant a "
                "été retiré."
            ).format(day=long_date(sheet.broken_on))
            cards.append(make_paragraph(text, theme.amber_dark, size=12))
        return cards

    def _own_gains(self, sheet: PriceSheetItem) -> QWidget:
        """Les gains du fonds Monde lui-même : il n'a rien à quoi se comparer."""
        card, layout = make_chart_card(self._theme, tr("Ses gains"))
        bars = [
            RankedBar(tr(STRETCH_LABELS[known.weeks]), known.own or 0.0, _change(known.own))
            for known in sheet.stretches
        ]
        layout.addWidget(make_ranked_bars(self._theme, bars, is_signed=True))
        layout.addStretch(1)
        return card

    def _gains(self, sheet: PriceSheetItem, names: Sequence[tuple[str, str]]) -> QWidget:
        """Ses gains à côté de ceux du fonds Monde, pour chaque durée."""
        theme = self._theme
        note = tr("Ses dividendes ne sont pas comptés. Le fonds Monde, lui, garde les siens.")
        card, layout = make_chart_card(theme, tr("Face au fonds Monde"), note=note)
        gains = [gain for known in sheet.stretches for gain in (known.own, known.world)]
        largest = max((abs(gain) for gain in gains if gain is not None), default=0.0)
        for known in sheet.stretches:
            stretch = tr(STRETCH_LABELS[known.weeks])
            layout.addWidget(make_label(stretch, color=theme.slate_600, size=12, bold=True))
            bars = [
                RankedBar(name, gain or 0.0, _change(gain), color=color)
                for (name, color), gain in zip(names, (known.own, known.world), strict=True)
            ]
            # À la même échelle d'une durée à l'autre : une petite barre reste petite.
            layout.addWidget(make_ranked_bars(theme, bars, is_signed=True, largest=largest))
        layout.addStretch(1)
        return card

    # ─── De quoi il dépend ────────────────────────────────────────────────────

    def _exposure(self, sheet: PriceSheetItem) -> QWidget:
        """Le pays et la monnaie en grand, puis ce qu'il faut en comprendre."""
        theme, known = self._theme, sheet.exposure
        card, layout = make_chart_card(theme, tr("De quoi il dépend"))
        if known.place != "unknown":
            row = QHBoxLayout()
            row.setSpacing(18)
            code = known.currency
            money_name = currency_name(code) if code else tr("Plusieurs monnaies")
            if known.is_hedged and not code:
                money_name = tr("Plusieurs, mais protégé")
            for name, value in (
                (tr("Endroit"), tr(PLACE_LABELS[known.place])),
                (tr("Monnaie"), money_name[:1].upper() + money_name[1:]),
            ):
                block = QVBoxLayout()
                block.setSpacing(1)
                block.addWidget(make_label(name, color=theme.slate_500, size=12))
                block.addWidget(make_paragraph(value, theme.slate_900, size=16, bold=True))
                row.addLayout(block, 1)
            layout.addLayout(row)
        for text in _exposure_texts(sheet, self._title.kind == FUND):
            layout.addWidget(make_paragraph(text, theme.slate_700, size=12))
        layout.addStretch(1)
        return card

    # ─── Son risque ───────────────────────────────────────────────────────────

    def _risk(self, sheet: PriceSheetItem) -> QWidget:
        theme, risk = self._theme, sheet.risk
        if risk is None:
            return build_message_card(
                theme,
                tr("Pas assez de recul pour mesurer son risque"),
                tr(
                    "Il faut un an de cours sans trou. Un chiffre calculé sur moins de temps "
                    "serait surtout du hasard."
                ),
            )
        note = tr("Mesuré sur {n} semaines. Le passé ne dit pas ce qui va arriver.")
        card, layout = make_chart_card(theme, tr("Son risque"), note=note.format(n=risk.weeks))
        losses = [
            (tr("Une semaine sur vingt"), risk.bad_week, tr("il a perdu plus que cela")),
            (tr("Ces semaines-là"), risk.awful_week, tr("perte moyenne")),
        ]
        if risk.fall is not None:
            period = tr("du {start} au {end}").format(
                start=long_date(risk.fall.start), end=long_date(risk.fall.end)
            )
            losses.append((tr("Pire baisse"), risk.fall.share, period))
        bars = [
            RankedBar(name, loss, percent(-loss, decimals=1), detail, color=theme.chart[3])
            for name, loss, detail in losses
        ]
        layout.addWidget(make_ranked_bars(theme, bars))
        for text in _risk_texts(sheet):
            layout.addWidget(make_paragraph(text, theme.slate_700, size=12))
        layout.addStretch(1)
        return card

    # ─── À vérifier ───────────────────────────────────────────────────────────

    def _to_check(self, sheet: PriceSheetItem) -> QWidget:
        title = tr("Ce qu'Iris ne sait pas, et où le trouver")
        card, layout = make_chart_card(self._theme, title)
        for text in self._gaps(is_opened=sheet.inside is not None):
            layout.addWidget(make_paragraph(text, self._theme.slate_700, size=12))
        return card

    def _gaps(self, is_opened: bool) -> list[str]:
        if self._title.kind != FUND:
            if self._portfolio.companies.knows(self._title.isin):
                return [
                    tr("Ses ventes, ses bénéfices et ses dettes : clique sur « Voir ses comptes ».")
                ]
            return [
                tr(
                    "Ses ventes, ses bénéfices et ses dettes. Ils sont dans son rapport annuel, "
                    "sur son site. Sans eux, un cours ne dit pas si l'action est chère."
                )
            ]
        fee = self._fee()
        return [
            tr("Ses frais : {fee} par an, déjà retirés de son cours.").format(
                fee=percent(fee, decimals=2)
            )
            if fee is not None
            else tr(
                "Ses frais par an. Ils sont retirés de son cours chaque jour : entre deux ETF qui "
                "suivent la même chose, c'est la première différence à regarder."
            ),
            tr(
                "Sa liste exacte, sa taille et l'écart avec son indice : aucune source gratuite ne "
                "permet de les montrer ici. Ils sont sur le site de la société qui gère le fonds."
            )
            if is_opened
            else tr(
                "Ce qu'il contient : Iris ouvre seulement les fonds qui suivent un grand indice, "
                "sans filtre ni sélection. Sa liste, sa taille et l'écart avec son indice sont sur "
                "le site de la société qui gère le fonds."
            ),
            tr(
                "Ses frais et ce qu'il suit sont aussi dans son « document d'informations clés », "
                "trois pages que ton courtier doit te donner avant l'achat."
            ),
        ]

    def _fee(self) -> float | None:
        """Frais, connus seulement pour les produits suivis dans les tendances."""
        book = self._portfolio.trends
        return next(
            (
                product.fee
                for trend in (book.trends if book else ())
                for product in trend.products
                if product.isin == self._title.isin
            ),
            None,
        )

    def _small_print(self, sheet: PriceSheetItem) -> QWidget:
        texts = [
            tr(
                "Dernier cours connu : {day}, converti par Iris au taux officiel. Évolutions d'un "
                "vendredi à l'autre. Ceci n'est pas un conseil."
            ).format(day=long_date(sheet.price_day)),
            *_month_text(sheet.weeks),
            *self._portfolio.price_sheets.notices,
        ]
        return make_paragraph("\n".join(texts), self._theme.slate_500, size=10)


def _month_text(weeks: Sequence[date]) -> list[str]:
    """Les vendredis entre lesquels « un mois » est mesuré, rien si le titre est trop récent."""
    if len(weeks) <= _MONTH:
        return []
    text = tr("« Un mois » va du {start} au {end}.")
    return [text.format(start=long_date(weeks[-1 - _MONTH]), end=long_date(weeks[-1]))]


def _change(value: float | None) -> str:
    return _DASH if value is None else percent(value, signed=True, decimals=1)


def _facts(sheet: PriceSheetItem) -> list[tuple[str, str, str]]:
    """Les quatre chiffres à voir d'abord : un titre, une valeur, une précision."""
    year = next(known for known in sheet.stretches if known.weeks == _YEAR)
    day = tr("le {day}").format(day=long_date(sheet.price_day))
    facts = [
        (tr("Dernier cours"), money(sheet.price, sheet.currency), day),
        (
            tr("Sur un an"),
            _change(year.own),
            tr("trop récent")
            if year.own is None
            else tr("fonds Monde : {change}").format(change=_change(year.world)),
        ),
    ]
    if sheet.shake is not None:
        facts.append(
            (
                tr("Mouvements"),
                tr("{n} fois").format(n=number(sheet.shake, 1)),
                tr("ceux du fonds Monde"),
            )
        )
    if sheet.risk is not None and sheet.risk.fall is not None:
        fall = sheet.risk.fall
        note = tr("rattrapée depuis") if fall.recovered_on else tr("pas encore rattrapée")
        facts.append((tr("Pire baisse"), percent(-fall.share, decimals=1), note))
    return facts


def _exposure_texts(sheet: PriceSheetItem, is_fund: bool) -> list[str]:
    """L'endroit, la monnaie, et le piège de la devise d'achat."""
    known = sheet.exposure
    if known.place == "unknown":
        return [
            tr(
                "Son nom ne dit pas clairement ce qu'il contient, ni de quelles monnaies il "
                "dépend. Iris préfère ne pas deviner."
            )
            if is_fund
            else tr(
                "Cette société est enregistrée dans un pays qui n'est pas forcément celui de son "
                "activité. Iris préfère ne pas deviner de quelle monnaie elle dépend."
            )
        ]
    texts = []
    code = known.currency
    name = currency_name(code) if code else ""
    if known.is_hedged:
        texts.append(
            tr(
                "Il est protégé contre les mouvements des monnaies : il suit ce qu'il contient, "
                "presque comme si tout était en {currency}. Cette protection a un coût."
            ).format(currency=name or tr("une seule monnaie"))
        )
        if sheet.peers is not None and sheet.peers.own.likeness == HIDDEN_HEDGE:
            texts.append(tr("Son nom ne le dit pas : Iris l'a vu dans ses cours."))
    elif code is None:
        texts.append(
            tr(
                "Il dépend de plusieurs monnaies, même s'il s'achète en euros. Si elles baissent, "
                "il baisse aussi."
            )
        )
    elif code != sheet.currency:
        texts.append(
            tr(
                "Il dépend de cette monnaie même s'il s'achète en euros : si elle perd 10 % et que "
                "rien d'autre ne bouge, il perd 10 % aussi."
            )
        )
    else:
        texts.append(tr("C'est la monnaie que tu as choisie."))
    if is_fund:
        if sheet.inside is None:
            texts.append(tr("D'après le nom du fonds : Iris ne connaît pas son contenu."))
    elif code is not None:
        texts.append(
            tr(
                "D'après son pays. Une grande société vend dans le monde entier : elle dépend donc "
                "aussi d'autres monnaies."
            )
        )
    return texts


def _risk_texts(sheet: PriceSheetItem) -> list[str]:
    risk = sheet.risk
    if risk is None:
        return []
    texts = []
    if sheet.is_world:
        texts.append(tr("C'est le fonds Monde auquel Iris compare tout le reste."))
        return texts
    share, beta = percent(risk.world_share), number(risk.beta, 1)
    if risk.world_share >= _ALMOST_THE_SAME:
        text = tr(
            "Il bouge presque toujours avec le fonds Monde ({share} de ses mouvements) : détenir "
            "les deux n'étale pas le risque."
        )
    elif risk.world_share >= _LOOSE:
        text = tr(
            "{share} de ses mouvements suivent la bourse mondiale. Quand elle a bougé de 1 %, il a "
            "bougé de {beta} % en moyenne."
        )
    else:
        text = tr(
            "Il ne suit presque pas la bourse mondiale : {share} de ses mouvements seulement. Il "
            "peut donc baisser quand elle monte, et l'inverse."
        )
    texts.append(text.format(share=share, beta=beta))
    if risk.reward is not None:
        reward = risk.reward
        text = (
            tr(
                "Rendement comparé au risque (ratio de Sharpe) : {own}, contre {world} pour le "
                "fonds Monde. Cet écart peut n'être que du hasard."
            )
            if not reward.is_clear
            else tr(
                "Rendement comparé au risque (ratio de Sharpe) : {own}, contre {world} pour le "
                "fonds Monde. L'écart est net sur cette période."
            )
        )
        texts.append(text.format(own=number(reward.value, 2), world=number(reward.world, 2)))
    return texts
