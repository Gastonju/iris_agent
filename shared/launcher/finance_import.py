"""Relevé de compte lu par Iris : la personne vérifie tout avant de l'enregistrer."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.bookkeeping import PartChoice
from shared.i18n import long_date, tr
from shared.launcher.dashboard import Figure, make_chart_card, make_figure_card, make_row
from shared.launcher.finance_controls import BankStatementItem, FinanceControls
from shared.launcher.finance_draft import LEFT_OUT, NEW_ACCOUNT, PartDraft, StatementDraft
from shared.launcher.finance_page import (
    LONGEST_NAME,
    UNANSWERED,
    FinancePage,
    PagedList,
    breakable,
    button_name,
    choose_statement,
    label_text,
    line_up,
    make_column,
    make_entry,
    make_question_button,
    make_titled,
    quiet_button,
)
from shared.launcher.finance_words import (
    AMOUNT,
    CHECK_TEXTS,
    CREDIT,
    DAY,
    DEBIT,
    DETAIL,
    DOUBT_TEXTS,
    IGNORED,
    KNOWN_TEXTS,
    NOTHING_FOUND,
    PROBLEM_TEXTS,
    RIGHT,
    ROLE_LABELS,
    WRONG,
    amount_text,
    counted,
    currency_text,
)
from shared.launcher.ideas_page import number
from shared.launcher.module_screen import make_toggle
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_chip,
    make_choice_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
    swap_widget,
)
from shared.ui_theme.theme import Theme

_NAME_PX = 260
_SWITCH_PX = 36
# Rôles que plusieurs colonnes peuvent avoir ensemble.
_SHARED_ROLES = (DETAIL, IGNORED)
NO_ROLE = "Choisis au moins la colonne de la date, et celle du montant."
SAME_ROLE = (
    "Deux colonnes ont le même rôle : « {role} ». Garde la bonne, et choisis « Ne sert pas » pour "
    "l'autre."
)
DAY_ORDER_FIRST = "Réponds d'abord à la question sur les dates."
CARD_FIRST = "Réponds d'abord à la question sur les montants positifs."
# Assez de lignes pour reconnaître des achats, ou des virements reçus.
_LINES_SHOWN = 3
NOTHING_KEPT = "Aucune opération à enregistrer."


class ImportPage(FinancePage):
    """Le relevé en cours de lecture, ce qui l'a empêchée, ou ce qu'Iris y a lu."""

    def __init__(
        self,
        theme: Theme,
        finance: FinanceControls,
        draft: StatementDraft,
        on_saved: Callable[[], None],
    ) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            finance: Le module, qui a un fichier à lire ou à montrer.
            draft: Les réponses déjà données sur ce relevé.
            on_saved: Appelé une fois le relevé enregistré.
        """
        super().__init__(theme, finance)
        self._draft, self._on_saved = draft, on_saved
        self._statement: BankStatementItem | None = None
        self._review: StatementReview | None = None
        self.refresh()

    def refresh(self) -> None:
        """Garde la vérification en cours tant que c'est le même relevé."""
        statement = None if self._finance.is_reading_file else self._draft.statement
        if self._review is not None and statement is self._statement:
            self._review.follow()
            return
        self._statement, self._review = statement, None
        super().refresh()

    def _content(self) -> list[QWidget]:
        if self._finance.is_reading_file:
            title, text = tr("Lecture du relevé…"), tr("Rien n'est encore enregistré.")
            return [
                build_message_card(self._theme, title, text, _cancel(self._theme, self._finance))
            ]
        statement, problem = self._statement, self._finance.file_problem
        if statement is None:
            return [] if problem is None else [self._problem(problem)]
        if not statement.columns and not statement.parts:
            return [self._problem(NOTHING_FOUND)]
        self._review = StatementReview(
            self._theme, self._finance, statement, self._draft, self._save
        )
        return [self._review]

    def _problem(self, problem: str) -> QWidget:
        theme = self._theme
        again = make_button(tr("Choisir un autre fichier"), bg=theme.teal, fg=theme.white)
        again.clicked.connect(lambda: choose_statement(self, self._finance))
        close = quiet_button(theme, tr("Fermer"))
        close.clicked.connect(lambda: self._finance.forget_file())
        title, text = tr("Ce relevé ne se lit pas"), tr(PROBLEM_TEXTS[problem])
        return build_message_card(theme, title, text, line_up(again, close))

    def _save(self, choices: Sequence[PartChoice]) -> None:
        if self._change(lambda: self._finance.save_statement(choices)):
            self._on_saved()


class StatementReview(QWidget):
    """Tout ce qu'Iris a lu : où l'enregistrer, les totaux, puis les lignes."""

    def __init__(
        self,
        theme: Theme,
        finance: FinanceControls,
        statement: BankStatementItem,
        draft: StatementDraft,
        on_save: Callable[[Sequence[PartChoice]], None],
    ) -> None:
        """Construit la vérification. Rien n'est enregistré avant le clic.

        Args:
            theme: Thème actif.
            finance: Le module.
            statement: Le relevé lu.
            draft: Ce que la personne en décide.
            on_save: Appelé avec ses choix quand elle enregistre.
        """
        super().__init__()
        self._theme, self._finance, self._statement = theme, finance, statement
        self._draft, self._drafts, self._on_save = draft, draft.parts, on_save
        self._is_from_bank = any(part.is_from_bank for part in draft.parts)
        self._layout = make_column(self)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self.show_again()

    def show_again(self) -> None:
        """Refait la page, avec les réponses déjà données."""
        theme, body = self._theme, QWidget()
        self._known = self._compared()
        self._column = make_column(body)
        title = tr("Vérifie ce qu'Iris a lu")
        self._column.addWidget(make_label(title, color=theme.slate_900, size=16, bold=True))
        note = (
            tr("Ta banque a donné ces opérations, et Iris ne les range pas sans toi.")
            if self._is_from_bank
            else tr("Rien n'est encore enregistré.")
        )
        self._column.addWidget(make_paragraph(note, theme.slate_600))
        if self._statement.unread_pages:
            self._column.addWidget(self._unread_pages())
        if self._statement.asks_day_order:
            self._column.addWidget(self._day_question())
        if self._statement.asks_if_card:
            self._column.addWidget(self._card_question())
        # Un compte peut être laissé de côté, s'il n'est pas le seul que contient le relevé.
        can_leave_out = self._is_from_bank or len(self._drafts) > 1
        self._cards = [
            _PartCard(theme, draft, self._update, self.show_again, can_leave_out=can_leave_out)
            for draft in self._drafts
        ]
        for card in self._cards:
            self._column.addWidget(card)
        if self._draft.shows_columns:
            self._column.addWidget(self._columns())
        if self._drafts:
            # Au-dessus des lignes bien lues : il se voit sans dérouler tout le relevé.
            self._foot = self._build_foot()
            self._column.addWidget(self._foot)
        for draft in self._drafts:
            if draft.sure:
                self._column.addWidget(self._sure_lines(draft))
        self._body = swap_widget(self._layout, self._body, body)

    def follow(self) -> None:
        """Refait la page si le livre a changé : des lignes y sont peut-être déjà."""
        if self._compared() != self._known:
            self.show_again()

    def _compared(self) -> list[tuple[str, ...]]:
        return [draft.known for draft in self._drafts]

    def _update(self) -> None:
        """Recompte ce qui sera enregistré, sans refaire les lignes."""
        for card in self._cards:
            card.show_totals()
        self._foot = swap_widget(self._column, self._foot, self._build_foot())

    # ─── Comprendre le relevé ─────────────────────────────────────────────────

    def _unread_pages(self) -> QWidget:
        """Des pages sont des images : la personne regarde elle-même s'il y a des opérations."""
        pages = self._statement.unread_pages
        if len(pages) == 1:
            title = tr("La page {pages} de ce fichier est une image : Iris ne l'a pas lue.")
            text = tr("S'il y a des opérations dessus, elles manquent ici.")
        else:
            title = tr("Les pages {pages} de ce fichier sont des images : Iris ne les a pas lues.")
            text = tr("S'il y a des opérations sur ces pages, elles manquent ici.")
        advice = tr(
            "Dans ce cas, télécharge ton relevé en CSV ou en Excel, si ta banque le propose."
        )
        title = title.format(pages=", ".join(str(page) for page in pages))
        return self._question(title, f"{text} {advice}")

    def _question(self, title: str, text: str, *answers: QWidget) -> QWidget:
        """Ce qu'il faut savoir ou demander avant tout le reste, avec les réponses possibles."""
        theme = self._theme
        card = Card(bg=theme.amber_surface, border=theme.amber_surface_border, shadow=False)
        layout = fill_card(card)
        layout.addWidget(make_paragraph(title, theme.slate_900, size=14, bold=True))
        layout.addWidget(make_paragraph(text, theme.slate_700))
        if answers:
            layout.addWidget(line_up(*answers))
        return card

    def _chips(
        self, texts: Mapping[str, bool], chosen: bool | None, choose: Callable[[bool], None]
    ) -> list[QWidget]:
        """Les réponses à une question. Une fois donnée, elle se voit encore, et peut changer.

        Args:
            texts: Chaque réponse, et ce qu'elle veut dire.
            chosen: Celle de la personne, `None` si elle ne l'a pas encore donnée.
            choose: Appelé avec sa réponse.
        """
        chips: list[QWidget] = []
        for text, answer in texts.items():
            chip = make_chip(self._theme, text, chosen is answer)
            chip.clicked.connect(lambda _=False, answer=answer: choose(answer))
            chips.append(chip)
        return chips

    def _day_question(self) -> QWidget:
        """« 03/04 » : le jour d'abord, ou le mois ?"""
        month_first = self._statement.month_first
        answers = self._chips(
            {tr("Le 3 avril"): False, tr("Le 4 mars"): True},
            month_first,
            self._finance.choose_day_order,
        )
        if month_first is not None:
            title = tr("Sur ce relevé, 03/04, c'est :")
            return make_titled(self._theme, title, line_up(*answers))
        dates = [
            sample
            for item in self._statement.columns
            if item.role == DAY
            for sample in item.samples
        ]
        text = tr("Ton relevé ne le dit pas. Voici des dates qui y sont écrites : {dates}")
        title = tr("03/04, c'est le 3 avril ou le 4 mars ?")
        return self._question(title, text.format(dates=", ".join(dates)), *answers)

    def _card_question(self) -> QWidget:
        """« 25,00 » : de l'argent reçu, ou un achat payé par carte ?"""
        is_card = self._statement.is_card
        answers = self._chips(
            {tr("De l'argent reçu"): False, tr("Des achats"): True},
            is_card,
            self._finance.choose_if_card,
        )
        if is_card is not None:
            title = tr("Montants positifs de ce relevé")
            return make_titled(self._theme, title, line_up(*answers))
        positive = [
            f"{label_text(operation.label)} ({amount_text(operation.amount, part.currency or '')})"
            for part in self._statement.parts
            for operation in part.operations
            if operation.amount is not None and operation.amount > 0
        ]
        text = tr(
            "Sur certains relevés de carte, un achat est écrit sans signe moins. Voici des "
            "montants positifs du tien : {lines}"
        )
        title = tr("Ces montants positifs : de l'argent reçu, ou des achats ?")
        lines = ", ".join(positive[:_LINES_SHOWN])
        return self._question(title, text.format(lines=lines), *answers)

    def _columns(self) -> QWidget:
        """Chaque colonne, ses exemples, et son rôle à choisir."""
        theme = self._theme
        note = tr(
            "Dis à Iris où sont la date, la description et le montant. Il lira ton relevé à "
            "nouveau, sans rien enregistrer."
        )
        card, layout = make_chart_card(theme, tr("À quoi sert chaque colonne ?"), note=note)
        roles = {code: tr(label) for code, label in ROLE_LABELS.items()}
        for rank, column in enumerate(self._statement.columns):
            name = column.title or tr("Colonne {n}").format(n=rank + 1)
            choice = make_choice_button(
                theme, roles, self._draft.roles[rank], partial(self._choose_role, rank)
            )
            choice.setAccessibleName(tr("Rôle de la colonne : {name}").format(name=name))
            layout.addWidget(make_line(theme))
            layout.addWidget(make_entry(theme, name, " · ".join(column.samples), "", [choice]))
        self._problem = make_paragraph("", theme.red)
        self._problem.hide()
        layout.addWidget(self._problem)
        again = make_button(tr("Relire"), bg=theme.teal, fg=theme.white)
        again.clicked.connect(self._read_again)
        cancel = _cancel(theme, self._finance)
        layout.addWidget(line_up(again) if self._drafts else line_up(again, cancel))
        return card

    def _choose_role(self, rank: int, role: str) -> None:
        self._draft.roles[rank] = role

    def _read_again(self) -> None:
        """Relit le relevé avec ces rôles, s'ils suffisent."""
        roles = self._draft.roles
        twice = [role for role in roles if roles.count(role) > 1 and role not in _SHARED_ROLES]
        problem = ""
        if DAY not in roles or not {AMOUNT, DEBIT, CREDIT}.intersection(roles):
            problem = tr(NO_ROLE)
        elif twice:
            problem = tr(SAME_ROLE).format(role=tr(ROLE_LABELS[twice[0]]))
        self._problem.setText(problem)
        self._problem.setVisible(bool(problem))
        if not problem:
            self._finance.choose_columns(tuple(roles))

    def _show_columns(self) -> None:
        self._draft.shows_columns = True
        self.show_again()

    # ─── Enregistrer ──────────────────────────────────────────────────────────

    def _build_foot(self) -> QWidget:
        """Ce qui sera enregistré, ce qui ne le sera pas, et ce qui manque encore."""
        theme, drafts = self._theme, self._drafts
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        count = sum(len(draft.kept()) for draft in drafts)
        left = sum(not draft.is_kept(index) for draft in drafts for index in draft.to_check)
        if left and self._is_from_bank:
            text = counted(
                left,
                "{n} ligne à vérifier n'est pas cochée : Iris ne te la montrera plus.",
                "{n} lignes à vérifier ne sont pas cochées : Iris ne te les montrera plus.",
            )
            layout.addWidget(make_paragraph(text, theme.amber_dark))
        elif left:
            text = counted(
                left,
                "{n} ligne à vérifier n'est pas cochée : elle ne sera pas enregistrée.",
                "{n} lignes à vérifier ne sont pas cochées : elles ne seront pas enregistrées.",
            )
            layout.addWidget(make_paragraph(text, theme.amber_dark))
        if problem := self._why_not(count):
            layout.addWidget(make_paragraph(problem, theme.slate_900, bold=True))
        text = counted(count, "Enregistrer {n} opération", "Enregistrer {n} opérations")
        if not count and self._is_from_bank:
            text = tr("Terminer")
        elif not count and self._has_a_balance():
            text = tr("Enregistrer le solde")
        # Un bouton sans effet se voit : gris, avec la raison juste au-dessus.
        save = make_button(
            text,
            bg=theme.slate_100 if problem else theme.teal,
            fg=theme.slate_500 if problem else theme.white,
        )
        save.setEnabled(not problem)
        save.clicked.connect(lambda: self._on_save([draft.choice() for draft in drafts]))
        buttons = [save, _cancel(theme, self._finance)]
        if self._statement.columns and not self._draft.shows_columns:
            columns = quiet_button(theme, tr("Les colonnes ne vont pas ?"))
            columns.clicked.connect(self._show_columns)
            buttons.append(columns)
        layout.addWidget(line_up(*buttons))
        return card

    def _has_a_balance(self) -> bool:
        return any(draft.is_only_a_balance for draft in self._drafts)

    def _why_not(self, count: int) -> str:
        """Ce qui empêche d'enregistrer, vide si tout est prêt."""
        if self._statement.asks_day_order and self._statement.month_first is None:
            return tr(DAY_ORDER_FIRST)
        if self._statement.asks_if_card and self._statement.is_card is None:
            return tr(CARD_FIRST)
        for draft in self._drafts:
            if missing := draft.unanswered():
                return missing
        if name := self._shared_account():
            return tr(
                "Deux comptes de ta banque iraient dans « {name} ». Choisis un compte différent "
                "pour chacun."
            ).format(name=name)
        # Ne rien garder de ce que donne sa banque est aussi une réponse.
        is_enough = count or self._is_from_bank or self._has_a_balance()
        return "" if is_enough else tr(NOTHING_KEPT)

    def _shared_account(self) -> str:
        """Compte d'Iris choisi pour deux comptes de la banque, vide s'il n'y en a pas.

        Une banque connectée est relue seule : leurs opérations s'y mélangeraient.
        """
        chosen: set[str] = set()
        for choice in (draft.choice() for draft in self._drafts if draft.is_from_bank):
            if choice.account in chosen:
                return choice.name
            chosen.update(filter(None, [choice.account]))
        return ""

    def _sure_lines(self, draft: PartDraft) -> QWidget:
        """Les lignes sans aucun doute, gardées d'avance. Les suivantes ne sont pas construites."""
        theme = self._theme
        title = counted(len(draft.sure), "{n} ligne bien lue", "{n} lignes bien lues")
        if len(self._drafts) > 1 and draft.part.name:
            title = f"{draft.part.name} · {title}"
        note = tr("Elles seront enregistrées. Décoche celles dont tu ne veux pas.")
        card, layout = make_chart_card(theme, title, note=note)
        layout.addWidget(
            PagedList(theme, draft.sure, lambda index: _Line(theme, draft, index, self._update))
        )
        return card


def _cancel(theme: Theme, finance: FinanceControls) -> QWidget:
    """Bouton qui oublie le relevé, pas encore lu ou pas encore enregistré."""
    cancel = quiet_button(theme, tr("Annuler"))
    cancel.clicked.connect(lambda: finance.forget_file())
    return cancel


class _PartCard(Card):
    """Un compte du relevé : où l'enregistrer, ses totaux, et ses lignes à vérifier."""

    def __init__(
        self,
        theme: Theme,
        draft: PartDraft,
        on_change: Callable[[], None],
        on_restart: Callable[[], None],
        *,
        can_leave_out: bool,
    ) -> None:
        """Construit la carte.

        Args:
            theme: Thème actif.
            draft: Ce que la personne décide pour ce compte.
            on_change: Appelé quand ce qui sera enregistré change.
            on_restart: Appelé quand toutes les lignes sont à refaire, comme pour un autre compte.
            can_leave_out: Propose aussi de ne pas garder ce compte.
        """
        super().__init__(bg=theme.bg_card, border=theme.border_card, shadow=False)
        self._theme, self._draft, self._can_leave_out = theme, draft, can_leave_out
        self._on_change, self._on_restart = on_change, on_restart
        self._layout = fill_card(self, spacing=12)
        if draft.is_linked:
            # Déjà relié à ce compte : la question ne se pose plus.
            name = breakable(draft.offered[0].name)
            self._layout.addWidget(make_paragraph(name, theme.slate_900, size=14, bold=True))
        else:
            title = tr("Où enregistrer ces opérations ?")
            self._layout.addWidget(make_label(title, color=theme.slate_900, size=14, bold=True))
            if draft.part.name:
                text = (
                    tr("Compte donné par ta banque : {name}")
                    if draft.is_from_bank
                    else tr("Compte écrit dans le relevé : {name}")
                )
                text = text.format(name=draft.part.name)
                self._layout.addWidget(make_paragraph(text, theme.slate_600, size=12))
            self._layout.addWidget(self._destination())
        self._totals = self._build_totals()
        self._layout.addWidget(self._totals)
        self._add_doubtful(self._layout)

    # ─── Où l'enregistrer ─────────────────────────────────────────────────────

    def _destination(self) -> QWidget:
        """Le compte, puis le nom et la devise d'un nouveau. Rien n'est choisi sans preuve."""
        theme, draft, fields = self._theme, self._draft, []
        choices = {
            account.key: f"{button_name(account.name)} ({account.currency})"
            for account in draft.offered
        }
        choices[NEW_ACCOUNT] = tr("Nouveau compte")
        if self._can_leave_out:
            choices[LEFT_OUT] = tr("Ne pas garder ce compte")
        if len(choices) > 1:
            choice = make_question_button(
                theme,
                choices,
                draft.account,
                tr("Compte"),
                self._choose_account,
            )
            fields.append(make_titled(theme, tr("Compte"), choice))
        if draft.account == NEW_ACCOUNT:
            name = make_text_field(theme, LONGEST_NAME)
            name.setFixedWidth(_NAME_PX)
            name.setText(draft.name)
            name.setPlaceholderText(tr("Livret A"))
            name.setAccessibleName(tr("Nom du nouveau compte"))
            name.textChanged.connect(self._choose_name)
            fields.append(make_titled(theme, tr("Nom du nouveau compte"), name))
            if draft.part.currency is None:
                currency = make_question_button(
                    theme,
                    {code: currency_text(code) for code in draft.currencies},
                    draft.currency or UNANSWERED,
                    tr("Devise"),
                    self._choose_currency,
                )
                fields.append(make_titled(theme, tr("Devise"), currency))
        return line_up(*fields)

    def _choose_account(self, account: str) -> None:
        self._draft.choose_account(account)
        self._on_restart()

    def _choose_name(self, name: str) -> None:
        self._draft.name = name
        self._on_change()

    def _choose_currency(self, currency: str) -> None:
        self._draft.currency = currency
        self._on_restart()

    # ─── Les totaux ───────────────────────────────────────────────────────────

    def show_totals(self) -> None:
        """Recompte les totaux, après une réponse sur le sens d'une ligne."""
        self._totals = swap_widget(self._layout, self._totals, self._build_totals())

    def _build_totals(self) -> QWidget:
        """Ce que le relevé contient, à comparer avec celui de la banque."""
        theme, draft, part = self._theme, self._draft, self._draft.part
        box = QWidget()
        column = make_column(box, 8)
        ranks = [index for index in range(len(part.operations)) if draft.is_counted(index)]
        amounts = [draft.amount(index) for index in ranks if not draft.asks_side(index)]
        known = [amount for amount in amounts if amount is not None]
        came = sum((amount for amount in known if amount > 0), Decimal(0))
        went = sum((amount for amount in known if amount < 0), Decimal(0))
        days = [operation.day for operation in part.operations if operation.day is not None]
        period = (
            tr("du {first} au {last}").format(first=long_date(min(days)), last=long_date(max(days)))
            if days
            else ""
        )
        currency = draft.shown_currency
        cards = [
            Figure(tr("Opérations"), number(len(ranks), 0), note=period),
            Figure(tr("Argent entré"), amount_text(came, currency, signed=True)),
            Figure(tr("Argent sorti"), amount_text(went, currency)),
            self._check(currency),
        ]
        column.addWidget(make_row(*(make_figure_card(theme, card) for card in cards)))
        if part.check != RIGHT and not draft.is_from_bank:
            color = theme.amber_dark if part.check == WRONG else theme.slate_600
            column.addWidget(make_paragraph(tr(CHECK_TEXTS[part.check]), color, size=12))
        for note in self._left_out(len(ranks) - len(amounts), len(amounts) - len(known)):
            column.addWidget(make_paragraph(note, theme.slate_600, size=12))
        return box

    def _left_out(self, unknown: int, unreadable: int) -> list[str]:
        """Ce que ces totaux ne comptent pas, et pourquoi."""
        saved, skipped, notes = self._draft.saved, self._draft.part.skipped, []
        if unreadable:
            notes.append(
                counted(
                    unreadable,
                    "{n} montant illisible n'est pas compté dans ces totaux.",
                    "{n} montants illisibles ne sont pas comptés dans ces totaux.",
                )
            )
        if unknown:
            notes.append(
                counted(
                    unknown,
                    "{n} ligne n'est pas comptée ici : le relevé ne dit pas si l'argent entre ou "
                    "sort.",
                    "{n} lignes ne sont pas comptées ici : le relevé ne dit pas si l'argent entre "
                    "ou sort.",
                )
            )
        if saved:
            notes.append(
                counted(
                    saved,
                    "{n} opération déjà enregistrée, laissée de côté.",
                    "{n} opérations déjà enregistrées, laissées de côté.",
                )
            )
        if skipped:
            notes.append(
                counted(
                    skipped,
                    "{n} opération en attente ou annulée, laissée de côté.",
                    "{n} opérations en attente ou annulées, laissées de côté.",
                )
            )
        return notes

    def _check(self, currency: str) -> Figure:
        """Contrôle du solde : juste, faux de tant, ou impossible."""
        part, title = self._draft.part, tr("Contrôle du solde")
        amount = "–" if part.closing is None else amount_text(part.closing, currency)
        day, is_last = part.closing_day, self._draft.has_last_balance
        if self._draft.is_from_bank:
            # Donné par la banque avec ses opérations : il n'y a pas de lecture à contrôler.
            if is_last or day is None:
                return Figure(tr("Solde"), amount)
            return Figure(tr("Solde au {day}").format(day=long_date(day)), amount)
        note = ""
        if part.closing is not None and is_last:
            note = tr("Solde final : {amount}").format(amount=amount)
        elif part.closing is not None and day is not None:
            note = tr("Solde au {day} : {amount}").format(day=long_date(day), amount=amount)
        if part.check == RIGHT:
            return Figure(title, tr("Juste"), note=note, info=tr(CHECK_TEXTS[RIGHT]))
        if part.check == WRONG and part.gap is not None:
            return Figure(tr("Écart de solde"), amount_text(abs(part.gap), currency), note=note)
        return Figure(title, "–", note=note)

    # ─── Les lignes à vérifier ────────────────────────────────────────────────

    def _add_doubtful(self, layout: QVBoxLayout) -> None:
        theme, draft, ranks = self._theme, self._draft, self._draft.to_check
        if not ranks:
            return
        title = counted(len(ranks), "{n} ligne à vérifier", "{n} lignes à vérifier")
        layout.addWidget(make_label(title, color=theme.amber_dark, size=14, bold=True))
        text = (
            tr("Compare avec le site de ta banque, et coche celles qui sont justes.")
            if draft.is_from_bank
            else tr("Compare avec ton relevé, et coche celles qui sont justes.")
        )
        layout.addWidget(make_paragraph(text, theme.slate_600, size=12))
        if sum(draft.has_no_side(index) for index in ranks) > 1:
            every = []
            for text, comes_in in (
                (tr("Tout cet argent sort"), False),
                (tr("Tout cet argent entre"), True),
            ):
                button = quiet_button(theme, text)
                button.clicked.connect(
                    lambda _=False, comes_in=comes_in: self._choose_every_side(comes_in)
                )
                every.append(button)
            layout.addWidget(line_up(*every))
        layout.addWidget(
            PagedList(theme, ranks, lambda index: _Line(theme, draft, index, self._on_change))
        )

    def _choose_every_side(self, comes_in: bool) -> None:
        """Donne le même sens à toutes les lignes qui n'en ont pas, comme sur un relevé de carte."""
        for index in self._draft.to_check:
            if self._draft.has_no_side(index):
                self._draft.choose_side(index, comes_in=comes_in)
        self._on_restart()


class _Line(QWidget):
    """Une opération lue : à garder ou non, et pourquoi la vérifier."""

    def __init__(
        self, theme: Theme, draft: PartDraft, index: int, on_change: Callable[[], None]
    ) -> None:
        super().__init__()
        self._theme, self._draft, self._index = theme, draft, index
        self._on_change = on_change
        self._layout = make_column(self)
        self._body = self._build()
        self._layout.addWidget(self._body)

    def _build(self) -> QWidget:
        theme, draft, index = self._theme, self._draft, self._index
        operation = draft.part.operations[index]
        label = label_text(operation.label)
        body = QWidget()
        around = make_column(body, 10)
        around.addWidget(make_line(theme))
        row = QHBoxLayout()
        row.setSpacing(12)
        around.addLayout(row)
        if draft.can_keep(index):
            switch: QWidget = make_toggle(theme, draft.is_kept(index), self._keep)
            switch.setAccessibleName(tr("Garder {name}").format(name=label))
        else:
            switch = QWidget()
            switch.setFixedWidth(_SWITCH_PX)
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignTop)
        column = QVBoxLayout()
        column.setSpacing(6)
        row.addLayout(column, 1)
        day = tr("date illisible") if operation.day is None else long_date(operation.day)
        column.addWidget(make_entry(theme, label, day, self._amount()))
        reasons = [DOUBT_TEXTS[doubt] for doubt in operation.doubts]
        if (known := draft.known[index]) in KNOWN_TEXTS:
            reasons.append(KNOWN_TEXTS[known])
        for reason in reasons:
            column.addWidget(make_paragraph(tr(reason), theme.amber_dark, size=12))
        if draft.has_no_side(index):
            column.addWidget(self._sides())
        return body

    def _amount(self) -> str:
        amount, currency = self._draft.amount(self._index), self._draft.shown_currency
        if amount is None:
            return tr("montant illisible")
        if self._draft.asks_side(self._index):
            return amount_text(abs(amount), currency)
        return amount_text(amount, currency, signed=True)

    def _sides(self) -> QWidget:
        """Demande si l'argent entre ou sort. La réponse reste affichée, et peut changer."""
        amount, is_answered = (
            self._draft.amount(self._index),
            not self._draft.asks_side(self._index),
        )
        chips = []
        for text, comes_in in ((tr("L'argent sort"), False), (tr("L'argent entre"), True)):
            is_chosen = is_answered and amount is not None and (amount > 0) == comes_in
            chip = make_chip(self._theme, text, is_chosen)
            chip.clicked.connect(lambda _=False, comes_in=comes_in: self._choose_side(comes_in))
            chips.append(chip)
        return line_up(*chips)

    def _choose_side(self, comes_in: bool) -> None:
        self._draft.choose_side(self._index, comes_in=comes_in)
        self._body = swap_widget(self._layout, self._body, self._build())
        self._on_change()

    def _keep(self, is_kept: bool) -> None:
        self._draft.keep(self._index, is_kept)
        self._on_change()
