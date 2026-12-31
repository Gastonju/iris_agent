"""Petits PDF écrits à la main, dont les signes sont placés et rangés comme on veut."""

from __future__ import annotations

from pathlib import Path

_ESCAPES = str.maketrans({sign: "\\" + sign for sign in "()\\"})
_WIDTHS = {**dict.fromkeys("0123456789$", 0.556), **dict.fromkeys(",. ", 0.278), "-": 0.333}


def sentence(text: str, y: float = 700) -> str:
    """Dessin d'une phrase, à `y` points du bas de la page."""
    return f"BT /F1 12 Tf 50 {y} Td ({text}) Tj ET"


def signs(*placed: tuple[str, float, float], size: float = 12) -> str:
    """Dessin de signes un par un, dans l'ordre donné : `(signe, x, y)`."""
    return "\n".join(
        f"BT /F1 {size} Tf {x} {y} Td ({_escaped(sign)}) Tj ET" for sign, x, y in placed
    )


def table_row(y: float, *cells: tuple[float, str], size: float = 9) -> str:
    """Dessin d'une ligne de tableau, à `y` points du bas : `(x, texte)`.

    Un `x` négatif est le bord droit du texte, comme pour un montant.
    """
    return "\n".join(
        f"BT /F1 {size} Tf {x if x >= 0 else -x - _width(text) * size:.1f} {y} Td "
        f"({text.translate(_ESCAPES)}) Tj ET"
        for x, text in cells
    )


def curve(x: float = 100, y: float = 400, *, end: float = 190) -> str:
    """Une courbe qui finit à la hauteur `end`, et ses axes : 200 x 200 points, coin en `(x, y)`."""
    return (
        f"2 w {x} {y + 200} m {x} {y} l {x + 200} {y} l S "
        f"{x + 10} {y + 10} m {x + 70} {y + 120} l {x + 130} {y + 90} l {x + 190} {y + end} l S"
    )


def photo(x: float = 100, y: float = 400, *, gray: float = 0.4) -> str:
    """Rectangle plein de 200 x 200 points : pour Iris, une photo."""
    return f"{gray} g {x} {y} 200 200 re f 0 g"


def write_pdf(path: Path, *drawings: str, font: str = "Helvetica") -> Path:
    """Écrit un PDF, un dessin par page."""
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(drawings)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(drawings)} >>",
        f"<< /Type /Font /Subtype /Type1 /BaseFont /{font} /Encoding /WinAnsiEncoding >>",
    ]
    for n, drawing in enumerate(drawings):
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * n} 0 R >>"
        )
        objects.append(f"<< /Length {len(drawing)} >>\nstream\n{drawing}\nendstream")
    content = "%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(content))
        content += f"{number} 0 obj\n{body}\nendobj\n"
    size = len(objects) + 1
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    trailer = f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{len(content)}\n%%EOF"
    content += f"xref\n0 {size}\n0000000000 65535 f \n{table}{trailer}"
    path.write_bytes(content.encode("cp1252"))
    return path


def _escaped(sign: str) -> str:
    return sign.translate(_ESCAPES)


def _width(text: str) -> float:
    """Largeur d'un montant en Helvetica, pour une lettre d'un point de haut."""
    return sum(_WIDTHS.get(sign, 0.6) for sign in text)
