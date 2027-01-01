"""Carte « Connexion à ta banque », pour qui a sa propre clé : l'accord, puis les banques."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from functools import partial

from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from shared.bookkeeping import ConnectedBank
from shared.i18n import long_date, tr
from shared.launcher.confirm_dialog import confirm
from shared.launcher.country_names import country_of
from shared.launcher.dashboard import make_chart_card
from shared.launcher.finance_controls import BankControls
from shared.launcher.finance_page import (
    UNANSWERED,
    button_name,
    line_up,
    make_column,
    make_entry,
    make_question_button,
    make_titled,
    quiet_button,
)
from shared.launcher.finance_words import (
    BANK_AGREEMENT,
    BANK_MAY_BE_OPEN,
    BANK_PROBLEM_TEXTS,
    BANK_TITLE,
    counted,
    when_text,
)
from shared.launcher.widgets import (
    build_message_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
    swap_widget,
)
from shared.table_cells import simple_text
from shared.ui_theme.theme import Theme

# Espace économique européen : une banque y laisse lire un compte à qui son client l'a permis.
_COUNTRIES = (
    *("AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IS", "IE"),
    *("IT", "LV", "LI", "LT", "LU", "MT", "NL", "NO", "PL", "PT", "RO", "SK", "SI", "ES", "SE"),
)
_IDLE, _ASKING, _WAITING = "idle", "asking", "waiting"
_EXPIRED = "expired"
# La liste des banques d'un pays n'est pas venue : la redemander peut suffire.
_NO_ANSWER = ("unreachable", "service_down")
# Un pays a parfois plus de cent banques : les premières qui conviennent, puis un nom à taper.
_BANKS_SHOWN = 8
_RENEW_BEFORE = timedelta(days=7)
_NAME_PX, _ADDRESS_PX = 260, 420
_LONGEST_NAME, _LONGEST_ADDRESS = 60, 2_000
_RENEW = "Renouvelle ton accord pour qu'Iris continue à lire tes comptes."
# Elle ne donne tout l'historique que juste après l'accord, et Iris n'enregistre rien sans réponse.
_BEFORE_CLOSING = (
    "Fais-le avant de fermer Iris : ta banque ne redonnera peut-être pas les opérations les plus "
    "anciennes."
)
_WHAT_TO_DO = (
    "Donne ton accord sur la page de ta banque, qui vient de s'ouvrir dans ton navigateur. À la "
    "fin, il arrive sur une page qui ne s'affiche pas : c'est normal. Copie son adresse, tout en "
    "haut du navigateur, et colle-la ici."
)


def build_bank_card(theme: Theme, connection: BankControls, today: date) -> QWidget:
    """Les banques connectées, et de quoi en connecter une.

    Args:
        theme: Thème actif.
        connection: La connexion du module.
        today: Date du jour.
    """
    is_allowed = connection.is_allowed
    note = tr("Iris relit tes comptes deux fois par jour, tant qu'il est ouvert.")
    card, layout = make_chart_card(theme, tr(BANK_TITLE), note=note if is_allowed else "")
    names = _names(connection.links)
    for bank in connection.links:
        layout.addWidget(make_line(theme))
        layout.addWidget(_BankRow(theme, connection, bank, names[bank.key], today))
    if connection.links and is_allowed:
        layout.addWidget(make_line(theme))
        # Pas au-dessus d'un accord en cours : c'est peut-être celui d'une banque déjà connectée.
        if connection.step == _IDLE:
            text = tr("Connecter une autre banque")
            layout.addWidget(make_label(text, color=theme.slate_900, size=13, bold=True))
    if connection.may_be_open:
        layout.addWidget(make_paragraph(tr(BANK_MAY_BE_OPEN), theme.red))
    if connection.problem:
        layout.addWidget(make_paragraph(tr(BANK_PROBLEM_TEXTS[connection.problem]), theme.red))
    if not is_allowed:
        _add_agreement(theme, connection, layout)
    elif connection.step == _IDLE:
        _add_choice(theme, connection, layout)
    elif connection.step == _WAITING:
        _add_address(theme, connection, layout)
    else:
        is_asking = connection.step == _ASKING
        text = tr("Un instant…") if is_asking else tr("Iris lit tes comptes…")
        layout.addWidget(make_paragraph(text, theme.slate_600))
    return card


def build_bank_notice(
    theme: Theme, connection: BankControls, today: date, on_open: Callable[[], None]
) -> QWidget | None:
    """Prévient qu'une banque attend la personne, `None` si aucune ne l'attend.

    Args:
        theme: Thème actif.
        connection: La connexion du module.
        today: Date du jour.
        on_open: Montre `build_bank_card`, où elle peut répondre.
    """
    names, lines = _names(connection.links), []
    for bank in connection.links:
        if text := _waiting_text(bank) or (tr(_RENEW) if _is_ending(bank, today) else ""):
            lines.append(tr("{name} : {state}").format(name=names[bank.key], state=text))
    if not lines:
        return None
    see = quiet_button(theme, tr("Voir"))
    see.clicked.connect(lambda: on_open())
    title = tr("Iris a besoin de toi pour ta banque")
    return build_message_card(theme, title, "\n".join(lines), see)


def _names(links: Sequence[ConnectedBank]) -> dict[str, str]:
    """Le nom de chaque connexion : celui de la banque, et son pays si une autre a le même."""
    alike = Counter(bank.name for bank in links)
    return {
        bank.key: f"{bank.name} ({country_of(bank.country)})" if alike[bank.name] > 1 else bank.name
        for bank in links
    }


def _waiting_text(bank: ConnectedBank) -> str:
    """Ce que la banque a donné et qu'Iris n'a pas rangé seul. Vide s'il ne reste rien."""
    accounts, lines = bank.new_accounts, bank.to_check
    texts = [
        counted(accounts, "{n} nouveau compte à ajouter", "{n} nouveaux comptes à ajouter")
        if accounts
        else "",
        counted(lines, "{n} opération à vérifier", "{n} opérations à vérifier") if lines else "",
    ]
    return " · ".join(filter(None, texts))


def _is_ending(bank: ConnectedBank, today: date) -> bool:
    """Vrai si l'accord de la personne est fini, ou finit bientôt."""
    return bank.problem == _EXPIRED or bank.until - today <= _RENEW_BEFORE


def _until_text(bank: ConnectedBank, today: date) -> str:
    """Jusqu'à quand Iris peut lire les comptes de cette banque."""
    if bank.problem == _EXPIRED and bank.until > today:
        # Retiré chez la banque, avant son dernier jour.
        return tr("Iris ne peut plus lire")
    is_over = bank.problem == _EXPIRED or bank.until < today
    text = tr("Iris pouvait lire jusqu'au {day}" if is_over else "Iris peut lire jusqu'au {day}")
    return text.format(day=long_date(bank.until))


def _add_agreement(theme: Theme, connection: BankControls, layout: QVBoxLayout) -> None:
    """Ce qui se passera, avant de demander l'accord."""
    layout.addWidget(make_paragraph(tr(BANK_AGREEMENT), theme.slate_600))
    accept = make_button(tr("J'accepte"), bg=theme.teal, fg=theme.white)
    accept.clicked.connect(lambda: connection.set_allowed(True))
    layout.addWidget(line_up(accept))
    text = tr("Tu peux changer d'avis quand tu veux, dans « Consentements ».")
    layout.addWidget(make_paragraph(text, theme.slate_500, size=12))


def _add_choice(theme: Theme, connection: BankControls, layout: QVBoxLayout) -> None:
    """Le pays, puis la banque."""
    if connection.problem in _NO_ANSWER and connection.country and not connection.banks:
        again = quiet_button(theme, tr("Réessayer"))
        again.clicked.connect(lambda: connection.look_up(connection.country))
        layout.addWidget(line_up(again))
    countries = {code: country_of(code) for code in _COUNTRIES}
    names = dict(sorted(countries.items(), key=lambda item: simple_text(item[1])))
    title = tr("Pays de ta banque")
    country = make_question_button(
        theme, names, connection.country or UNANSWERED, title, connection.look_up
    )
    layout.addWidget(line_up(make_titled(theme, title, country)))
    if connection.banks:
        layout.addWidget(_BankSearch(theme, connection))


def _add_address(theme: Theme, connection: BankControls, layout: QVBoxLayout) -> None:
    """Ce que la personne doit faire dans son navigateur, et où coller l'adresse de la fin."""
    layout.addWidget(make_paragraph(tr(_WHAT_TO_DO), theme.slate_700))
    title = tr("Adresse de la dernière page")
    address = make_text_field(theme, _LONGEST_ADDRESS)
    address.setFixedWidth(_ADDRESS_PX)
    address.setAccessibleName(title)
    address.returnPressed.connect(lambda: connection.finish(address.text()))
    layout.addWidget(line_up(make_titled(theme, title, address)))
    go_on = make_button(tr("Continuer"), bg=theme.teal, fg=theme.white)
    go_on.clicked.connect(lambda: connection.finish(address.text()))
    cancel = quiet_button(theme, tr("Annuler"))
    cancel.clicked.connect(lambda: connection.cancel())
    layout.addWidget(line_up(go_on, cancel))


class _BankSearch(QWidget):
    """Les banques d'un pays, à chercher par leur nom."""

    def __init__(self, theme: Theme, connection: BankControls) -> None:
        super().__init__()
        self._theme, self._connection = theme, connection
        self._layout = make_column(self, 10)
        title = tr("Nom de ta banque")
        name = make_text_field(theme, _LONGEST_NAME)
        name.setFixedWidth(_NAME_PX)
        name.setAccessibleName(title)
        name.textChanged.connect(self._show)
        self._layout.addWidget(line_up(make_titled(theme, title, name)))
        self._found = QWidget()
        self._layout.addWidget(self._found)
        self._show("")

    def _show(self, text: str) -> None:
        words = simple_text(text)
        fitting = [bank for bank in self._connection.banks if words in simple_text(bank)]
        found = QWidget()
        column = make_column(found, 10)
        buttons: list[QWidget] = []
        for bank in fitting[:_BANKS_SHOWN]:
            button = quiet_button(self._theme, button_name(bank))
            button.clicked.connect(partial(self._choose, bank))
            buttons.append(button)
        if buttons:
            column.addWidget(line_up(*buttons))
        rest = len(fitting) - len(buttons)
        if rest or not buttons:
            text = (
                counted(rest, "Et {n} autre : tape son nom.", "Et {n} autres : tape leur nom.")
                if rest
                else tr("Aucune banque de ce nom dans ce pays.")
            )
            column.addWidget(make_paragraph(text, self._theme.slate_500, size=12))
        self._found = swap_widget(self._layout, self._found, found)

    def _choose(self, bank: str) -> None:
        self._connection.connect_to(bank)


class _BankRow(QWidget):
    """Une banque connectée : sa dernière lecture, ce qui reste à vérifier, la fin de l'accord."""

    def __init__(
        self, theme: Theme, connection: BankControls, bank: ConnectedBank, name: str, today: date
    ) -> None:
        super().__init__()
        self._theme, self._connection, self._bank, self._name = theme, connection, bank, name
        self._layout = make_column(self, 8)
        is_free = connection.step == _IDLE
        refresh = self._button(
            tr("Mettre à jour"), connection.refresh, is_possible=is_free and bank.next_read is None
        )
        leave = self._button(tr("Déconnecter"), self._disconnect)
        read = (
            tr("dernière lecture : {when}").format(when=_moment_text(bank.read_at, today))
            if bank.read_at
            else tr("jamais lue")
        )
        detail = f"{read} · {_until_text(bank, today)}"
        self._layout.addWidget(make_entry(theme, name, detail, "", [refresh, leave]))
        if waiting := _waiting_text(bank):
            if bank.new_accounts:
                waiting = f"{waiting}\n{tr(_BEFORE_CLOSING)}"
            self._say(waiting, self._button(tr("Vérifier"), connection.check))
        if bank.problem and bank.problem != _EXPIRED:
            self._say(tr(BANK_PROBLEM_TEXTS[bank.problem]))
        if _is_ending(bank, today):
            renew = self._button(tr("Renouveler"), connection.renew, is_possible=is_free)
            self._say(tr(_RENEW), renew)
        if bank.next_read is not None:
            text = tr("Prochaine lecture possible : {when}")
            when = _moment_text(bank.next_read, today)
            self._layout.addWidget(make_paragraph(text.format(when=when), theme.slate_500, size=12))

    def _button(
        self, text: str, action: Callable[[str], None], *, is_possible: bool = True
    ) -> QPushButton:
        """Bouton de cette banque, pâle et sans effet si rien n'est possible pour l'instant."""
        theme, key = self._theme, self._bank.key
        ink = theme.slate_700 if is_possible else theme.slate_300
        button = make_button(text, bg=theme.bg_card, fg=ink, border=theme.slate_200)
        button.setEnabled(is_possible)
        button.setAccessibleName(f"{text} : {self._name}")
        button.clicked.connect(lambda: action(key))
        return button

    def _say(self, text: str, button: QPushButton | None = None) -> None:
        """Un message sous la banque, et ce qu'on peut y faire."""
        self._layout.addWidget(make_paragraph(text, self._theme.amber_dark, size=12))
        if button is not None:
            self._layout.addWidget(line_up(button))

    def _disconnect(self, key: str) -> None:
        question = tr(
            "Iris ne lira plus tes comptes chez {name}. Ceux qui sont déjà dans Iris y restent."
        )
        is_agreed = confirm(
            self,
            tr("Déconnecter cette banque ?"),
            question.format(name=self._name),
            tr("Déconnecter"),
        )
        if is_agreed:
            self._connection.disconnect_from(key)


def _moment_text(moment: datetime, today: date) -> str:
    """« aujourd'hui à 10:00 », ou « 28 décembre 2026 à 22:00 »."""
    day = moment.date()
    named = when_text(day, today) if 0 <= (day - today).days <= 1 else long_date(day)
    return tr("{day} à {time}").format(day=named, time=f"{moment:%H:%M}")
