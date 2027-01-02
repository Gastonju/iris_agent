"""Tests de la lecture d'un relevé en PDF. Tous sont inventés, disposés comme ceux des banques."""

from datetime import date
from pathlib import Path

import pytest
from PySide6.QtPdf import QPdfDocument, QPdfSearchModel

from shared.pdf_text import pdf_words
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.pdf_text.pdf_table import read_pdf_table
from shared.pdf_text.pdf_words import read_words
from shared.table_file import FileProblem, TableFileError, open_table, read_table_file
from tests._pdf_files import photo, table_row, write_pdf

TODAY = date(2027, 1, 10)


def _read(tmp_path: Path, *pages: tuple[str, ...]) -> list[list[str]]:
    path = write_pdf(tmp_path / "releve.pdf", *("\n".join(page) for page in pages))
    return read_pdf_table(path, TODAY, 60)


def test_two_dates_two_amount_columns_and_a_second_page_without_titles(tmp_path: Path) -> None:
    first = (
        table_row(800, (40, "Banque Imaginaire des Alpes")),
        table_row(765, (40, "Du 01/12/2026 au 31/12/2026")),
        table_row(
            740, (40, "Date"), (85, "Date"), (130, "Libelle"), (-430, "Debit"), (-520, "Credit")
        ),
        table_row(729, (40, "ope."), (85, "valeur")),
        table_row(712, (130, "Ancien solde au 30.11.2026"), (-520, "1 234,56")),
        table_row(698, (40, "01.12"), (85, "01.12"), (130, "Prlv Loyer"), (-430, "600,00")),
        table_row(687, (130, "ECHEANCE REF 4567")),
        table_row(674, (40, "28.12"), (85, "29.12"), (130, "Virement Paie"), (-520, "1 500,00")),
        table_row(100, (40, "Banque Imaginaire, 1 rue des Tests, 74000 Exemple")),
    )
    second = (
        table_row(800, (40, "Banque Imaginaire des Alpes")),
        table_row(698, (40, "30.12"), (85, "02.01"), (130, "Carte Cafe"), (-430, "2,50")),
        table_row(680, (130, "Total des operations"), (-430, "602,50"), (-520, "1 500,00")),
        table_row(660, (130, "Nouveau solde au 31.12.2026"), (-520, "2 132,06")),
    )

    assert _read(tmp_path, first, second) == [
        ["Banque Imaginaire des Alpes"],
        ["Du 01/12/2026 au 31/12/2026"],
        ["Date ope.", "Date valeur", "Libelle", "Debit", "Credit"],
        ["", "", "Ancien solde au 30.11.2026", "", "1 234,56"],
        ["2026-12-01", "2026-12-01", "Prlv Loyer ECHEANCE REF 4567", "600,00", ""],
        ["2026-12-28", "2026-12-29", "Virement Paie", "", "1 500,00"],
        ["Banque Imaginaire, 1 rue des Tests, 74000 Exemple"],
        ["Banque Imaginaire des Alpes"],
        ["2026-12-30", "2027-01-02", "Carte Cafe", "2,50", ""],
        ["", "", "Total des operations", "602,50", "1 500,00"],
        ["", "", "Nouveau solde au 31.12.2026", "", "2 132,06"],
    ]


def test_a_value_date_after_the_label_and_titles_far_from_their_column(tmp_path: Path) -> None:
    page = (
        table_row(
            740, (40, "Date"), (240, "Nature"), (330, "Valeur"), (395, "Debit"), (470, "Credit")
        ),
        table_row(720, (90, "SOLDE CREDITEUR AU 30.11.2026"), (-535, "100,00")),
        table_row(700, (40, "03.12"), (90, "PRLV EDF"), (330, "04.12"), (-450, "45,00")),
        table_row(688, (40, "10.12"), (90, "VIR RECU"), (330, "10.12"), (-535, "10,12")),
        table_row(660, (90, "SOLDE CREDITEUR AU 31.12.2026"), (-535, "65,12")),
    )

    assert _read(tmp_path, page) == [
        ["Date", "Nature", "Valeur", "Debit", "Credit"],
        ["", "SOLDE CREDITEUR AU 30.11.2026", "", "", "100,00"],
        ["2026-12-03", "PRLV EDF", "2026-12-04", "45,00", ""],
        ["2026-12-10", "VIR RECU", "2026-12-10", "", "10,12"],
        ["", "SOLDE CREDITEUR AU 31.12.2026", "", "", "65,12"],
    ]


def test_the_amount_and_its_side_on_the_last_line_of_an_operation(tmp_path: Path) -> None:
    page = (
        table_row(800, (40, "Kontoauszug 12/2026")),
        table_row(740, (40, "Datum"), (110, "Erlaeuterung"), (-520, "Betrag EUR")),
        table_row(722, (110, "Kontostand am 30.11.2026, Auszug Nr. 11"), (-520, "1.000,00")),
        table_row(708, (40, "03.12.2026"), (110, "Lastschrift")),
        table_row(697, (110, "Stadtwerke Musterstadt"), (-520, "-85,00")),
        table_row(680, (40, "05.12.2026"), (110, "Baeckerei"), (-520, "4,10 S")),
        table_row(666, (40, "28.12.2026"), (110, "Gehalt"), (-520, "2.100,00 H")),
        table_row(652, (40, "29.12.2026"), (110, "Miete"), (-520, "700,00-")),
    )

    assert _read(tmp_path, page) == [
        ["Kontoauszug 12/2026"],
        ["Datum", "Erlaeuterung", "Betrag EUR"],
        ["", "Kontostand am 30.11.2026, Auszug Nr. 11", "1.000,00"],
        ["03.12.2026", "Lastschrift Stadtwerke Musterstadt", "-85,00"],
        ["05.12.2026", "Baeckerei", "-4,10"],
        ["28.12.2026", "Gehalt", "+2.100,00"],
        ["29.12.2026", "Miete", "-700,00"],
    ]


def test_the_value_date_under_the_day_is_not_another_operation(tmp_path: Path) -> None:
    page = (
        table_row(740, (40, "Buchung"), (110, "Verwendungszweck"), (-520, "Betrag")),
        table_row(720, (40, "03.12.2026"), (110, "Lastschrift Stadtwerke"), (-520, "-85,00")),
        table_row(709, (40, "04.12.2026"), (110, "Abschlag Dezember")),
        table_row(690, (40, "07.12.2026"), (110, "Kartenzahlung"), (-520, "-4,10")),
        table_row(679, (40, "08.12.2026"), (110, "Baeckerei am Markt")),
    )

    assert _read(tmp_path, page) == [
        ["Buchung", "Verwendungszweck", "Betrag"],
        ["03.12.2026", "Lastschrift Stadtwerke Abschlag Dezember", "-85,00"],
        ["07.12.2026", "Kartenzahlung Baeckerei am Markt", "-4,10"],
    ]


def test_a_day_written_once_for_all_its_operations(tmp_path: Path) -> None:
    page = (
        table_row(
            740,
            (40, "Date"),
            (110, "Details"),
            (-400, "Paid out"),
            (-460, "Paid in"),
            (-530, "Balance"),
        ),
        table_row(726, (110, "BALANCE BROUGHT FORWARD"), (-530, "1,000.00")),
        table_row(712, (40, "03 Dec 26"), (110, "TESCO STORES")),
        table_row(701, (110, "LONDON"), (-400, "12.34")),
        table_row(690, (110, "COUNCIL TAX"), (-400, "120.00"), (-530, "867.66")),
        table_row(676, (40, "15 Dec 26"), (110, "SALARY"), (-460, "2,000.00"), (-530, "2,867.66")),
        table_row(665, (110, "CORNER SHOP"), (-400, "3.20"), (-530, "2,864.46")),
        table_row(640, (110, "BALANCE CARRIED FORWARD"), (-530, "2,864.46")),
    )

    assert _read(tmp_path, page) == [
        ["Date", "Details", "Paid out", "Paid in", "Balance"],
        ["", "BALANCE BROUGHT FORWARD", "", "", "1,000.00"],
        ["2026-12-03", "TESCO STORES LONDON", "12.34", "", ""],
        ["2026-12-03", "COUNCIL TAX", "120.00", "", "867.66"],
        ["2026-12-15", "SALARY", "", "2,000.00", "2,867.66"],
        ["2026-12-15", "CORNER SHOP", "3.20", "", "2,864.46"],
        ["", "BALANCE CARRIED FORWARD", "", "", "2,864.46"],
    ]


def test_the_month_first_and_a_new_year_in_the_middle(tmp_path: Path) -> None:
    page = (
        table_row(785, (40, "Statement period: December 15, 2025 through January 14, 2026")),
        table_row(740, (40, "Date"), (100, "Description"), (-430, "Amount"), (-520, "Balance")),
        table_row(724, (100, "Beginning balance"), (-520, "$1,200.00")),
        table_row(
            710, (40, "12/16"), (100, "GROCERY 12/15"), (-430, "-$45.20"), (-520, "1,154.80")
        ),
        table_row(696, (40, "12/31"), (100, "PAYROLL"), (-430, "$2,000.00"), (-520, "3,154.80")),
        table_row(682, (40, "01/02"), (100, "RENT"), (-430, "($900.00)"), (-520, "2,254.80")),
        table_row(660, (100, "Ending balance"), (-520, "$2,254.80")),
    )

    assert _read(tmp_path, page) == [
        ["Statement period: December 15, 2025 through January 14, 2026"],
        ["Date", "Description", "Amount", "Balance"],
        ["", "Beginning balance", "", "1,200.00 $"],
        ["2025-12-16", "GROCERY 12/15", "-45.20 $", "1,154.80"],
        ["2025-12-31", "PAYROLL", "2,000.00 $", "3,154.80"],
        ["2026-01-02", "RENT", "-900.00 $", "2,254.80"],
        ["", "Ending balance", "", "2,254.80 $"],
    ]


def test_amounts_written_like_dates(tmp_path: Path) -> None:
    page = (
        table_row(
            740,
            (40, "Datum"),
            (110, "Text"),
            (-380, "Lastschrift"),
            (-450, "Gutschrift"),
            (-530, "Saldo"),
        ),
        table_row(720, (40, "03.12.26"), (110, "Kaffee"), (-380, "10.12"), (-530, "1'224.44")),
        table_row(706, (40, "05.12.26"), (110, "Miete"), (-380, "900.00"), (-530, "324.44")),
        table_row(692, (40, "21.12.26"), (110, "Lohn"), (-450, "3'000.00"), (-530, "3'324.44")),
    )

    assert _read(tmp_path, page) == [
        ["Datum", "Text", "Lastschrift", "Gutschrift", "Saldo"],
        ["03.12.26", "Kaffee", "10.12", "", "1'224.44"],
        ["05.12.26", "Miete", "900.00", "", "324.44"],
        ["21.12.26", "Lohn", "", "3'000.00", "3'324.44"],
    ]


@pytest.mark.parametrize(
    ("days", "amounts"),
    [
        # Des jours en lettres, ou avec leur année : « 28.10 » n'en est pas un.
        (("03 Oct", "28 Oct"), ("4.10", "28.10")),
        (("03.10.26", "28.10.26"), ("4.10", "28.10")),
        # Des jours courts, mais toujours de deux chiffres.
        (("03.10", "28.10"), ("4.10", "8.27")),
    ],
)
def test_an_amount_written_like_a_date_and_alone_in_its_column(
    tmp_path: Path, days: tuple[str, str], amounts: tuple[str, str]
) -> None:
    titles = ((40, "Date"), (110, "Details"), (-380, "Out"), (-450, "In"), (-530, "Balance"))
    page = (
        table_row(760, (40, "01.10.2026 - 31.10.2026")),
        table_row(740, *titles),
        table_row(720, (40, days[0]), (110, "CAFE"), (-380, amounts[0]), (-530, "1,220.34")),
        table_row(706, (40, days[1]), (110, "REFUND"), (-450, amounts[1]), (-530, "1,248.44")),
    )

    assert [row[1:] for row in _read(tmp_path, page)[2:]] == [
        ["CAFE", amounts[0], "", "1,220.34"],
        ["REFUND", "", amounts[1], "1,248.44"],
    ]


def test_a_value_date_with_one_more_digit_than_its_day(tmp_path: Path) -> None:
    page = (
        table_row(760, (40, "Solde au 31/12/2026")),
        table_row(740, (40, "Date"), (90, "Nature"), (330, "Valeur"), (-450, "Debit")),
        table_row(720, (40, "9.12"), (90, "PRLV EDF"), (330, "10.12"), (-450, "45,00")),
    )

    assert _read(tmp_path, page)[2] == ["2026-12-09", "PRLV EDF", "2026-12-10", "45,00"]


def test_three_letters_before_a_number_are_not_always_a_currency(tmp_path: Path) -> None:
    page = (
        table_row(740, (40, "Date"), (110, "Libelle"), (-430, "Debit"), (-520, "Credit")),
        table_row(720, (40, "03.12.2026"), (110, "DAB 50.00"), (-430, "50,00 kr")),
        table_row(706, (40, "04.12.2026"), (110, "Remboursement"), (-520, "SEK 12,00")),
    )

    assert _read(tmp_path, page)[1:] == [
        ["03.12.2026", "DAB 50.00", "50,00 kr", ""],
        ["04.12.2026", "Remboursement", "", "12,00 SEK"],
    ]


def test_amounts_without_cents(tmp_path: Path) -> None:
    titles = ((40, "Date"), (110, "Libelle"), (-390, "Debit"), (-460, "Credit"), (-540, "Solde"))
    page = (
        table_row(740, *titles),
        table_row(720, (40, "01/12/2026"), (110, "RETRAIT"), (-390, "15 000"), (-540, "85 000")),
        table_row(709, (110, "GUICHET 24")),
        table_row(695, (40, "13/12/2026"), (110, "SALAIRE"), (-460, "250 000"), (-540, "335 000")),
        table_row(675, (110, "Solde final"), (-540, "335 000")),
    )

    assert _read(tmp_path, page)[1:] == [
        ["01/12/2026", "RETRAIT GUICHET 24", "15 000", "", "85 000"],
        ["13/12/2026", "SALAIRE", "", "250 000", "335 000"],
        ["", "Solde final", "", "", "335 000"],
    ]


def test_the_label_before_the_date(tmp_path: Path) -> None:
    page = (
        table_row(740, (40, "Description"), (300, "Date de reservation"), (-520, "Montant")),
        table_row(720, (40, "Boulangerie du Port"), (300, "03/12/2026"), (-520, "-4,10 €")),
        table_row(709, (40, "Mastercard Restaurants")),
        table_row(690, (40, "Paie"), (300, "28/12/2026"), (-520, "+1.500,00 €")),
    )

    assert _read(tmp_path, page) == [
        ["Description", "Date de reservation", "Montant"],
        ["Boulangerie du Port Mastercard Restaurants", "03/12/2026", "-4,10 €"],
        ["Paie", "28/12/2026", "+1.500,00 €"],
    ]


def test_each_account_is_named_and_dated_on_its_own(tmp_path: Path) -> None:
    titles = ((40, "Date"), (90, "Operations"), (-430, "Debit"), (-520, "Credit"))
    page = (
        table_row(800, (40, "Vos comptes en 2026, au 31/12/2026")),
        table_row(780, (40, "Livret A n 11122233344")),
        table_row(760, *titles),
        table_row(746, (90, "Ancien solde au 31/12/2025"), (-520, "100,00")),
        table_row(732, (40, "05/01"), (90, "Versement"), (-520, "50,00")),
        table_row(718, (40, "31/12"), (90, "Interets"), (-520, "2,00")),
        table_row(704, (90, "Nouveau solde au 31/12/2026"), (-520, "152,00")),
        table_row(680, (40, "Livret Durable n 55566677788")),
        table_row(660, *titles),
        table_row(646, (90, "Ancien solde au 31/12/2025"), (-520, "500,00")),
        table_row(632, (40, "03/02"), (90, "Retrait"), (-430, "20,00")),
        table_row(618, (90, "Nouveau solde au 31/12/2026"), (-520, "480,00")),
    )

    first, second = "Livret A n 11122233344", "Livret Durable n 55566677788"
    assert _read(tmp_path, page) == [
        ["Vos comptes en 2026, au 31/12/2026"],
        [first],
        ["Compte", "Date", "Operations", "Debit", "Credit"],
        [first, "", "Ancien solde au 31/12/2025", "", "100,00"],
        [first, "2026-01-05", "Versement", "", "50,00"],
        [first, "2026-12-31", "Interets", "", "2,00"],
        [first, "", "Nouveau solde au 31/12/2026", "", "152,00"],
        [second],
        [second, "", "Ancien solde au 31/12/2025", "", "500,00"],
        [second, "2026-02-03", "Retrait", "20,00", ""],
        [second, "", "Nouveau solde au 31/12/2026", "", "480,00"],
    ]


def test_a_long_label_does_not_swallow_the_amounts_below_it(tmp_path: Path) -> None:
    long = "VIREMENT INSTANTANE RECU DE LA FAMILLE POUR LE CADEAU COMMUN DE FIN"
    page = (
        table_row(740, (40, "Date"), (90, "Libelle"), (-400, "Debit"), (-520, "Credit")),
        table_row(720, (40, "03/12/2026"), (90, long), (-520, "50,00")),
        table_row(700, (40, "04/12/2026"), (90, "Boulangerie"), (-400, "4,10")),
    )

    assert _read(tmp_path, page) == [
        ["Date", "Libelle", "Debit", "Credit"],
        ["03/12/2026", long, "", "50,00"],
        ["04/12/2026", "Boulangerie", "4,10", ""],
    ]


def test_a_date_stays_short_when_nothing_tells_its_year(tmp_path: Path) -> None:
    page = (
        table_row(740, (40, "Date"), (90, "Libelle"), (-520, "Montant")),
        table_row(720, (40, "03/12"), (90, "Boulangerie"), (-520, "-4,10")),
    )

    assert _read(tmp_path, page)[1] == ["03/12", "Boulangerie", "-4,10"]


def test_a_letter_gives_no_table(tmp_path: Path) -> None:
    page = (
        table_row(740, (40, "Bonjour,")),
        table_row(720, (40, "Votre rendez-vous est le 03/12/2026, au prix de 45,00 euros.")),
    )

    assert _read(tmp_path, page) == [
        ["Bonjour,"],
        ["Votre rendez-vous est le 03/12/2026, au prix de 45,00 euros."],
    ]


@pytest.mark.parametrize(
    ("content", "problem"),
    [("", FileProblem.UNREADABLE), ("%PDF-1.4 rien", FileProblem.UNREADABLE)],
)
def test_a_broken_file(tmp_path: Path, content: str, problem: FileProblem) -> None:
    path = tmp_path / "releve.pdf"
    path.write_text(content)

    with pytest.raises(TableFileError) as error:
        open_table(path, TODAY)

    assert error.value.problem is problem


def test_too_many_pages_are_refused_before_being_read(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "livre.pdf", *(table_row(700, (40, "Page")) for _ in range(3)))

    with pytest.raises(PdfError) as error:
        read_pdf_table(path, TODAY, 2)

    assert error.value.problem is PdfProblem.TOO_LONG


def test_a_page_made_of_pictures(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "scan.pdf", photo())

    with pytest.raises(PdfError) as error:
        read_pdf_table(path, TODAY, 60)

    assert error.value.problem is PdfProblem.SCANNED


def test_a_statement_in_columns_and_a_broker_file_line_by_line(tmp_path: Path) -> None:
    page = (
        table_row(740, (40, "Date"), (90, "Libelle"), (-520, "Montant")),
        table_row(720, (40, "03/12/2026"), (90, "Boulangerie"), (-520, "-4,10")),
    )
    path = write_pdf(tmp_path / "releve.pdf", "\n".join(page))

    assert open_table(path, TODAY).rows[1] == ["03/12/2026", "Boulangerie", "-4,10"]
    assert all(len(row) == 1 for row in read_table_file(path))


def test_a_file_too_long_is_refused_whole(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shared.pdf_answers._MOST_STATEMENT_PAGES", 1)
    path = write_pdf(tmp_path / "livre.pdf", *(table_row(700, (40, "Page")) for _ in range(2)))

    with pytest.raises(TableFileError) as error:
        open_table(path, TODAY)

    assert error.value.problem is FileProblem.TOO_LONG


def test_a_letter_without_a_place_stays_in_its_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = (
        table_row(740, (40, "Date"), (90, "Libelle"), (-520, "Montant")),
        table_row(720, (40, "03/12/2026"), (90, "Boulangerie X Port"), (-520, "-4,10")),
    )
    places = pdf_words._places

    # Qt ne retrouve pas dans la page des lettres rares, pas les mêmes d'un système à l'autre.
    def lost(document: QPdfDocument, page: int, text: str) -> dict[int, tuple[float, ...]]:
        found = places(document, page, text)
        return {rank: box for rank, box in found.items() if text[rank] != "X"}

    monkeypatch.setattr(pdf_words, "_places", lost)

    assert _read(tmp_path, page)[1] == ["03/12/2026", "Boulangerie X Port", "-4,10"]


# ─── Une page dense, et la fenêtre pendant ce temps ───────────────────────────


def _dense_page(count: int) -> str:
    """Une page de tant d'opérations, écrites avec les mêmes signes."""
    return "\n".join(
        table_row(
            800 - 4 * line, (40, "03/12/2026"), (130, "CARTE MAGASIN"), (-520, "-41,50"), size=3
        )
        for line in range(count)
    )


def test_a_dense_page_asks_no_more_questions_than_a_light_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Qt relit toute la page à chaque question.
    questions = 0

    def counted(kind: type, name: str) -> None:
        ask = getattr(kind, name)

        def count(*arguments: object) -> object:
            nonlocal questions
            questions += 1
            return ask(*arguments)

        monkeypatch.setattr(kind, name, count)

    counted(QPdfDocument, "getSelectionAtIndex")
    counted(QPdfSearchModel, "resultsOnPage")
    asked = []
    for count in (10, 40):
        questions = 0
        (words,) = read_words(write_pdf(tmp_path / f"{count}.pdf", _dense_page(count)), 60)
        assert len(words) == 4 * count
        asked.append(questions)

    assert asked[0] == asked[1]


def test_a_page_too_dense_is_refused_whole_and_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = []
    whole = QPdfDocument.getAllText
    monkeypatch.setattr(
        QPdfDocument, "getAllText", lambda pdf, page: read.append(page) or whole(pdf, page)
    )
    path = write_pdf(tmp_path / "releve.pdf", *[_dense_page(500)] * 3)

    with pytest.raises(TableFileError) as error:
        open_table(path, TODAY)

    assert error.value.problem is FileProblem.TOO_LONG
    assert read == [0]


def test_the_window_gets_a_turn_after_each_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Qt garde le verrou de Python pendant qu'il cherche : sans pause, la fenêtre se figerait.
    path = write_pdf(tmp_path / "releve.pdf", _dense_page(40))
    seen: list[str] = []
    whole, search = QPdfDocument.getAllText, QPdfSearchModel.resultsOnPage
    monkeypatch.setattr(
        QPdfDocument, "getAllText", lambda pdf, page: seen.append("question") or whole(pdf, page)
    )
    monkeypatch.setattr(
        QPdfSearchModel,
        "resultsOnPage",
        lambda model, page: seen.append("question") or search(model, page),
    )
    monkeypatch.setattr(pdf_words.time, "sleep", lambda seconds: seen.append(f"pause {seconds}"))

    read_words(path, 60)

    # Le texte de la page, puis une question par sorte de signe.
    assert len(seen) > 20 and seen == ["question", "pause 0.001"] * (len(seen) // 2)
