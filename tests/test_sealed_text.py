"""Tests de `shared/security/sealed_text.py` (trousseau simulé, voir `sealing_vault`)."""

from __future__ import annotations

import base64

import pytest

from shared.security.sealed_text import seal, unseal
from tests._holdings import FakeVault

_TEXT = "Madame Laurent, ça ira"
_KEY = "some_key"


def _sealed(text: str = _TEXT) -> str:
    sealed = seal(text, _KEY)
    assert sealed is not None
    return sealed


@pytest.mark.parametrize("text", ["", _TEXT, "é" * 5000])
def test_a_sealed_text_comes_back(text: str) -> None:
    assert unseal(_sealed(text), _KEY) == text


def test_nothing_of_the_text_can_be_read() -> None:
    sealed = _sealed()
    assert "Laurent" not in sealed
    assert b"Laurent" not in base64.b64decode(sealed)
    # Deux textes égaux ne se reconnaissent pas non plus.
    assert _sealed() != sealed


def test_a_changed_or_foreign_text_is_refused(sealing_vault: FakeVault) -> None:
    sealed = _sealed()
    content = bytearray(base64.b64decode(sealed))
    content[-1] ^= 1
    for damaged in ("", "pas du base64 !", sealed[:8], base64.b64encode(content).decode()):
        assert unseal(damaged, _KEY) is None
    # La clé d'un autre usage n'ouvre pas ce texte, même si c'est la même.
    sealing_vault.secrets["other_key"] = sealing_vault.secrets[_KEY]
    assert unseal(sealed, "other_key") is None


@pytest.mark.parametrize("lost", ["", "abc", "é", base64.b64encode(b"court").decode()])
def test_a_damaged_key_opens_nothing_and_is_replaced(sealing_vault: FakeVault, lost: str) -> None:
    sealed = _sealed()
    sealing_vault.secrets[_KEY] = lost
    assert unseal(sealed, _KEY) is None
    assert unseal(_sealed(), _KEY) == _TEXT


def test_nothing_is_given_when_the_vault_does_not_answer(
    sealing_vault: FakeVault, caplog: pytest.LogCaptureFixture
) -> None:
    sealed = _sealed()
    sealing_vault.is_answering = False
    assert seal(_TEXT, _KEY) is None
    assert unseal(sealed, _KEY) is None
    assert "Laurent" not in caplog.text
    sealing_vault.is_answering = True
    assert unseal(sealed, _KEY) == _TEXT
