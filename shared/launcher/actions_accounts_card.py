"""Carte « Mes comptes » d'Autonomous Actions : d'où viennent les contacts, Google ou iCloud."""

from __future__ import annotations

from PySide6.QtCore import QLocale, QTime, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from shared.actions import MAX_SHORT_CHARS
from shared.contact_accounts import (
    ContactAccount,
    ContactAccountControls,
    ContactAccountProblem,
    ContactAccountStatus,
    ContactSource,
)
from shared.i18n import long_date, tr, translator
from shared.launcher.actions_fields import Cell, make_main_button, make_plain_button
from shared.launcher.confirm_dialog import confirm
from shared.launcher.fit_row import FitRow
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_line,
    make_paragraph,
    make_text_field,
    scroll_to,
    swap_widget,
)
from shared.ui_theme.theme import Theme

_APPLE_PAGE = "https://account.apple.com/"
_BUSY = (ContactAccountStatus.SIGNING_IN, ContactAccountStatus.READING)

SOURCE_NAMES = {ContactSource.GOOGLE: "Google", ContactSource.ICLOUD: "iCloud"}
# Textes sources en français, à traduire avec `tr()`.
ABOUT = (
    "Iris lit tes contacts, sans rien changer dans ton compte. La liste est chiffrée sur ce PC et "
    "ne part jamais à l'IA."
)
SOURCE_HINTS = {
    ContactSource.GOOGLE: "Pour Gmail ou un téléphone Android.",
    ContactSource.ICLOUD: "Pour un iPhone.",
}
CONNECT_TEXTS = {
    ContactSource.GOOGLE: "Connecter Google",
    ContactSource.ICLOUD: "Connecter iCloud",
}
BUSY_TEXTS = {
    ContactAccountStatus.SIGNING_IN: "Termine la connexion dans ton navigateur.",
    ContactAccountStatus.READING: "Iris lit tes contacts…",
}
NOT_READ = "Connecté, contacts pas encore lus."
PROBLEM_TEXTS = {
    ContactAccountProblem.REFUSED: "La connexion n'a pas été acceptée.",
    ContactAccountProblem.MISSING_ACCESS: (
        "Google n'a pas donné l'accès à tes contacts. Recommence, et accepte-le."
    ),
    ContactAccountProblem.NOT_ALLOWED: (
        "Google ne laisse pas encore Iris lire tes contacts. Tu n'y es pour rien : réessaie dans "
        "quelques jours."
    ),
    ContactAccountProblem.SIGNED_OUT: "L'accès a expiré ou a été retiré. Reconnecte-toi.",
    ContactAccountProblem.UNREACHABLE: (
        "Pas de réponse pour l'instant. Vérifie ta connexion Internet, puis réessaie."
    ),
    ContactAccountProblem.WRONG_ADDRESS: "Vérifie ton adresse Apple, comme prenom@icloud.com.",
    ContactAccountProblem.WRONG_FORM: (
        "Ce n'est pas un mot de passe pour application : Apple en donne un de seize lettres, comme "
        "abcd-efgh-ijkl-mnop. N'écris jamais ici ton mot de passe habituel."
    ),
    ContactAccountProblem.NOT_KEPT: (
        "Iris n'a pas pu enregistrer ces contacts sur ce PC. Réessaie."
    ),
    ContactAccountProblem.NOT_REMOVED: ("Iris n'a pas pu retirer ces contacts de ce PC. Réessaie."),
}
APPLE_REFUSED = (
    "Apple refuse cette adresse ou ce mot de passe. Vérifie-les, ou crée un nouveau mot de passe "
    "pour application."
)
APPLE_INTRO = "Apple demande un mot de passe à part, fait pour Iris. Il se crée en trois étapes :"
APPLE_STEPS = (
    "Ouvre account.apple.com et connecte-toi.",
    "Dans « Connexion et sécurité », choisis « Mots de passe pour applications », puis génère un "
    "mot de passe. Appelle-le Iris.",
    "Copie ici les seize lettres qu'Apple affiche.",
)
DISCONNECT_TEXTS = {
    ContactSource.GOOGLE: (
        "Déconnecter Google ? Iris oublie cet accès, et retire de ce PC les contacts qui en "
        "viennent. Dans ton compte, rien ne change."
    ),
    ContactSource.ICLOUD: (
        "Déconnecter iCloud ? Iris oublie cet accès, et retire de ce PC les contacts qui en "
        "viennent. Dans ton compte, rien ne change. Tu peux aussi supprimer le mot de passe créé "
        "pour Iris, sur account.apple.com."
    ),
}


class ContactAccountsCard(Card):
    """Les comptes, et le formulaire qui connecte iCloud."""

    def __init__(self, theme: Theme, accounts: ContactAccountControls) -> None:
        """Construit la carte.

        Args:
            theme: Thème actif.
            accounts: Les comptes.
        """
        super().__init__(bg=theme.bg_card, border=theme.border_card, shadow=False)
        self._theme, self._accounts = theme, accounts
        self._layout = fill_card(self, spacing=12)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(make_paragraph(tr("Mes comptes"), theme.slate_900, size=15, bold=True))
        head.addWidget(make_paragraph(tr(ABOUT), theme.slate_500, size=12))
        self._layout.addLayout(head)
        self._form: _AppleForm | None = None
        self._rows = self._build_rows()
        self._layout.addWidget(self._rows)
        accounts.changed.connect(self._refresh)

    def _refresh(self) -> None:
        if self._form is not None:
            apple = self._of(ContactSource.ICLOUD)
            self._form.follow(apple)
            is_accepted = apple.problem in (None, ContactAccountProblem.NOT_KEPT)
            if apple.status is ContactAccountStatus.CONNECTED and is_accepted:
                self._close_form()
        self._rows = swap_widget(self._layout, self._rows, self._build_rows())

    def _of(self, source: ContactSource) -> ContactAccount:
        return next(one for one in self._accounts.accounts() if one.source is source)

    # ─── Une ligne par compte ─────────────────────────────────────────────────

    def _build_rows(self) -> QWidget:
        rows = QWidget()
        column = QVBoxLayout(rows)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        for account in self._accounts.accounts():
            column.addWidget(make_line(self._theme))
            column.addLayout(self._build_row(account))
        return rows

    def _build_row(self, account: ContactAccount) -> QHBoxLayout:
        theme = self._theme
        row = QHBoxLayout()
        row.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        name = SOURCE_NAMES[account.source]
        texts.addWidget(make_paragraph(name, theme.slate_900, bold=True))
        texts.addWidget(make_paragraph(_state_text(account), theme.slate_600, size=12))
        # Le formulaire ouvert le dit lui-même, à côté de ce qu'il faut corriger.
        is_said_below = account.source is ContactSource.ICLOUD and self._form is not None
        if account.problem is not None and not is_said_below:
            texts.addWidget(make_paragraph(_problem_text(account), theme.red, size=12))
        row.addLayout(texts, 1)
        for button in self._build_buttons(account):
            button.setAccessibleName(f"{button.text()} : {name}")
            row.addWidget(button)
        return row

    def _build_buttons(self, account: ContactAccount) -> list[QPushButton]:
        theme, source, accounts = self._theme, account.source, self._accounts
        if account.status in _BUSY:
            cancel = make_plain_button(theme, tr("Annuler"))
            cancel.clicked.connect(lambda: accounts.cancel(source))
            return [cancel]
        if account.status is ContactAccountStatus.ABSENT:
            if self._form is not None and source is ContactSource.ICLOUD:
                return []
            connect = make_main_button(theme, tr(CONNECT_TEXTS[source]))
            connect.clicked.connect(lambda: self._connect(source))
            return [connect]
        if _must_sign_in(account):
            again = make_plain_button(theme, tr("Se reconnecter"))
            again.clicked.connect(lambda: self._connect(source))
        else:
            again = make_plain_button(theme, tr("Mettre à jour"))
            again.clicked.connect(lambda: accounts.refresh(source))
        leave = make_plain_button(theme, tr("Se déconnecter"))
        leave.clicked.connect(lambda: self._disconnect(source))
        return [again, leave]

    def _connect(self, source: ContactSource) -> None:
        if source is ContactSource.GOOGLE:
            self._accounts.connect_google()
        else:
            self._open_form()

    def _disconnect(self, source: ContactSource) -> None:
        action = tr("Se déconnecter")
        if confirm(self, action, tr(DISCONNECT_TEXTS[source]), action):
            if source is ContactSource.ICLOUD:
                self._close_form()
            self._accounts.disconnect_from(source)

    # ─── iCloud ───────────────────────────────────────────────────────────────

    def _open_form(self) -> None:
        if self._form is None:
            self._form = _AppleForm(self._theme, self._accounts)
            self._form.closed.connect(self._give_up)
            self._layout.addWidget(self._form)
            self._refresh()
        self._form.start_writing()
        scroll_to(self._form)

    def _give_up(self) -> None:
        self._close_form()
        # Aussi quand rien n'est en cours : ce qui n'allait pas dans le formulaire s'en va avec lui.
        self._accounts.cancel(ContactSource.ICLOUD)

    def _close_form(self) -> None:
        if self._form is None:
            return
        # Le mot de passe s'en va avec lui.
        self._form.clear()
        self._layout.removeWidget(self._form)
        self._form.hide()
        self._form.deleteLater()
        self._form = None


class _AppleForm(QWidget):
    """Comment créer le mot de passe pour application, et où le coller."""

    closed = Signal()

    def __init__(self, theme: Theme, accounts: ContactAccountControls) -> None:
        super().__init__()
        self._accounts = accounts
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(make_line(theme))
        steps = QVBoxLayout()
        steps.setSpacing(4)
        steps.addWidget(make_paragraph(tr(APPLE_INTRO), theme.slate_900))
        for number, step in enumerate(APPLE_STEPS, 1):
            steps.addWidget(make_paragraph(f"{number}. {tr(step)}", theme.slate_600))
        column.addLayout(steps)
        page = make_plain_button(theme, tr("Ouvrir account.apple.com"))
        page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(_APPLE_PAGE)))
        column.addLayout(_left(page))
        self._address, self._password = (make_text_field(theme, MAX_SHORT_CHARS) for _ in range(2))
        self._address.setPlaceholderText(tr("prenom@icloud.com"))
        self._password.setPlaceholderText("abcd-efgh-ijkl-mnop")
        self._password.setEchoMode(QLineEdit.EchoMode.Password)
        fields = FitRow(12)
        fields.addWidget(Cell(theme, tr("Adresse de ton compte Apple"), self._address))
        fields.addWidget(Cell(theme, tr("Mot de passe pour application"), self._password))
        column.addLayout(fields)
        self._problem = make_paragraph("", theme.red)
        self._problem.hide()
        column.addWidget(self._problem)
        self._send = make_main_button(theme, tr("Se connecter"))
        self._send.clicked.connect(self._connect)
        cancel = make_plain_button(theme, tr("Annuler"))
        cancel.clicked.connect(lambda: self.closed.emit())
        column.addLayout(_left(self._send, cancel))
        for field in (self._address, self._password):
            field.returnPressed.connect(self._connect)

    def start_writing(self) -> None:
        """Met le clavier dans le premier champ."""
        self._address.setFocus()

    def clear(self) -> None:
        """Oublie ce qui est tapé."""
        self._password.clear()
        self._address.clear()

    def follow(self, account: ContactAccount) -> None:
        """Dit ce qui n'a pas marché, sans effacer ce qui est tapé."""
        is_waiting = account.status in _BUSY
        self._send.setEnabled(not is_waiting)
        self._problem.setText(_problem_text(account))
        self._problem.setVisible(account.problem is not None)

    def _connect(self) -> None:
        if self._send.isEnabled():
            self._accounts.connect_icloud(self._address.text(), self._password.text())


def _left(*buttons: QPushButton) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    for button in buttons:
        row.addWidget(button)
    row.addStretch(1)
    return row


def _must_sign_in(account: ContactAccount) -> bool:
    is_refused = account.problem is ContactAccountProblem.SIGNED_OUT
    return is_refused or account.status is ContactAccountStatus.EXPIRED


def _state_text(account: ContactAccount) -> str:
    if account.status in BUSY_TEXTS:
        return tr(BUSY_TEXTS[account.status])
    if account.status is ContactAccountStatus.ABSENT:
        return tr(SOURCE_HINTS[account.source])
    if account.read_at is None:
        return tr(NOT_READ)
    at = QLocale(translator.language).toString(
        QTime(account.read_at.hour, account.read_at.minute), QLocale.FormatType.ShortFormat
    )
    return tr("Contacts : {n} · lus le {day} à {time}").format(
        n=account.count, day=long_date(account.read_at), time=at
    )


def _problem_text(account: ContactAccount) -> str:
    if account.problem is None:
        return ""
    is_refused = account.problem is ContactAccountProblem.SIGNED_OUT
    if is_refused and account.source is ContactSource.ICLOUD:
        return tr(APPLE_REFUSED)
    return tr(PROBLEM_TEXTS[account.problem])
