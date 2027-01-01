"""Tests de la page « Sociétés à étudier », de sa tuile et de son annonce sur l'Accueil."""

from __future__ import annotations

import ast
import inspect
import re
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.economy import EconomyBook
from modules.portfolio.entities.idea import (
    Argument,
    ChangeRange,
    CompanyEvent,
    Doubt,
    EventKind,
    Idea,
    IdeaBook,
    Market,
    Obstacle,
    Region,
    SalesForecast,
    SearchSteps,
    Theme,
)
from modules.portfolio.portfolio import Portfolio
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.company_texts import COMPANY_TEXTS
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import ideas_page
from shared.launcher.charts import Bar
from shared.launcher.country_names import country_name
from shared.launcher.home_window import (
    MARKET_DATA_TITLE,
    SCREEN_HOME,
    SCREEN_PORTFOLIO_DETAIL,
    HomeWindow,
)
from shared.launcher.ideas_page import (
    CURRENCY_LABELS,
    DISCLAIMER,
    DOUBT_TEXTS,
    OBSTACLE_LABELS,
    REGION_LABELS,
    THEME_LABELS,
    IdeasPage,
    arguments_against,
    bets_text,
    build_new_ideas_card,
    doubt_text,
    forecast_text,
    ideas_tile,
    percent,
    record_text,
    short_money,
)
from shared.launcher.module_catalog import PORTFOLIO_KEY
from shared.launcher.portfolio_screen import PortfolioScreen
from shared.launcher.widgets import ToggleSwitch
from shared.ui_theme.theme import THEMES, theme_manager
from tests._economy import economy_book
from tests._ideas import (
    FILING,
    FRENCH_DOCUMENT,
    LAST_DAY,
    book,
    edition,
    foreign_idea,
    idea,
    proven_idea,
    tracked,
)
from tests._portfolio import pick, shown_button, shown_text, started_portfolio, told_text
from tests._statements import TODAY

Make = Callable[..., Portfolio]
_MARKET_TEXTS = (
    ideas_page.MARKET_TITLES,
    ideas_page.SALES_TEXTS,
    ideas_page.PERIOD_NAMES,
    ideas_page.PROOF_TEXTS,
    ideas_page.COVERAGE_TEXTS,
)


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec les idées demandées déjà reçues."""
    del qt_app
    made: list[Portfolio] = []

    def _make(
        *,
        today: date = TODAY,
        received: bool = True,
        in_dollars: IdeaBook | None = None,
        stopped_on: date | None = None,
        economy: EconomyBook | None = None,
        **changes: object,
    ) -> Portfolio:
        files = edition(
            tmp_path / f"robot{len(made)}",
            book(**changes),
            in_dollars=in_dollars,
            stopped_on=stopped_on,
            economy=economy,
        )

        folder = tmp_path / f"pc{len(made)}"
        module = started_portfolio(folder, files if received else None, today)
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _buttons(widget: QWidget) -> set[str]:
    """Textes des boutons affichés."""
    return {b.text() for b in widget.findChildren(QPushButton) if b.isVisibleTo(widget)}


def _page(module: Portfolio, *, is_open: bool = True) -> PortfolioScreen:
    """L'onglet « Sociétés à étudier », dans la fenêtre, avec sa liste ouverte s'il y en a une."""
    screen = PortfolioScreen(theme_manager.current, module, lambda: None)
    shown_button(screen, "Sociétés à étudier").click()
    if is_open and "Voir la liste" in _buttons(screen):
        shown_button(screen, "Voir la liste").click()
    # Ce que fait l'application au tour de boucle suivant : ce qui a été remplacé disparaît.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return screen


class TestThePastFirst:
    """Ce tri a perdu sur le passé : cela se lit en grand, et la liste attend un clic."""

    def test_the_list_opens_only_after_a_click(self, make: Make) -> None:
        ideas = (idea("1", name="First Inc."), idea("2", name="Other Inc."))
        module = make(ideas=ideas, bets=1.2)
        page = _page(module, is_open=False)
        said = shown_text(page)
        assert "2 sociétés à étudier\nLeurs ventes montent fort" in said
        for hidden in ("First Inc.", "Other Inc.", "De 100,00 €", "l'équivalent de"):
            assert hidden not in said, hidden
        assert "Filtrer" not in _buttons(page)
        # Ce qui aide à juger le tri, lui, n'attend pas de clic.
        for told in ("Les limites de ce tri", "Ce que les sociétés trouvées sont devenues"):
            assert told in said, told
        shown_button(page, "Voir la liste").click()
        said = shown_text(page)
        assert "First Inc." in said and "Other Inc." in said
        assert "Filtrer" in _buttons(page) and "Voir la liste" not in _buttons(page)
        module.changed.emit()
        assert "First Inc." in shown_text(page)

    def test_a_single_company_is_written_in_the_singular(self, make: Make) -> None:
        assert "1 société à étudier\n" in shown_text(_page(make(), is_open=False))

    def test_the_share_that_made_money_is_the_first_thing_read(self, make: Make) -> None:
        page = _page(make())
        said = shown_text(page)
        in_order = (
            "46 %\ndes sociétés trouvées par ce tri ont gagné de l'argent en un an",
            "55 %\ndes sociétés prises au hasard en ont gagné",
            "vient des dates d'achat, et la chance peut expliquer le reste.",
            "35 / 104\nont fait mieux que ce fonds en un an",
            "−16 points",
            "1 sur 5",
            "Ce sont des sociétés à étudier, pas de bonnes affaires.",
            "Leurs ventes montent fort",
            "Company Inc.",
        )
        places = [said.index(text) for text in in_order]
        assert places == sorted(places)
        assert ideas_page.PAST_WARNING in told_text(page)
        found, at_random = (bar._share for bar in page.findChildren(Bar)[:2])
        assert (round(found, 2), at_random) == (0.46, 0.55)

    def test_a_closed_list_says_that_a_filter_is_on(self, make: Make) -> None:
        """Sinon « 1 société » se lirait comme tout ce que le tri a trouvé."""
        module = make(ideas=(idea("1"), proven_idea("2")))
        filtered = "Ton filtre est actif"
        said = shown_text(_page(module, is_open=False))
        assert "2 sociétés à étudier" in said and filtered not in said
        module.choose_region("united_states", True)
        said = shown_text(_page(module, is_open=False))
        assert "1 société à étudier" in said and filtered in said

    def test_a_closed_list_says_it_is_in_euros(self, make: Make) -> None:
        page = _page(make(), is_open=False)
        pick(page, "Devise", "Yen")
        assert "Voici la liste en euros." in shown_text(page)

    def test_a_company_is_new_until_it_has_been_shown(
        self, make: Make, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        module, seen = make(), []
        monkeypatch.setattr(module, "mark_seen", lambda: seen.append(True))
        page = IdeasPage(theme_manager.current, module, on_company=print)
        assert not seen
        shown_button(page, "Voir la liste").click()
        assert seen

    def test_with_no_company_the_reason_and_the_choices_need_no_click(self, make: Make) -> None:
        page = _page(make(ideas=()), is_open=False)
        said = shown_text(page)
        assert "Filtrer" in _buttons(page) and "Voir la liste" not in _buttons(page)
        assert said.index("46 %") < said.index("Rien à étudier cette semaine")

    def test_changing_a_choice_that_left_nothing_does_not_close_the_list(self, make: Make) -> None:
        module = make()
        module.choose_theme("health", True)
        page = _page(module, is_open=False)
        assert "Aucune société dans tes choix en ce moment." in shown_text(page)
        shown_button(page, "Filtrer (1)").click()
        shown_button(page, "Santé").click()
        assert "De 100,00 €" in shown_text(page) and "Tes thèmes" in shown_text(page)

    def test_the_big_figures_say_the_same_as_the_warning(self) -> None:
        """Ils sont écrits à deux endroits : en changer un seul tromperait."""
        warning = ideas_page.PAST_WARNING
        won, found = ideas_page._PAST_WON, ideas_page._PAST_FOUND
        assert f"Sur les {found} sociétés américaines trouvées, {won} ont gagné" in warning
        assert f"soit {percent(won / found)}" in warning.replace("46 %", percent(0.46))
        assert f"{ideas_page._PAST_WON_AT_RANDOM * 100:.0f} %" in warning
        assert f"{ideas_page._PAST_AHEAD} seulement ont fait mieux" in warning
        (lead, margin), (half, lost) = ideas_page.PAST_FIGURES
        assert lead == "−16 points" and "16 points de moins" in warning
        assert "de 5 à 26" in margin and "de 5 à 26" in warning
        assert half == "1 sur 5" and f"une sur cinq {lost}" in warning

    def test_the_figures_are_the_same_in_english(self) -> None:
        for text in (
            ideas_page.PAST_WARNING,
            *(t for pair in ideas_page.PAST_FIGURES for t in pair),
        ):
            english = re.sub("month by month|one in five", "", _EN_TRANSLATIONS[text])
            assert re.findall(r"\d+", english) == re.findall(r"\d+", text), text


class TestIdeaCard:
    """Une idée n'est jamais montrée sans ce qui la contredit, ses dates et ses sources."""

    def test_everything_needed_to_judge_it_is_on_its_card(self, make: Make) -> None:
        said = shown_text(_page(make()))
        for text in (
            DISCLAIMER,
            "Company Inc.",
            "Est-ce que ça vend ?\n+60 %\nde ventes sur un an\nTrimestre d'avant\n+50 %\n"
            "Dernier trimestre\n+60 %\nSa prévision\ninconnu\n"
            "160 M USD au trimestre fini le 30 septembre 2026",
            "Est-ce que ça rapporte ?\n20,0 %\nde marge opérationnelle\nUn an plus tôt\n18,0 %\n"
            "Dernier trimestre\n20,0 %\nMarge nette : inconnue\nArgent libre : inconnu\n",
            "Combien ça coûte ?\ninconnu\nde croissance supposée pendant dix ans\n"
            "Iris n'a pas de quoi faire ce calcul avec certitude.\nQu'a fait l'action ?",
            "Qu'a fait l'action ?\n−40 %\ndepuis le 30 septembre 2026\nCette action\n−40 %\n"
            "Ses voisines\ninconnu\nToutes les sociétés\ninconnu\nL'action sur un an : +20 %\n"
            "De 100,00 € à 60,00 €, le 24 décembre 2026",
            "Environ 5 000 € échangés par jour en Europe",
            "Les arguments contre",
            "Toutes les sociétés du même métier baissent",
            "La raison ne vient peut-être pas d'elle. Iris n'a pas lu ses autres déclarations "
            "officielles, ni trouvé l'évolution de ses commandes sur un an. Il n'a pas pu la "
            "comparer aux actions qui bougent comme elle.",
            "moins de 30 % au prochain trimestre. Comptes attendus vers le 4 février 2027, au plus "
            "tard le 30 mars 2027 environ.",
            "D'après ses comptes du 5 novembre 2026 et son annonce du 4 novembre 2026.",
            "Market data by Sparcero",
            "© 2026 Euronext N.V.",
        ):
            assert text in said, text
        assert "Commandes" not in said and "Sa direction" not in said

    def test_four_questions_always_in_the_same_order(self, make: Make) -> None:
        """L'exemple du plan : ce qu'elle vend, ce qu'elle rapporte, son prix, son action."""
        found = idea(
            growth=0.29,
            growth_before=0.27,
            margin=0.128,
            margin_before=0.029,
            net_margin=0.084,
            free_cash_flow=104e6,
            cash_yield=0.017,
            needed_growth=0.209,
            actual_growth=0.085,
            actual_years=5,
            forecast=SalesForecast(278e6, 288e6, 229e6),
            market_change=-0.034,
        )
        module = make(ideas=(found,), economy=economy_book())
        page = _page(module)
        said = shown_text(page)
        parts = (
            "Sa prévision\n+21 à +26 %\n",
            "Marge nette : 8,4 %\nArgent libre : 104 M USD par an\n",
            "Combien ça coûte ?\n21 % par an\nde croissance supposée pendant dix ans\n"
            "Supposé par son prix\n21 %\nRéalisé par an sur cinq ans\n8 %\n",
            "Argent libre : 1,7 % du prix. Prêter dix ans à l'État américain rapporte 5,0 %.",
            "Toutes les sociétés\n−3 %\n",
            "Des ventes sous 278 M USD (+21 %) au prochain trimestre, le bas de sa propre "
            "prévision. Comptes attendus",
        )
        places = [said.find(text) for text in parts]
        assert -1 not in places and places == sorted(places), places
        # Le taux de l'État vient d'une autre source : ses mentions vont avec lui.
        assert all(notice in said for notice in module.economy_notices)
        assert "9 % par an à ce prix" in told_text(page)

    def test_a_threshold_is_not_rounded_away(self, make: Make) -> None:
        """À 1,43 milliard de ventes, « sous 1,4 » dirait le contraire du bilan."""
        found = idea(revenue=1_479e6, forecast=SalesForecast(1_450e6, 1_530e6, 1_033e6))
        said = shown_text(_page(make(ideas=(found,))))
        assert "Des ventes sous 1,45 Md USD (+40 %)" in said
        assert "1,48 Md USD au trimestre fini" in said

    def test_a_price_that_assumes_a_fall_is_not_a_bargain(self, make: Make) -> None:
        cheap = idea(needed_growth=-0.22, actual_growth=0.14, actual_years=5)
        said = shown_text(_page(make(ideas=(cheap,))))
        assert "−22 % par an" in said
        assert "Son prix suppose que ce qu'elle gagne va baisser" in said
        assert "Argent libre face au prix : inconnu" in said
        dear = replace(cheap, needed_growth=0.22)
        assert "va baisser" not in shown_text(_page(make(ideas=(dear,))))

    def test_what_makes_the_assumed_growth_doubtful_is_said(self, make: Make) -> None:
        """Les mêmes réserves que dans la fiche de la société, sans avoir à l'ouvrir."""
        falling = "Son prix suppose que ce qu'elle gagne va baisser"
        unusual = idea(needed_growth=-0.02, cash_yield=0.2, unusual_cash=2.81)
        said = shown_text(_page(make(ideas=(unusual,))))
        assert "sa part d'argent libre vaut 2,8 fois son habitude cette année" in said
        assert falling not in said
        from_profit = idea(needed_growth=0.02, is_from_profit=True)
        said = shown_text(_page(make(ideas=(from_profit,))))
        assert "Calculé sur ses bénéfices, faute d'argent libre connu." in said
        plain = shown_text(_page(make(ideas=(idea(needed_growth=-0.004, cash_yield=0.1),))))
        assert "son habitude cette année" not in plain and "Calculé sur" not in plain
        # Un « 0 % » à l'écran n'est pas une baisse.
        assert falling not in plain

    def test_two_growths_that_round_alike_are_told_apart(self) -> None:
        price = Argument(Doubt.DEMANDING_PRICE, 0.093)
        found = idea(needed_growth=0.093, actual_growth=0.088, actual_years=5, arguments=(price,))
        said = doubt_text(found, price).replace(" ", " ")
        assert "9,3 %" in said and "8,8 %" in said
        still = doubt_text(idea(), Argument(Doubt.STILL_HIGH, 0.004)).replace(" ", " ")
        assert "+0,4 %" in still

    def test_a_forecast_is_drawn_up_to_its_top(self, make: Make) -> None:
        found = idea(growth=0.5, growth_before=0.2, forecast=SalesForecast(140, 160, 100))
        page = _page(make(ideas=(found,)))
        assert [round(bar._share, 2) for bar in page.findChildren(Bar)][2:5] == [0.33, 0.83, 1.0]

    def test_a_year_that_is_not_the_latest_says_its_date(self, make: Make) -> None:
        """S'il manque un trimestre, le calcul part du dernier exercice : neuf mois d'écart."""
        known = idea(free_cash_flow=8_552e6, cash_yield=0.036, needed_growth=0.1)
        late = replace(known, twelve_months_end=date(2026, 1, 30))
        said = shown_text(_page(make(ideas=(late,))))
        assert "Argent libre : 8,6 Md USD par an, au 30 janvier 2026" in said
        assert "D'après ses comptes au 30 janvier 2026, les derniers d'une année entière." in said
        current = replace(known, twelve_months_end=known.period_end)
        assert "une année entière" not in shown_text(_page(make(ideas=(current,))))

    def test_four_arguments_at_most_the_strongest_first(self, make: Make) -> None:
        doubts = (Doubt.REBOUND, Doubt.UNPAID_SALES, Doubt.PILING_STOCKS, Doubt.HEAVY_DEBT)
        arguments = (*(Argument(doubt, 0.3) for doubt in doubts), Argument(Doubt.UNKNOWN_CAUSE))
        said = shown_text(_page(make(ideas=(idea(arguments=arguments),))))
        assert "Sa dette est lourde" in said
        assert "Iris n'a pas trouvé la raison" not in said

    @pytest.mark.parametrize("cause", [Doubt.UNKNOWN_CAUSE, Doubt.UNREAD_NEWS])
    def test_a_falling_business_and_no_reason_found_are_one_argument(self, cause: Doubt) -> None:
        told = idea(
            arguments=(
                Argument(Doubt.UNPAID_SALES, 0.8),
                Argument(Doubt.PILING_STOCKS, 0.6),
                Argument(Doubt.WHOLE_SECTOR, -0.3),
                Argument(cause),
                Argument(Doubt.PAID_IN_SHARES, 0.37),
                Argument(Doubt.STILL_HIGH, 0.23),
            )
        )
        said = arguments_against(told)
        assert len(said) == 4
        assert "du même métier" in said[2]
        assert ("autres déclarations" in said[2]) is (cause is Doubt.UNKNOWN_CAUSE)
        assert ("Iris n'a lu aucune" in said[2]) is (cause is Doubt.UNREAD_NEWS)
        assert "37" in said[3]

    def test_a_fall_shared_with_its_neighbours(self, make: Make) -> None:
        shared = idea(
            price=44.0,
            neighbours=ChangeRange(-0.53, -0.51),
            market_change=-0.03,
            arguments=(Argument(Doubt.NEIGHBOURS_FELL, -0.51), Argument(Doubt.UNKNOWN_CAUSE)),
        )
        page = _page(make(ideas=(shared,)))
        said = shown_text(page)
        assert "Cette action\n−56 %\nSes voisines\n−53 à −51 %\nToutes les sociétés\n−3 %" in said
        # La barre s'arrête entre les deux bouts : 52 sur 56.
        drawn = [round(bar._share, 2) for bar in page.findChildren(Bar)]
        together = [drawn[rank : rank + 3] for rank in range(len(drawn))]
        assert [1.0, round(52 / 56, 2), round(3 / 56, 2)] in together
        (only,) = arguments_against(shared)
        assert only.replace("\u202f", " ") == (
            "Les actions qui bougeaient comme la sienne ont chuté aussi : la moitié ont perdu au "
            "moins 51 %. La raison ne vient peut-être pas d'elle. Iris n'a pas lu ses autres "
            "déclarations officielles, ni trouvé l'évolution de ses commandes sur un an."
        )

    @pytest.mark.parametrize("cause", [Doubt.UNKNOWN_CAUSE, Doubt.UNREAD_NEWS])
    @pytest.mark.parametrize("least", [-0.28, 0.02])
    def test_a_fall_of_its_own_probably_has_a_reason(self, cause: Doubt, least: float) -> None:
        """« La raison ne vient peut-être pas d'elle » dirait alors le contraire."""
        alone = idea(price=51.0, neighbours=ChangeRange(least - 0.02, least), backlog_growth=0.9)
        others = (Argument(Doubt.NEIGHBOURS_FELL, least),) if least < 0 else ()
        alone = replace(alone, arguments=(*others, Argument(cause, -0.27)))
        (only,) = arguments_against(alone)
        assert (
            "Elle a chuté bien plus que ses voisines, et finit au moins 27 % plus bas : il y a "
            "sans doute une raison qu'Iris n'a pas lue."
        ) in only.replace("\u202f", " ")
        assert "ne vient peut-être pas d'elle" not in only
        assert "Iris n'a pas trouvé" not in only and "ses commandes" not in only
        assert ("la moitié ont perdu au moins 28" in only) is bool(others)
        assert ("autres déclarations" in only) is (cause is Doubt.UNKNOWN_CAUSE)

    def test_nothing_is_concluded_when_the_measures_disagree(self) -> None:
        """À -50 %, ses voisines à -30 ou à -50 % : une chute à part, ou la même ?"""
        torn = idea(
            price=50.0,
            neighbours=ChangeRange(-0.5, -0.3),
            arguments=(Argument(Doubt.NEIGHBOURS_FELL, -0.3), Argument(Doubt.UNKNOWN_CAUSE)),
        )
        (only,) = arguments_against(torn)
        assert "ne vient peut-être pas d'elle" not in only
        assert "bien plus que ses voisines" not in only

    def test_what_could_not_be_checked_is_named(self) -> None:
        alone = (Argument(Doubt.UNKNOWN_CAUSE),)
        base = "Iris n'a pas trouvé la raison de la chute dans ses comptes, ni dans son annonce. "
        unread = "Iris n'a pas lu ses autres déclarations officielles"
        known = ChangeRange(-0.1, -0.1)
        assert arguments_against(idea(arguments=alone, neighbours=known, backlog_growth=0.2)) == [
            f"{base}{unread}."
        ]
        assert arguments_against(idea(arguments=alone)) == [
            f"{base}{unread}, ni trouvé l'évolution de ses commandes sur un an. Il n'a pas pu la "
            "comparer aux actions qui bougent comme elle."
        ]

    def test_what_it_declared_during_its_fall(self, make: Make) -> None:
        other = FILING.replace("000001-index", "000002-index")
        found = idea(
            events=(
                CompanyEvent(EventKind.LEADERSHIP, date(2026, 12, 18), other),
                CompanyEvent(EventKind.RESTRUCTURING, date(2026, 11, 20), FILING),
                CompanyEvent(EventKind.IMPAIRMENT, date(2026, 11, 20), FILING),
            ),
            arguments=(Argument(Doubt.DECLARED_EVENT), Argument(Doubt.UNKNOWN_CAUSE)),
        )
        page = _page(make(ideas=(found,)))
        said = shown_text(page)
        for text in (
            "Depuis son plus haut, elle a déclaré officiellement : une restructuration (20 "
            "novembre 2026), une perte de valeur de ce qu'elle possède (20 novembre 2026). La "
            "raison de la chute est peut-être là.",
            "Iris n'a lu que le titre de ses autres déclarations officielles, et n'a pas trouvé "
            "l'évolution de ses commandes sur un an.",
            "Un départ, une arrivée ou une prime parmi ses dirigeants (déclaration du 18 décembre "
            "2026).",
            # Deux évènements d'une même déclaration n'ont qu'un lien.
            "Ses autres déclarations : 18 décembre 2026, 20 novembre 2026.",
        ):
            assert text in said, text
        links = [label.text() for label in page.findChildren(QLabel) if other in label.text()]
        assert len(links) == 1 and FILING in links[0]

    @pytest.mark.parametrize("events", [None, ()])
    def test_nothing_declared_is_not_the_same_as_not_read(
        self, make: Make, events: tuple[CompanyEvent, ...] | None
    ) -> None:
        (only,) = arguments_against(
            idea(arguments=(Argument(Doubt.UNKNOWN_CAUSE),), events=events, backlog_growth=0.2)
        )
        assert ("n'a pas lu ses autres" in only) is (events is None)
        assert ("n'a lu que le titre de ses autres" in only) is (events is not None)
        said = shown_text(_page(make(ideas=(idea(events=events),))))
        assert "Ses autres déclarations" not in said and "parmi ses dirigeants" not in said

    def test_the_bars_of_the_four_questions_stay_side_by_side(self, make: Make) -> None:
        """Une ligne de plus au-dessus d'un seul dessin le décalerait des autres."""
        page = _page(make(ideas=(idea(needed_growth=0.2, actual_growth=0.1, actual_years=5),)))
        for label in page.findChildren(QLabel):
            # Sans police installée, un texte n'a aucune hauteur, et rien ne pourrait se décaler.
            label.setMinimumHeight(20)
        # Assez haute pour ne rien tasser, assez large pour que chaque ligne reste seule.
        page.resize(2_200, 4_000)
        page.grab()
        tops = [
            label.mapTo(page, QPoint()).y()
            for label in page.findChildren(QLabel)
            if label.text()
            in ("Trimestre d'avant", "Un an plus tôt", "Supposé par son prix", "Cette action")
        ]
        assert len(tops) == 4 and len(set(tops)) == 1

    def test_what_is_not_known_is_said_not_guessed(self, make: Make) -> None:
        unknown = idea(year_change=None, next_accounts_expected=None)
        said = shown_text(_page(make(ideas=(unknown,))))
        assert "L'action sur un an : inconnu" in said
        assert "Ces comptes-là doivent sortir avant le 30 mars 2027 environ." in said
        assert "attendus vers" not in said

    def test_the_official_documents_are_one_click_away(self, make: Make) -> None:
        announcement = FILING.replace("0001-index", "0002-index")
        page = _page(make(ideas=(idea(announcement_source=announcement),)))
        (sources,) = (label for label in page.findChildren(QLabel) if FILING in label.text())
        assert sources.openExternalLinks()
        assert f'href="{FILING}"' in sources.text()
        assert f'href="{announcement}"' in sources.text()

    def test_the_strongest_argument_against_comes_first(self, make: Make) -> None:
        arguments = (Argument(Doubt.UNPAID_SALES, 1.47), Argument(Doubt.UNKNOWN_CAUSE))
        said = shown_text(_page(make(ideas=(idea(arguments=arguments),))))
        assert "monte plus vite que ses ventes : +147 % sur un an" in said
        assert said.index("Ce que ses clients") < said.index("Iris n'a pas trouvé la raison")

    def test_orders_and_forecast_are_shown_when_known(self, make: Make) -> None:
        said = shown_text(_page(make(ideas=(idea(backlog_growth=0.572, guidance_raised=True),))))
        assert "Commandes à livrer : +57 % sur un an." in said
        assert "Sa direction dit avoir relevé ses prévisions." in said

    def test_large_sales_are_readable(self, make: Make) -> None:
        assert "54,9 Md USD" in shown_text(_page(make(ideas=(idea(revenue=54_937e6),))))

    def test_ideas_that_move_together_are_said_to_be_one_bet(self, make: Make) -> None:
        others = tuple(idea(str(n), ticker=f"T{n}", moves_with=("1",)) for n in range(2, 8))
        first = idea(moves_with=tuple(other.company for other in others))
        said = shown_text(_page(make(ideas=(first, *others))))
        assert "Même pari que T2, T3, T4, T5 et 2 autres : " in said
        said = shown_text(_page(make(ideas=(first, *others[:5]))))
        assert "Même pari que T2, T3, T4, T5, T6 : " in said
        said = shown_text(_page(make(ideas=(idea(moves_with=("2",)), others[0]))))
        assert "Même pari que T2 : " in said

    def test_neighbours_with_a_number_for_ticker_are_named(self, make: Make) -> None:
        """À Tokyo ou à Hong Kong, le code en bourse est un nombre."""
        close = proven_idea("2", ticker="6758", name="SONY GROUP", moves_with=("1",))
        said = shown_text(_page(make(ideas=(idea(moves_with=("2",)), close))))
        assert "Même pari que SONY GROUP : " in said

    def test_a_name_cannot_change_the_page(self, make: Make) -> None:
        """Le nom vient d'un fichier téléchargé : il s'affiche tel quel, sans mise en forme."""
        page = _page(make(ideas=(idea(name="<b>COMPANY,\xa0  INC.</b>"),)))
        assert any(label.text() == "<b>COMPANY, INC.</b>" for label in page.findChildren(QLabel))


class TestWholeList:
    """Ce qui est vrai de toutes ces sociétés se lit en haut de la page."""

    _EIGHT = tuple(idea(str(n), ticker=f"T{n}") for n in range(8))
    _SAME_BET = "8 sociétés, mais l'équivalent de 1,6 pari : elles montent et baissent ensemble."

    @pytest.mark.parametrize(("count", "who"), [(8, "Toutes vendent"), (1, "Elle vend")])
    def test_what_fell_is_the_price_people_accept_to_pay(
        self, make: Make, count: int, who: str
    ) -> None:
        text = (
            f"{who} plus sans marge en nette baisse. Ce qui a chuté, c'est le prix que les "
            "acheteurs acceptent de payer."
        )
        said = shown_text(_page(make(ideas=self._EIGHT[:count])))
        assert said.index(text) < said.index("Company Inc.")

    def test_nothing_is_said_of_companies_not_shown(self, make: Make) -> None:
        old, stopped = {"today": LAST_DAY + timedelta(30)}, {"stopped_on": LAST_DAY}
        for changes in ({"ideas": ()}, old, stopped):
            said = shown_text(_page(make(**({"ideas": self._EIGHT, "bets": 1.6} | changes))))
            assert "sans marge en nette baisse" not in said and "l'équivalent de" not in said
        assert make(received=False).bets is None

    def test_companies_that_move_together_are_not_as_many_bets(self, make: Make) -> None:
        # Sans argument précis contre elle, la neuvième est suivie, mais pas montrée.
        followed = idea("9", arguments=(Argument(Doubt.UNKNOWN_CAUSE),))
        said = shown_text(_page(make(ideas=(*self._EIGHT, followed), bets=1.6)))
        assert said.index(self._SAME_BET) < said.index("Company Inc.")
        assert "l'équivalent de" not in shown_text(_page(make(ideas=self._EIGHT)))

    def test_a_filter_that_removes_a_company_hides_the_bets(self, make: Make) -> None:
        """Le nombre vaut pour toute la liste. Une société de moins, et il est inconnu."""
        page = _page(make(ideas=(*self._EIGHT[1:], proven_idea("9")), bets=1.6))
        shown_button(page, "Filtrer").click()
        for choice in ("Électronique", "États-Unis", "Reste de l'Europe"):
            assert self._SAME_BET in shown_text(page)
            shown_button(page, choice).click()
            assert "60,00 €" in shown_text(page) and "l'équivalent de" not in shown_text(page)
            shown_button(page, choice).click()

    def test_a_filter_that_removes_nothing_keeps_the_warning(self, make: Make) -> None:
        page = _page(make(ideas=self._EIGHT, bets=1.6))
        shown_button(page, "Filtrer").click()
        for choice in ("Électronique", "États-Unis"):
            shown_button(page, choice).click()
            assert self._SAME_BET in shown_text(page)

    def test_a_list_this_iris_cannot_show_whole_hides_the_bets(self, make: Make) -> None:
        """Un robot plus récent compte des sociétés dont cet Iris ne connaît pas l'argument."""
        newer = Argument(Doubt.NEEDS_UPDATE)
        only = idea("9", arguments=(newer,))
        assert make(ideas=(*self._EIGHT, only), bets=1.6).bets is None
        # Un autre argument suffit à la montrer : les deux listes sont alors les mêmes.
        both = replace(only, arguments=(newer, *idea().arguments))
        assert make(ideas=(*self._EIGHT, both), bets=1.6).bets == 1.6

    @pytest.mark.parametrize(
        ("bets", "color"),
        [(1.9, "red"), (2.0, "amber_dark"), (2.9, "amber_dark"), (3.0, "green_dark")],
    )
    def test_the_colour_is_the_one_of_the_risk_of_a_portfolio(
        self, make: Make, bets: float, color: str
    ) -> None:
        page = _page(make(ideas=self._EIGHT, bets=bets))
        (label,) = (
            label for label in page.findChildren(QLabel) if label.text() == bets_text(8, bets)
        )
        assert getattr(theme_manager.current, color) in label.styleSheet()

    @pytest.mark.parametrize(
        ("count", "bets", "expected"),
        [
            (8, 2.0, "8 sociétés, mais l'équivalent de 2,0 paris : elles montent et baissent"),
            (3, 1.9, "3 sociétés, mais l'équivalent de 1,9 pari : elles montent et baissent"),
            (2, 1.4, "2 sociétés, mais l'équivalent de 1,4 pari : elles montent et baissent"),
            # Dire que des sociétés sans lien, ou presque, bougent ensemble serait faux.
            (2, 1.5, "2 sociétés, l'équivalent de 1,5 pari."),
            (8, 3.0, "8 sociétés, l'équivalent de 3,0 paris."),
        ],
    )
    def test_the_sentence_is_true_whatever_the_figure(
        self, count: int, bets: float, expected: str
    ) -> None:
        assert bets_text(count, bets).startswith(expected)


class TestIdeaFromAbroad:
    """Moins de choses sont connues : la page le dit, au lieu de le cacher."""

    def test_what_is_different(self, make: Make) -> None:
        said = shown_text(_page(make(ideas=(proven_idea(),))))
        for text in (
            "Allemagne",
            "Semestre d'avant\n+50 %\nDernier semestre\n+60 %\nSa prévision\ninconnu\n"
            "160 M EUR au semestre fini le 30 juin 2026",
            "Marge nette : inconnue\nArgent libre : inconnu\nGains exceptionnels compris.",
            "Combien ça coûte ?\ninconnu",
            "Iris n'a lu aucune de ses annonces",
            "moins de 30 % au prochain semestre. Ces comptes-là doivent sortir avant le 30 mars "
            "2027 environ.",
            "Chiffres relevés par Sparcero. Document officiel : ses comptes du 15 septembre 2026.",
            "Company fundamentals by Sparcero.",
            "Source: ECB statistics.",
        ):
            assert text in said, text

    def test_a_company_that_cannot_be_checked_is_only_counted(self, make: Make) -> None:
        """Une sur deux sortait « sans lien public ni date de sortie »."""
        module = make(ideas=(idea(), foreign_idea("2", name="Maschinen AG")))
        said = shown_text(_page(module))
        assert "Maschinen AG" not in said
        assert "Sans raison visible mais pas montrées : 1." in said
        assert "pas montrées" not in shown_text(_page(make()))
        assert module.book is not None and len(module.book.ideas) == 2

    def test_french_documents_are_one_click_away(self, make: Make) -> None:
        news = FRENCH_DOCUMENT.replace("rapport", "annonce")
        french = proven_idea(
            country="France",
            region=Region.FRANCE,
            announcement_day=date(2026, 10, 20),
            announcement_source=news,
        )
        page = _page(make(ideas=(french,)))
        assert (
            "Document officiel : ses comptes du 15 septembre 2026. À lire aussi, car Iris ne l'a "
            "pas lue : son annonce du 20 octobre 2026."
        ) in shown_text(page)
        (sources,) = (
            label for label in page.findChildren(QLabel) if FRENCH_DOCUMENT in label.text()
        )
        assert f'href="{FRENCH_DOCUMENT}"' in sources.text()
        assert f'href="{news}"' in sources.text()

    def test_country_in_the_language_of_the_window(self) -> None:
        assert country_name("South Korea") == "Corée du Sud"
        assert country_name("Atlantis") == "Atlantis"
        translator.set_language("en")
        try:
            assert country_name("South Korea") == "South Korea"
        finally:
            translator.set_language(DEFAULT_LANGUAGE)


@pytest.mark.parametrize(
    ("argument", "expected"),
    [
        (Argument(Doubt.REBOUND, -0.05), "il y a deux ans : −5 % depuis."),
        (Argument(Doubt.PILING_STOCKS, 3.237), "+324 % sur un an."),
        (Argument(Doubt.WHOLE_SECTOR, -0.31), "la moitié ont perdu 31 % ou plus."),
        (Argument(Doubt.NEIGHBOURS_FELL, -0.31), "la moitié ont perdu au moins 31 %."),
        (Argument(Doubt.HEAVY_DEBT, 4.25), "il faudrait 4,2 ans de résultats"),
        (Argument(Doubt.HEAVY_DEBT), "aucun résultat pour les rembourser."),
        (
            Argument(Doubt.DEMANDING_PRICE, 0.21),
            "suppose une croissance de 21 % par an pendant dix ans. Ses ventes ont fait 9 % "
            "par an sur cinq ans.",
        ),
        (Argument(Doubt.GUIDED_SLOWDOWN, 0.26), "ralentissement : +21 à +26 %, après +60 %."),
        (Argument(Doubt.PEAK_MARGIN, 1.84), "sur douze mois vaut 1,8 fois son niveau habituel"),
        (Argument(Doubt.PAID_IN_SHARES, 0.37), "l'équivalent de 37 % de l'argent"),
        (Argument(Doubt.STILL_HIGH, 0.23), "qu'il y a un an (+23 %) :"),
    ],
)
def test_arguments_say_their_figure(argument: Argument, expected: str) -> None:
    told = idea(actual_growth=0.09, actual_years=5, forecast=SalesForecast(121, 126, 100))
    assert expected in doubt_text(told, argument).replace("\u202f", " ")


def test_a_forecast_with_a_single_figure_is_written_once() -> None:
    assert forecast_text(SalesForecast(125.1, 125.4, 100)).replace("\u202f", " ") == "+25 %"


@pytest.mark.parametrize(
    ("share", "expected"), [(0.004, "0 %"), (-0.004, "0 %"), (0.25, "+25 %"), (-0.4, "−40 %")]
)
def test_a_percentage_has_a_sign_only_when_it_moves(share: float, expected: str) -> None:
    assert percent(share, signed=True).replace("\u202f", " ") == expected


@pytest.mark.parametrize(
    ("amount", "expected"),
    [(-3.21, "−3,21 €"), (9.99, "+9,99 €"), (10.4, "+10 €"), (1e4, "+10 000 €")],
)
def test_cents_are_written_only_when_they_matter(amount: float, expected: str) -> None:
    written = short_money(amount, "EUR", signed=True)
    assert written.replace("\u202f", " ").replace("\xa0", " ") == expected


class TestNothingToShow:
    """Se taire est normal, et la page dit pourquoi."""

    def test_no_idea_this_week(self, make: Make) -> None:
        said = shown_text(_page(make(ideas=())))
        assert "Rien à étudier cette semaine" in said
        assert "Aucune société n'a passé le tri." in said
        assert "Ce que les sociétés trouvées sont devenues" in said

    def test_companies_without_proof_are_not_passed_off_as_nothing_found(self, make: Make) -> None:
        said = shown_text(_page(make(ideas=(foreign_idea(),))))
        assert "Des sociétés ont passé le tri, mais il leur manque un document officiel" in said
        assert "Aucune société n'a passé le tri." not in said

    def test_no_idea_in_the_chosen_themes(self, make: Make) -> None:
        module = make()
        page = _page(module)
        assert "Tes thèmes" not in shown_text(page)
        shown_button(page, "Filtrer").click()
        shown_button(page, "Santé").click()
        assert shown_button(page, "Filtrer (1)").isChecked()
        said = shown_text(page)
        assert "Aucune société dans tes choix en ce moment." in said and "60,00 €" not in said
        shown_button(page, "Électronique").click()
        assert "60,00 €" in shown_text(page)
        assert shown_button(page, "Santé").isChecked()
        shown_button(page, "Santé").click()
        assert module.chosen_themes == {"electronics"}
        shown_button(page, "Filtrer (1)").click()
        assert "Tes thèmes" not in shown_text(page)

    def test_old_prices(self, make: Make) -> None:
        said = shown_text(_page(make(today=LAST_DAY + timedelta(days=30))))
        assert "Les derniers cours reçus datent du 24 décembre 2026." in said
        assert "60,00 €" not in said

    def test_nothing_received(self, make: Make) -> None:
        said = shown_text(_page(make(received=False)))
        assert "Rien à étudier pour l'instant" in said and DISCLAIMER in said

    def test_still_starting(self, make: Make) -> None:
        module = make(received=False)
        module._has_asked = False
        assert "Iris va chercher les sociétés à étudier…" in shown_text(_page(module))

    def test_paused_then_switched_on_from_the_page(self, make: Make) -> None:
        module = make()
        page = _page(module)
        module.set_enabled(False)
        assert "Portfolio est en pause" in shown_text(page) and "60,00 €" not in shown_text(page)
        shown_button(page, "Activer").click()
        assert "60,00 €" in shown_text(page)

    def test_ideas_worth_nothing_are_withdrawn_and_the_record_stays(self, make: Make) -> None:
        year_ago = TODAY - timedelta(days=365)
        old = tuple(tracked(str(n), found_on=year_ago, price_day=year_ago) for n in range(20))
        said = shown_text(_page(make(tracked=old, stopped_on=LAST_DAY)))
        assert "Iris ne montre plus de sociétés à étudier" in said and "60,00 €" not in said
        assert "Décidé le 24 décembre 2026" in said
        assert "−12,0 points\nd'écart moyen avec ce fonds" in said
        assert "Tes thèmes" not in said


class TestSearch:
    def test_the_steps_and_what_ruled_out_the_others(self, make: Make) -> None:
        obstacles = {Obstacle.OPERATING_LOSS: 27, Obstacle.DILUTION: 35}
        steps = {Market.AMERICAN: SearchSteps(1_005, 263, 98, obstacles)}
        said = shown_text(_page(make(steps=steps)))
        for text in ("1 005", "263", "98", "Tri du 26 décembre 2026", ideas_page._PAST_LIMITS):
            assert text in said, text
        # Le plus fréquent d'abord.
        assert "beaucoup de nouvelles actions créées\n35\nune perte dans leur activité\n27" in said

    def test_each_market_has_its_own_search(self, make: Make) -> None:
        steps = {
            Market.AMERICAN: SearchSteps(1_005, 263, 98),
            Market.WORLD: SearchSteps(1_517, 47, 162),
        }
        said = shown_text(_page(make(steps=steps)))
        assert said.index("Aux États-Unis") < said.index("Dans le reste du monde")
        # La chute passe avant la croissance : 162 sociétés, dont 47.
        assert said.index("1 517") < said.index("162") < said.index("47\n")
        assert "Des données ont manqué" not in said

    def test_a_market_without_data_is_said(self, make: Make) -> None:
        said = shown_text(_page(make(steps={Market.AMERICAN: SearchSteps(1_005, 263, 98)})))
        missing = "Des données ont manqué ce jour-là : Iris n'y a rien cherché."
        assert said.index("Dans le reste du monde") < said.index(missing)

    def test_choosing_a_part_of_the_world(self, make: Make) -> None:
        page = _page(make(ideas=(idea(), proven_idea("2", name="Maschinen AG"))))
        assert "Maschinen AG" in shown_text(page)
        shown_button(page, "Filtrer").click()
        shown_button(page, "États-Unis").click()
        assert "Maschinen AG" not in shown_text(page)
        assert "Hors des États-Unis, Iris trouve des sociétés" in shown_text(page)
        shown_button(page, "France").click()
        shown_button(page, "États-Unis").click()
        said = shown_text(page)
        assert "Aucune société dans tes choix en ce moment." in said
        # Dit deux fois : à côté du choix, et là où la liste est vide.
        assert said.count("Hors des États-Unis, Iris trouve des sociétés") == 2


class TestCurrency:
    """Euro ou dollar : la personne choisit, et chaque devise a sa liste et son bilan."""

    def test_dollars_in_one_click(self, make: Make) -> None:
        in_dollars = book(
            ideas=(idea(price=63.0, high=120.0),), tracked=(tracked(gain=-0.14, ticker="USD1"),)
        )
        page = _page(make(in_dollars=in_dollars))
        said = shown_text(page)
        assert "60,00 €" in said
        assert "les deux listes, et leurs bilans, peuvent différer" in told_text(page)
        pick(page, "Devise", "Dollar américain")
        said = shown_text(page)
        for text in (
            "−48 %\ndepuis le 30 septembre 2026",
            "De 120,00 $ à 63,00 $, le 24 décembre 2026",
            "160 M USD au trimestre",
            "convertis au taux de la Banque centrale européenne",
            "Source: ECB statistics.",
            "(USD1)",
            "−14 %",
        ):
            assert text in said, text
        assert "€" not in said
        pick(page, "Devise", "Euro")
        assert "60,00 €" in shown_text(page) and "$" not in shown_text(page)

    def test_a_currency_is_always_chosen(self, make: Make) -> None:
        page = _page(make(in_dollars=book()))
        pick(page, "Devise", "Euro")
        assert shown_button(page, "Euro  ▾")
        pick(page, "Devise", "Dollar américain")
        assert shown_button(page, "Dollar américain  ▾")

    @pytest.mark.parametrize("currency", ["Dollar américain", "Franc suisse", "Yen"])
    def test_without_a_list_in_this_currency_the_other_one_is_shown_and_it_is_said(
        self, make: Make, currency: str
    ) -> None:
        page = _page(make())
        pick(page, "Devise", currency)
        said = shown_text(page)
        assert "60,00 €" in said and "Voici la liste en euros." in said
        assert shown_button(page, f"{currency}  ▾")


class TestRecord:
    """Le bilan montre tout, ratés compris."""

    def test_every_idea_and_what_it_became(self, make: Make) -> None:
        ideas = (
            tracked("1", ticker="HELD", next_period_end=LAST_DAY, next_growth=0.3),
            tracked("2", ticker="MISS", next_period_end=LAST_DAY, next_growth=0.29),
            tracked("3", ticker="ODD", next_period_end=LAST_DAY),
            tracked("4", ticker="WAIT", fund_gain=None),
        )
        said = shown_text(_page(make(tracked=ideas)))
        assert said.index("(WAIT)") < said.index("(ODD)") < said.index("(HELD)")
        for text in ("+30 %, tenu", "+29 %, raté", "pas calculables", "pas encore sortis", "−10 %"):
            assert text in said, text
        assert "26 novembre 2026" in said and "–" in said

    def test_an_uncertain_result_is_never_shown_as_a_sure_one(self, make: Make) -> None:
        worst = tracked("1", gain=-0.56, is_worst_case=True)
        old = tracked("2", gain=0.1, is_stale=True, measured_on=date(2026, 12, 2))
        both = replace(worst, is_stale=True, measured_on=date(2026, 12, 2))
        said = shown_text(_page(make(tracked=(worst, old, both))))
        for text in (
            "−56 % au pire\n",
            "+10 %, au 2 décembre 2026",
            "−56 % au pire, au 2 décembre 2026",
            "une chute est comptée, une hausse ne l'est pas",
            "n'a plus reçu de cours",
        ):
            assert text in said, text
        plain = shown_text(_page(make()))
        assert "au pire" not in plain and "Avec une date" not in plain

    def test_before_any_new_price_it_says_too_early_rather_than_zero(self, make: Make) -> None:
        """Une idée du jour partait à « 0 % » : on croyait son résultat déjà connu."""
        fresh = tracked(found_on=TODAY, price_day=LAST_DAY, gain=0.0, fund_gain=0.0)
        page = _page(make(tracked=(fresh,)))
        said = shown_text(page)
        assert said.splitlines().count("trop tôt") == 2 and "0 %" not in said.split("depuis")[-1]
        assert "aucun cours n'est encore sorti depuis qu'Iris a trouvé cette société" in said
        moved = replace(fresh, price_day=LAST_DAY - timedelta(days=1))
        assert "trop tôt" not in shown_text(_page(make(tracked=(moved,)))).lower()
        silent = replace(fresh, is_stale=True)
        assert "0 %, au 24 décembre 2026" in shown_text(_page(make(tracked=(silent,))))

    def test_a_long_record_opens_in_one_click(self, make: Make) -> None:
        many = tuple(tracked(str(n), ticker=f"T{n}") for n in range(30))
        module = make(tracked=many)
        page = _page(module)
        assert "(T29)" in shown_text(page) and "(T0)" not in shown_text(page)
        shown_button(page, "Voir les 30 sociétés").click()
        assert "(T0)" in shown_text(page)
        module.changed.emit()
        assert "(T0)" in shown_text(page)

    def test_it_never_concludes_too_early(self, make: Make) -> None:
        assert record_text(make(tracked=()).record) == "Aucune société n'a encore été trouvée."
        early = make()
        chance = "C'est encore trop peu pour conclure : la chance peut tout expliquer."
        assert record_text(early.record) == chance
        assert _record(early) == ["1", "–", "–", "–"] and chance in shown_text(_page(early))
        year_ago = TODAY - timedelta(days=365)
        good = tracked(found_on=year_ago, price_day=year_ago, gain=0.1, next_growth=0.5)
        assert "trop peu" in record_text(make(tracked=(good,) * 19).record)
        enough = make(tracked=(good,) * 20)
        assert _record(enough) == ["20", "20 / 20", "20 / 20", "+8,0 points"]
        assert record_text(enough.record) == ""
        doubtful = make(tracked=(replace(good, is_stale=True), *(good,) * 19))
        assert _record(doubtful)[-1] == "+8,0 points"
        assert record_text(doubtful.record) == "Résultat incertain pour 1, compté quand même."


def _record(module: Portfolio) -> list[str]:
    """Les quatre gros chiffres du bilan : chacun est juste avant ce qu'il veut dire."""
    said = shown_text(_page(module)).splitlines()
    notes = ("trouvées depuis", "ont gardé leur", "ont fait mieux que le", "d'écart moyen")
    return [said[next(i for i, t in enumerate(said) if t.startswith(n)) - 1] for n in notes]


class TestWindow:
    """La page dans la fenêtre d'Iris."""

    def test_new_ideas_are_announced_until_the_page_is_opened(self, make: Make) -> None:
        window = HomeWindow(portfolio=make(ideas=(idea("1"), idea("2"))))
        assert "2 nouvelles sociétés à étudier" in shown_text(window)
        shown_button(window, "Voir").click()
        assert window._active_screen == SCREEN_PORTFOLIO_DETAIL
        assert window.findChildren(PortfolioScreen)
        window._navigate(SCREEN_HOME)
        assert "nouvelles sociétés" not in shown_text(window)

    def test_the_announcement_names_no_company(self, make: Make) -> None:
        """Une société n'est nommée qu'avec les arguments contre elle."""
        module = make()
        card = build_new_ideas_card(theme_manager.current, module, lambda: None)
        assert card is not None
        assert "Une nouvelle société à étudier" in shown_text(card)
        assert "Company" not in shown_text(card) and "ABC" not in shown_text(card)

    def test_the_page_is_not_rebuilt_while_it_is_read(self, make: Make) -> None:
        module = make()
        window = HomeWindow(portfolio=module)
        window._navigate(SCREEN_PORTFOLIO_DETAIL)
        (page,) = window.findChildren(PortfolioScreen)
        window._refresh_live_data()
        assert window.findChildren(PortfolioScreen) == [page]

    def test_without_the_module_there_is_no_page(self, qt_app: QApplication) -> None:
        del qt_app
        window = HomeWindow()
        window._navigate(SCREEN_PORTFOLIO_DETAIL)
        assert window.findChildren(PortfolioScreen) == []

    def test_the_tile_counts_the_ideas_and_opens_the_page(self, make: Make) -> None:
        module = make(ideas=(idea("1"), idea("2")))
        tile = ideas_tile(module)
        assert (tile.metric, tile.metric_label) == ("2", "sociétés à étudier")
        window = HomeWindow(portfolio=module)
        assert window._tile_statuses()[PORTFOLIO_KEY] == tile
        window._on_tile_opened(PORTFOLIO_KEY)
        QApplication.processEvents()
        assert window._active_screen == SCREEN_PORTFOLIO_DETAIL
        module.set_enabled(False)
        assert not ideas_tile(module).metric

    def test_it_can_be_switched_off_from_the_modules_screen(self, make: Make) -> None:
        module = make()
        window = HomeWindow(portfolio=module)
        window._navigate("modules")
        row = next(
            label.parentWidget()
            for label in window.findChildren(QLabel)
            if label.text() == "Portfolio"
        )
        assert row is not None
        row.findChildren(ToggleSwitch)[0].toggled.emit(False)
        assert module.status == "paused"

    def test_it_asks_for_no_ai_consent(self, make: Make) -> None:
        window = HomeWindow(portfolio=make())
        window._navigate("consents")
        said = shown_text(window)
        # Le seul accord qui le concerne est celui d'aller chercher ses fichiers.
        assert said.count("Portfolio") == 1
        assert f"{MARKET_DATA_TITLE}\nPortfolio" in said


def test_every_code_has_a_text() -> None:
    """Un code sans texte ferait tomber la page le jour où il apparaît."""
    assert set(DOUBT_TEXTS) == set(Doubt)
    assert set(OBSTACLE_LABELS) == set(Obstacle)
    assert {*ideas_page.EVENT_TEXTS, ideas_page._LEADERSHIP} == set(EventKind)
    assert set(THEME_LABELS) == set(Theme)
    assert set(REGION_LABELS) == set(Region)
    assert set(CURRENCY_LABELS) == set(Currency) >= set(ideas_page._SYMBOLS)
    for texts in _MARKET_TEXTS:
        assert set(texts) == set(Market)


def test_a_currency_without_a_well_known_sign_keeps_its_code() -> None:
    """« ¥ » est aussi bien le yen que le yuan, et « $ » trois dollars."""
    amounts = [ideas_page.money(1_234.5, code) for code in ("EUR", "USD", "JPY", "CAD")]
    plain = [text.replace("\u202f", " ").replace("\xa0", " ") for text in amounts]
    assert plain == ["1 234,50 €", "1 234,50 $", "1 234,50 JPY", "1 234,50 CAD"]


def test_every_text_of_the_page_is_translated() -> None:
    tree = ast.parse(inspect.getsource(ideas_page))
    texts = {
        call.args[0].value
        for call in ast.walk(tree)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "tr"
        and isinstance(call.args[0], ast.Constant)
    }
    texts |= {*THEME_LABELS.values(), *OBSTACLE_LABELS.values(), *DOUBT_TEXTS.values()}
    texts |= {
        ideas_page.CARD_INFO,
        DISCLAIMER,
        ideas_page._DEBT_WITHOUT_PROFIT,
        *ideas_page.PAST_PERIODS.values(),
        *ideas_page.EVENT_TEXTS.values(),
    }
    texts |= {ideas_page.PAST_WARNING, ideas_page.SHORT_PAST_WARNING, ideas_page.LIST_TEXT}
    texts |= {text for figure in ideas_page.PAST_FIGURES for text in figure}
    texts |= {*ideas_page.TRACKED_TITLES}
    texts |= {*REGION_LABELS.values(), *CURRENCY_LABELS.values(), "sans raison visible"}
    texts |= {"ses comptes du {day}", "son annonce du {day}"}
    texts |= {text for market in _MARKET_TEXTS for told in market.values() for text in _all(told)}
    texts |= {label for labels in ideas_page.STEP_LABELS.values() for label in labels}
    assert len(texts) > 80
    missing = texts - {*_EN_TRANSLATIONS, *COMPANY_TEXTS}
    assert not missing, missing


def _all(told: str | tuple[str, ...]) -> tuple[str, ...]:
    return (told,) if isinstance(told, str) else told


@pytest.mark.parametrize("theme_name", sorted(THEMES))
def test_the_page_in_english_in_every_theme(make: Make, theme_name: str) -> None:
    translator.set_language("en")
    others = tuple(idea(str(n), ticker=f"T{n}") for n in range(2, 5))
    module = make(ideas=(_complete_idea(), *others), bets=1.2)
    screen = PortfolioScreen(THEMES[theme_name], module, lambda: None)
    shown_button(screen, "Companies to study").click()
    shown_button(screen, "View the list").click()
    said = shown_text(screen)
    for text in (
        "−40%\nsince 30 September 2026\nThis share\n−40%\nIts neighbours\nunknown\n"
        "All companies\nunknown\n"
        "Share price over a year: +20%\nFrom €100.00 to €60.00, on 24 December 2026",
        "20.0%\noperating margin\nA year earlier\n18.0%",
        "What does it cost?\n50% a year\ngrowth assumed for ten years\nAssumed by its price\n50%\n"
        "Achieved per year over three years\n12%",
        "Sales below 1.30bn USD (+30%) next quarter, the bottom of its own forecast.",
        "Accounts expected around 4 February 2027, by about 30 March 2027 at the latest.",
        "What has fallen is the price buyers are willing to pay.",
        "4 companies, but the equivalent of 1.2 bets: they rise and fall together.",
        "Is it selling?\n+60%\nin sales over a year",
        "Its forecast\n+30 to +35%\n1.20bn USD in the quarter ended 30 September 2026",
        "46%\nof the companies this search found made money in a year\n55%\n"
        "of companies picked at random did\nPart of that gap",
        "35 / 104\ndid better than that fund in a year",
        "Iris is not a financial adviser.",
        "Based on its accounts of 5 November 2026",
    ):
        assert text in said, text


def _complete_idea() -> Idea:
    arguments = tuple(Argument(doubt, 0.5) for doubt in Doubt if doubt != Doubt.UNKNOWN_CAUSE)
    return idea(
        revenue=1.2e9,
        backlog_growth=0.3,
        guidance_raised=True,
        needed_growth=0.5,
        actual_growth=0.12,
        actual_years=3,
        forecast=SalesForecast(1.3e9, 1.35e9, 1e9),
        arguments=(*arguments, Argument(Doubt.UNKNOWN_CAUSE)),
    )
