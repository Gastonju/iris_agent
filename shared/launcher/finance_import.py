"""Relevé de compte lu par Iris : la personne vérifie tout avant de l'enregistrer."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from shared.bookkeeping import PartChoice
from shared.i18n import long_date, tr
from shared.launcher.dashboard import Figure, make_chart_card, make_figure_card, make_row
from shared.launcher.finance_controls import BankStatementItem, FinanceControls
from shared.launcher.finance_draft import LEFT_OUT, NEW_ACCOUNT, PartDraft, StatementDraft
from shared.launcher.finance_page import (
    LONGEST_NAME,
    ROWS_SHOWN,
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
    GONE,
    IGNORED,
    IMPOSSIBLE,
    KNOWN_TEXTS,
    NO_SIGN,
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
# Chaque colonne a son bouton, et chaque ligne aussi : en construire trop fige la fenêtre.
_MOST_COLUMNS = 24
_LEAST_ROWS = 5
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
ALREADY_SAVED = "Tu as déjà tout ce relevé : rien à ajouter."
# Des lignes écartées la fois d'avant y manquent.
NOTHING_NEW = "Rien de nouveau dans ce relevé."
OTHERS_REMEMBERED = "Iris retient les lignes que tu ne gardes pas, pour ne plus te les proposer."
ANSWERS_FIRST = "Réponds pour les lignes à vérifier : Iris pourra alors dire si le compte est bon."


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
            cancel = _forget_button(self._theme, self._finance, tr("Annuler"))
            return [build_message_card(self._theme, title, text, cancel)]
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
        close = _forget_button(theme, self._finance, tr("Fermer"))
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
        if not self._drafts:
            title = tr("Iris n'est pas sûr des colonnes : vérifie-les")
        elif self._is_all_right():
            title = tr("Tout est lu, et le compte est bon.")
        self._column.addWidget(make_label(title, color=theme.slate_900, size=16, bold=True))
        note = (
            tr("Ta banque a donné ces opérations, et Iris ne les range pas sans toi.")
            if self._is_from_bank
            else tr("Rien n'est encore enregistré.")
        )
        self._column.addWidget(make_paragraph(note, theme.slate_600))
        if self._statement.unread_pages:
            self._column.addWidget(self._unread_pages())
        if self._draft.not_shown:
            self._column.addWidget(self._too_many_accounts())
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
        if self._drafts:
            # Au-dessus des lignes : il se voit sans dérouler tout le relevé.
            self._foot = self._build_foot()
            self._column.addWidget(self._foot)
        if self._draft.shows_columns:
            self._column.addWidget(self._columns())
        # Les comptes se partagent les premières lignes : les autres viennent à la demande.
        packet = max(ROWS_SHOWN // max(len(self._drafts), 1), _LEAST_ROWS)
        for draft, ranks, make_head in self._lists():
            if ranks:
                head = partial(make_head, draft)
                self._column.addWidget(_LinesCard(theme, draft, ranks, packet, head, self._update))
        self._body = swap_widget(self._layout, self._body, body)

    def follow(self) -> None:
        """Refait la page si le livre a changé : des lignes y sont peut-être déjà."""
        if self._compared() != self._known:
            self.show_again()

    def _is_all_right(self) -> bool:
        """Vrai si chaque ligne est lue sans question, et si les soldes le confirment."""
        statement = self._statement
        if statement.unread_pages or self._draft.not_shown:
            return False
        if statement.asks_day_order or statement.asks_if_card:
            return False
        return not self._is_from_bank and all(
            draft.gap == 0 and not draft.waiting and not draft.unreadable for draft in self._drafts
        )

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
            "Dans ce cas, prends plutôt un fichier tableau (Excel ou CSV) sur le site de ta "
            "banque : cherche « Télécharger » ou « Exporter »."
        )
        title = title.format(pages=", ".join(str(page) for page in pages))
        return self._question(title, f"{text} {advice}")

    def _too_many_accounts(self) -> QWidget:
        """Les comptes qui ne sont pas montrés, et ce qu'ils deviennent."""
        shown, rest = len(self._drafts), self._draft.not_shown
        title = tr("Ce fichier a {total} comptes : Iris ne montre que les {shown} premiers.")
        text = counted(
            rest,
            "{n} compte ne sera donc pas enregistré. Importe plutôt un relevé par compte.",
            "{n} comptes ne seront donc pas enregistrés. Importe plutôt un relevé par compte.",
        )
        return self._question(title.format(total=shown + rest, shown=shown), text)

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

    def _day_question(self) -> QWidget:
        """« 03/04 » : le jour d'abord, ou le mois ?"""
        month_first = self._statement.month_first
        answers = _chips(
            self._theme,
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
        # Sans que la question se pose, Iris l'a pris pour de l'argent reçu.
        is_card = self._statement.is_card if self._statement.asks_if_card else False
        answers = _chips(
            self._theme,
            {tr("De l'argent reçu"): False, tr("Des achats"): True},
            is_card,
            self._finance.choose_if_card,
        )
        if is_card is not None:
            title = tr("Montants positifs de ce relevé")
            return make_titled(self._theme, title, line_up(*answers))
        amounts = [
            (operation.label, operation.amount, part.currency or "")
            for part in self._statement.parts
            for operation in part.operations
            if operation.amount
        ]
        # Une carte payée sans achat ce mois-là n'a aucun montant positif.
        first = sorted(amounts, key=lambda line: line[1] < 0)[:_LINES_SHOWN]
        lines = [
            f"{label_text(label)} ({amount_text(amount, currency)})"
            for label, amount, currency in first
        ]
        text = tr(
            "Sur certains relevés de carte, un achat est écrit sans signe moins. Voici des lignes "
            "du tien : {lines}"
        )
        title = tr("Les montants positifs de ce relevé : de l'argent reçu, ou des achats ?")
        return self._question(title, text.format(lines=", ".join(lines)), *answers)

    def _columns(self) -> QWidget:
        """Chaque colonne, ses exemples, et son rôle à choisir."""
        theme = self._theme
        note = tr(
            "Dis à Iris où sont la date, la description et le montant. Il lira ton relevé à "
            "nouveau, sans rien enregistrer."
        )
        card, layout = make_chart_card(theme, tr("À quoi sert chaque colonne ?"), note=note)
        if self._statement.may_be_card:
            layout.addWidget(self._card_question())
        roles = {code: tr(label) for code, label in ROLE_LABELS.items()}
        columns = self._statement.columns
        # D'abord celles qui servent, puis celles où quelque chose est écrit.
        ranks = sorted(
            range(len(columns)),
            key=lambda rank: (columns[rank].role == IGNORED, not columns[rank].samples),
        )
        for rank in sorted(ranks[:_MOST_COLUMNS]):
            column = columns[rank]
            name = column.title or tr("Colonne {n}").format(n=rank + 1)
            choice = make_choice_button(
                theme, roles, self._draft.roles[rank], partial(self._choose_role, rank)
            )
            choice.setAccessibleName(tr("Rôle de la colonne : {name}").format(name=name))
            layout.addWidget(make_line(theme))
            layout.addWidget(make_entry(theme, name, " · ".join(column.samples), "", [choice]))
        if (rest := len(columns) - _MOST_COLUMNS) > 0:
            text = counted(
                rest,
                "{n} autre colonne n'est pas montrée ici : Iris ne s'en sert pas.",
                "{n} autres colonnes ne sont pas montrées ici : Iris ne s'en sert pas.",
            )
            layout.addWidget(make_paragraph(text, theme.slate_600, size=12))
        self._problem = make_paragraph("", theme.red)
        self._problem.hide()
        layout.addWidget(self._problem)
        again = make_button(tr("Lire avec ces colonnes"), bg=theme.teal, fg=theme.white)
        again.clicked.connect(self._read_again)
        cancel = _forget_button(theme, self._finance, tr("Annuler"))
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
        count = sum(draft.added for draft in drafts)
        waiting = sum(len(draft.waiting) for draft in drafts)
        if waiting and self._is_from_bank:
            text = counted(
                waiting,
                "{n} ligne à vérifier est sans réponse : Iris ne te la montrera plus.",
                "{n} lignes à vérifier sont sans réponse : Iris ne te les montrera plus.",
            )
            layout.addWidget(make_paragraph(text, theme.amber_dark))
        elif waiting:
            text = counted(
                waiting,
                "{n} ligne à vérifier est sans réponse : elle ne sera pas enregistrée.",
                "{n} lignes à vérifier sont sans réponse : elles ne seront pas enregistrées.",
            )
            layout.addWidget(make_paragraph(text, theme.amber_dark))
        ready = sum(len(draft.ready) for draft in drafts)
        if 1 < ready < waiting:
            text = tr("{n} d'entre elles n'attendent que ton oui.").format(n=number(ready, 0))
            layout.addWidget(make_paragraph(text, theme.slate_600))
        if erased := sum(draft.erased for draft in drafts):
            text = counted(
                erased,
                "{n} opération sera effacée d'Iris.",
                "{n} opérations seront effacées d'Iris.",
            )
            layout.addWidget(make_paragraph(text, theme.amber_dark, bold=True))
        if unreadable := sum(len(draft.unreadable) for draft in drafts):
            text = counted(
                unreadable,
                "{n} ligne illisible ne sera pas enregistrée.",
                "{n} lignes illisibles ne seront pas enregistrées.",
            )
            layout.addWidget(make_paragraph(text, theme.slate_600))
        is_said = waiting and self._is_from_bank
        if not is_said and any(draft.leaves_lines_out for draft in drafts):
            layout.addWidget(make_paragraph(tr(OTHERS_REMEMBERED), theme.slate_600))
        if problem := self._why_not(count):
            layout.addWidget(make_paragraph(problem, theme.slate_900, bold=True))
        if problem in (tr(ALREADY_SAVED), tr(NOTHING_NEW)):
            close = _forget_button(theme, self._finance, tr("Fermer"))
            layout.addWidget(line_up(close))
            return card
        text = counted(count, "Enregistrer {n} opération", "Enregistrer {n} opérations")
        if not count and self._is_from_bank:
            text = tr("Terminer")
        elif not count and self._has_a_balance():
            text = tr("Enregistrer le solde")
        buttons = []
        if ready > 1:
            # Le bouton le plus visible ne doit pas être celui qui laisse ces lignes de côté.
            keep_text = tr("Garder ces {n} lignes").format(n=number(ready, 0))
            keep = make_button(keep_text, bg=theme.teal, fg=theme.white)
            keep.clicked.connect(self._keep_ready)
            buttons.append(keep)
        if ready > 1 and not problem:
            save = quiet_button(theme, text)
        else:
            # Un bouton sans effet se voit : gris, avec la raison juste au-dessus.
            save = make_button(
                text,
                bg=theme.slate_100 if problem else theme.teal,
                fg=theme.slate_500 if problem else theme.white,
            )
        save.setEnabled(not problem)
        save.clicked.connect(lambda: self._on_save(self._draft.choices()))
        buttons += [save, _forget_button(theme, self._finance, tr("Annuler"))]
        if self._statement.columns and not self._draft.shows_columns:
            columns = quiet_button(theme, tr("Iris a mal lu ?"))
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
        if count or self._is_from_bank or self._has_a_balance():
            return ""
        is_known = any(draft.part.operations for draft in self._drafts) and all(
            draft.has_nothing_new for draft in self._drafts
        )
        if not is_known:
            return tr(NOTHING_KEPT)
        return tr(NOTHING_NEW if any(draft.refused for draft in self._drafts) else ALREADY_SAVED)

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

    # ─── Les lignes ───────────────────────────────────────────────────────────

    def _lists(self) -> list[tuple[PartDraft, Sequence[int], Callable[[PartDraft], QWidget]]]:
        """Les lignes de chaque compte et leur titre : ce qui attend une réponse vient d'abord."""
        drafts, make_head = self._drafts, self._to_check_head
        return [
            *(
                # Celles qui ont déjà leur réponse passent après : les autres s'y cacheraient.
                (draft, sorted(draft.to_check, key=draft.is_waiting, reverse=True), make_head)
                for draft in drafts
            ),
            *((draft, draft.unreadable, self._unreadable_head) for draft in drafts),
            *((draft, draft.sure, self._sure_head) for draft in drafts),
            *((draft, draft.refused, self._refused_head) for draft in drafts),
        ]

    def _to_check_head(self, draft: PartDraft) -> QWidget:
        """Combien de lignes attendent une réponse, et laquelle."""
        ranks, waiting = draft.to_check, draft.waiting
        if not waiting:
            title = counted(len(ranks), "{n} ligne vérifiée", "{n} lignes vérifiées")
            return self._head(draft, ranks, title)
        title = counted(len(waiting), "{n} ligne à vérifier", "{n} lignes à vérifier")
        advice = []
        if any(map(draft.asks_amount, waiting)):
            advice.append(tr("Choisis le bon montant."))
        if any(map(draft.asks_side, waiting)):
            advice.append(tr("Dis si cet argent entre ou sort."))
        # Une opération que la banque ne donne plus est déjà active : sa ligne dit quoi en faire.
        ready = [i for i in waiting if draft.can_keep(i) and draft.known[i] != GONE]
        # Celle qui ressemble à une autre aussi : juste, elle est peut-être déjà enregistrée.
        if any(draft.known[index] not in KNOWN_TEXTS for index in ready):
            advice.append(
                counted(
                    len(ready),
                    "Compare avec le site de ta banque, et active-la si elle est juste.",
                    "Compare avec le site de ta banque, et active celles qui sont justes.",
                )
                if draft.is_from_bank
                else counted(
                    len(ready),
                    "Compare avec ton relevé, et active-la si elle est juste.",
                    "Compare avec ton relevé, et active celles qui sont justes.",
                )
            )
        return self._head(draft, ranks, title, " ".join(advice), self._theme.amber_dark)

    def _unreadable_head(self, draft: PartDraft) -> QWidget:
        ranks = draft.unreadable
        title = counted(len(ranks), "{n} ligne illisible", "{n} lignes illisibles")
        return self._head(draft, ranks, title)

    def _sure_head(self, draft: PartDraft) -> QWidget:
        ranks = draft.sure
        title = counted(len(ranks), "{n} ligne bien lue", "{n} lignes bien lues")
        note = counted(
            len(ranks),
            "Elle sera enregistrée. Désactive-la si tu n'en veux pas.",
            "Elles seront enregistrées. Désactive celles dont tu ne veux pas.",
        )
        return self._head(draft, ranks, title, note)

    def _refused_head(self, draft: PartDraft) -> QWidget:
        ranks = draft.refused
        title = counted(len(ranks), "{n} ligne déjà écartée", "{n} lignes déjà écartées")
        return self._head(draft, ranks, title, behind=draft.left_behind)

    def _head(
        self,
        draft: PartDraft,
        ranks: Sequence[int],
        title: str,
        note: str = "",
        color: str = "",
        behind: Sequence[int] = (),
    ) -> QWidget:
        """Titre d'une liste. Un seul clic y répond pour toutes ses lignes qui se ressemblent.

        Args:
            draft: Ce que la personne décide pour ce compte.
            ranks: Rang de ces lignes.
            title: Ce qu'elles sont.
            note: Ce qu'il faut en faire.
            color: Couleur du titre, celle du texte sans elle.
            behind: Rang de celles, écartées la fois d'avant, à reprendre toutes ensemble.
        """
        theme, name = self._theme, draft.part.name or draft.part.currency
        if name and len(self._drafts) > 1:
            title = f"{name} · {title}"
        head = QWidget()
        column = make_column(head, 10)
        column.addWidget(make_paragraph(title, color or theme.slate_900, size=14, bold=True))
        if note:
            column.addWidget(make_paragraph(note, theme.slate_600, size=12))
        answers: list[QPushButton] = []
        if sum(map(draft.has_no_side, ranks)) > 1:
            answers += _chips(
                theme,
                {tr("Tout cet argent sort"): False, tr("Tout cet argent entre"): True},
                draft.shared_side(ranks),
                partial(self._choose_every_side, draft, ranks),
            )
        if len(behind) > 1:
            text = tr("Reprendre ces {n} lignes").format(n=number(len(behind), 0))
            take = quiet_button(theme, text)
            take.clicked.connect(lambda: self._take_back(draft, behind))
            answers.append(take)
        if answers:
            column.addWidget(line_up(*answers))
        return head

    def _choose_every_side(self, draft: PartDraft, ranks: Sequence[int], comes_in: bool) -> None:
        """Donne le même sens à toutes les lignes qui n'en ont pas, comme sur un relevé de carte."""
        draft.choose_every_side(ranks, comes_in=comes_in)
        self.show_again()

    def _keep_ready(self) -> None:
        """Garde d'un seul coup toutes les lignes qui n'attendent que cela."""
        for draft in self._drafts:
            draft.keep_all(draft.ready)
        self.show_again()

    def _take_back(self, draft: PartDraft, ranks: Sequence[int]) -> None:
        """Garde d'un seul coup des lignes écartées la fois d'avant."""
        draft.keep_all(ranks)
        self.show_again()


def _chips(
    theme: Theme, texts: Mapping[str, bool], chosen: bool | None, choose: Callable[[bool], None]
) -> list[QPushButton]:
    """Les réponses à une question. Une fois donnée, elle se voit encore, et peut changer.

    Args:
        theme: Thème actif.
        texts: Chaque réponse, et ce qu'elle veut dire.
        chosen: Celle de la personne, `None` si elle ne l'a pas encore donnée.
        choose: Appelé avec sa réponse.
    """
    chips = []
    for text, answer in texts.items():
        chip = make_chip(theme, text, chosen is answer)
        chip.clicked.connect(lambda _=False, answer=answer: choose(answer))
        chips.append(chip)
    return chips


def _forget_button(theme: Theme, finance: FinanceControls, text: str) -> QPushButton:
    """« Annuler » ou « Fermer » : oublie le fichier, sans rien enregistrer."""
    button = quiet_button(theme, text)
    button.clicked.connect(lambda: finance.forget_file())
    return button


class _PartCard(Card):
    """Un compte du relevé : où l'enregistrer, et ses totaux."""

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
        """Recompte les totaux, après une réponse sur le montant ou le sens d'une ligne."""
        self._totals = swap_widget(self._layout, self._totals, self._build_totals())

    def _build_totals(self) -> QWidget:
        """Ce que le relevé contient, à comparer avec celui de la banque."""
        theme, draft, part = self._theme, self._draft, self._draft.part
        box = QWidget()
        column = make_column(box, 8)
        lines = range(len(part.operations))
        ranks = [index for index in lines if draft.is_counted(index)]
        amounts = [draft.amount(index) for index in ranks if not draft.is_unknown(index)]
        known = [amount for amount in amounts if amount is not None]
        came = sum((amount for amount in known if amount > 0), Decimal(0))
        went = sum((amount for amount in known if amount < 0), Decimal(0))
        days = [operation.day for operation in part.operations if operation.day is not None]
        currency, gap = draft.shown_currency, draft.gap
        figures = [
            Figure(tr("Opérations"), number(len(ranks), 0), note=_period(days)),
            Figure(tr("Argent entré"), amount_text(came, currency, signed=True)),
            Figure(tr("Argent sorti"), amount_text(went, currency)),
        ]
        cards = [make_figure_card(theme, figure) for figure in figures]
        # En orange : ce qui manque n'est pas un chiffre comme les autres.
        ink = replace(theme, slate_900=theme.amber_dark) if gap else theme
        cards.append(make_figure_card(ink, self._check(currency, gap)))
        column.addWidget(make_row(*cards))
        if doubt := self._doubt(gap):
            color = theme.amber_dark if gap else theme.slate_600
            column.addWidget(make_paragraph(tr(doubt), color, size=12))
        for note in self._left_out(ranks, len(amounts) - len(known)):
            column.addWidget(make_paragraph(note, theme.slate_600, size=12))
        return box

    def _left_out(self, ranks: Sequence[int], unreadable: int) -> list[str]:
        """Ce que ces totaux ne comptent pas, et pourquoi.

        Args:
            ranks: Rangs de ses lignes, sans celles qui sont peut-être un solde.
            unreadable: Combien d'entre elles ont un montant illisible.
        """
        draft, notes = self._draft, []
        saved, skipped = draft.saved, draft.part.skipped
        no_side = sum(map(draft.asks_side, ranks))
        # Une ligne sans sens ni montant sûr ne se compte pas deux fois.
        unsure = sum(map(draft.is_unknown, ranks)) - no_side
        everything = range(len(draft.part.operations))
        if balances := sum(draft.may_be_balance(i) and i not in ranks for i in everything):
            notes.append(
                counted(
                    balances,
                    "{n} ligne n'est pas comptée ici : c'est peut-être un solde.",
                    "{n} lignes ne sont pas comptées ici : ce sont peut-être des soldes.",
                )
            )
        if unreadable:
            notes.append(
                counted(
                    unreadable,
                    "{n} montant illisible n'est pas compté dans ces totaux.",
                    "{n} montants illisibles ne sont pas comptés dans ces totaux.",
                )
            )
        if no_side:
            notes.append(
                counted(
                    no_side,
                    "{n} ligne n'est pas comptée ici : le relevé ne dit pas si l'argent entre ou "
                    "sort.",
                    "{n} lignes ne sont pas comptées ici : le relevé ne dit pas si l'argent entre "
                    "ou sort.",
                )
            )
        if unsure:
            notes.append(
                counted(
                    unsure,
                    "{n} ligne n'est pas comptée ici : elle a deux montants possibles.",
                    "{n} lignes ne sont pas comptées ici : elles ont deux montants possibles.",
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

    def _doubt(self, gap: Decimal | None) -> str:
        """Pourquoi le compte n'est pas bon, ou pourquoi Iris n'en sait rien."""
        draft = self._draft
        if draft.is_from_bank or gap == 0:
            return ""
        if gap:
            return CHECK_TEXTS[WRONG]
        if draft.part.check == IMPOSSIBLE:
            return CHECK_TEXTS[IMPOSSIBLE]
        # Le relevé a ses deux soldes : il ne manque que des réponses. Une ligne déjà enregistrée
        # n'en attend plus.
        return ANSWERS_FIRST if any(map(draft.is_unknown, draft.to_check)) else ""

    def _check(self, currency: str, gap: Decimal | None) -> Figure:
        """Le compte est bon ? Oui, il manque tant, ou rien ne permet de le dire."""
        part, title = self._draft.part, tr("Le compte est bon ?")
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
        if gap is None:
            return Figure(title, tr("Impossible à dire"), note=note)
        if gap:
            return Figure(tr("Il manque"), amount_text(abs(gap), currency), note=note)
        return Figure(title, tr("Oui"), note=note, info=tr(CHECK_TEXTS[RIGHT]))


def _period(days: Sequence[date]) -> str:
    """Du premier au dernier de ces jours, vide s'il n'y en a aucun."""
    if not days:
        return ""
    first, last = long_date(min(days)), long_date(max(days))
    if first == last:
        return tr("le {day}").format(day=first)
    return tr("du {first} au {last}").format(first=first, last=last)


class _LinesCard(Card):
    """Des lignes d'un compte. Leur titre suit les réponses."""

    def __init__(
        self,
        theme: Theme,
        draft: PartDraft,
        ranks: Sequence[int],
        packet: int,
        make_head: Callable[[], QWidget],
        on_change: Callable[[], None],
    ) -> None:
        """Construit les premières lignes : les suivantes attendent d'être demandées.

        Args:
            theme: Thème actif.
            draft: Ce que la personne décide pour ce compte.
            ranks: Rang de ces lignes dans le relevé.
            packet: Combien en montrer d'abord, puis à chaque demande.
            make_head: Construit leur titre, refait après chaque réponse.
            on_change: Appelé quand ce qui sera enregistré change.
        """
        super().__init__(bg=theme.bg_card, border=theme.border_card, shadow=False)
        self._make_head, self._on_change = make_head, on_change
        self._layout = fill_card(self)
        self._head = make_head()
        self._layout.addWidget(self._head)
        self._layout.addWidget(
            PagedList(theme, ranks, lambda index: _Line(theme, draft, index, self._update), packet)
        )

    def _update(self) -> None:
        self._head = swap_widget(self._layout, self._head, self._make_head())
        self._on_change()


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
        body = QWidget()
        around = make_column(body, 10)
        around.addWidget(make_line(theme))
        row = QHBoxLayout()
        row.setSpacing(12)
        around.addLayout(row)
        if draft.can_keep(index):
            switch: QWidget = make_toggle(theme, draft.is_kept(index), self._keep)
            name = label_text(draft.part.operations[index].label)
            switch.setAccessibleName(tr("Garder {name}").format(name=name))
        else:
            switch = QWidget()
            switch.setFixedWidth(_SWITCH_PX)
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignTop)
        self._column = QVBoxLayout()
        self._column.setSpacing(6)
        row.addLayout(self._column, 1)
        self._text = self._build_text()
        self._column.addWidget(self._text)
        if draft.has_two_amounts(index):
            amounts = {
                self._written(draft.amount_read(index, is_other=is_other)): is_other
                for is_other in (False, True)
            }
            answers = _chips(theme, amounts, draft.is_other(index), self._choose_amount)
            self._column.addWidget(line_up(*answers))
        if draft.can_turn(index):
            texts = {tr("L'argent sort"): False, tr("L'argent entre"): True}
            sides = _chips(theme, texts, draft.side(index), self._choose_side)
            self._column.addWidget(line_up(*sides))
        return body

    def _build_text(self) -> QWidget:
        """L'opération, et pourquoi la vérifier : en orange tant qu'elle attend une réponse."""
        theme, draft, index = self._theme, self._draft, self._index
        operation = draft.part.operations[index]
        box = QWidget()
        column = make_column(box, 6)
        day = tr("date illisible") if operation.day is None else long_date(operation.day)
        # Rien tant qu'il y a le choix : le premier des deux passerait pour le bon.
        amount = "" if draft.asks_amount(index) else self._written(draft.amount(index))
        column.addWidget(make_entry(theme, label_text(operation.label), day, amount))
        doubts = [doubt for doubt in operation.doubts if doubt != NO_SIGN or draft.asks_side(index)]
        reasons = [DOUBT_TEXTS[doubt] for doubt in doubts]
        if (known := draft.known[index]) in KNOWN_TEXTS:
            reasons.append(KNOWN_TEXTS[known])
        color = theme.amber_dark if draft.is_waiting(index) else theme.slate_600
        for reason in reasons:
            column.addWidget(make_paragraph(tr(reason), color, size=12))
        return box

    def _written(self, amount: Decimal | None) -> str:
        """Un montant de cette ligne, avec son signe si la personne ou le relevé le dit."""
        currency = self._draft.shown_currency
        if amount is None:
            return tr("montant illisible")
        if self._draft.asks_side(self._index):
            return amount_text(abs(amount), currency)
        return amount_text(amount, currency, signed=True)

    def _choose_side(self, comes_in: bool) -> None:
        self._draft.choose_side(self._index, comes_in=comes_in)
        self._show_again()

    def _choose_amount(self, is_other: bool) -> None:
        self._draft.choose_amount(self._index, is_other=is_other)
        self._show_again()

    def _show_again(self) -> None:
        self._body = swap_widget(self._layout, self._body, self._build())
        self._on_change()

    def _keep(self, is_kept: bool) -> None:
        self._draft.keep(self._index, is_kept)
        # Seulement le texte : refait lui aussi, le bouton perdrait le clavier.
        self._text = swap_widget(self._column, self._text, self._build_text())
        self._on_change()
