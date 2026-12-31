"""Un faux service bancaire, sans réseau : il vérifie le jeton d'Iris et répond comme le vrai."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from functools import cache
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from modules.finance_tracker.adapters.bank_key import BankKey, read_key

APPLICATION = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
RETURN_ADDRESS = "https://localhost:8443/retour"
SESSION = "11111111-2222-4333-8444-555555555555"
UID = "07cc67f4-45d6-494b-adac-09b5cbc7e2b5"
NOW = 1_798_538_400.0  # 29 décembre 2026, 10 h, temps universel

Answer = dict[str, Any] | httpx.Response


@cache
def pem() -> str:
    """Une clé privée inventée, une fois pour toute la série : jusqu'à 1 s chacune."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    return written(private)


def written(private: rsa.RSAPrivateKey) -> str:
    """La clé, comme dans son fichier."""
    return private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    ).decode()


@cache
def bank_key() -> BankKey:
    """La clé de la personne."""
    return read_key(APPLICATION, pem())


def booked(day: str, label: str, amount: str, **changes: object) -> dict[str, Any]:
    """Une opération comptabilisée. Une somme négative est une sortie."""
    return {
        "entry_reference": None,
        "transaction_amount": {"currency": "EUR", "amount": amount.lstrip("-")},
        "credit_debit_indicator": "DBIT" if amount.startswith("-") else "CRDT",
        "status": "BOOK",
        "booking_date": day,
        "remittance_information": [label],
        **changes,
    }


def balance(kind: str, amount: str, day: str | None, currency: str = "EUR") -> dict[str, Any]:
    """Un solde."""
    money = {"currency": currency, "amount": amount}
    return {
        "name": "Solde",
        "balance_type": kind,
        "balance_amount": money,
        "reference_date": day,
    }


def account(uid: str = UID, mark: str = "empreinte", **changes: object) -> dict[str, Any]:
    """Un compte, comme après une connexion."""
    return {
        "uid": uid,
        "identification_hash": mark,
        "identification_hashes": [mark],
        "account_id": {"iban": "FR7600000000000000000004567"},
        "name": "M Jean Exemple",
        "product": "Compte courant",
        "currency": "EUR",
        "cash_account_type": "CACC",
        **changes,
    }


class FakeBank:
    """Le service. `answers` donne la réponse à chaque demande : « GET /application »…

    Une réponse est un contenu, une réponse complète, ou une fonction de la demande.
    """

    def __init__(self) -> None:
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.answers: dict[str, Answer | Callable[[httpx.Request], Answer]] = {
            "GET /application": {"active": True, "redirect_urls": [RETURN_ADDRESS]},
            "GET /aspsps": {
                "aspsps": [
                    {"name": "Banque Imaginaire", "maximum_consent_validity": 15_552_000},
                    {"name": "Épargne du Port", "maximum_consent_validity": 7_776_000},
                ]
            },
            "POST /auth": {"url": "https://auth.exemple.fr/depart"},
            "POST /sessions": {
                "session_id": SESSION,
                "accounts": [account()],
                "access": {"valid_until": "2027-06-27T09:00:00+00:00"},
            },
            f"GET /sessions/{SESSION}": {
                "status": "AUTHORIZED",
                "accounts": [UID],
                "accounts_data": [{"uid": UID, "identification_hash": "empreinte"}],
                "access": {"valid_until": "2027-06-27T09:00:00+00:00"},
            },
            f"DELETE /sessions/{SESSION}": {"message": "OK"},
            f"GET /accounts/{UID}/details": account(),
            f"GET /accounts/{UID}/transactions": {"transactions": [], "continuation_key": None},
            f"GET /accounts/{UID}/balances": {"balances": []},
        }

    def client(self) -> httpx.Client:
        """Le client réseau d'Iris, relié à ce faux service."""
        return httpx.Client(transport=httpx.MockTransport(self._answer))

    def names(self) -> list[str]:
        """Ce qui a été demandé, dans l'ordre."""
        return [name for name, _ in self.asked]

    def _answer(self, request: httpx.Request) -> httpx.Response:
        assert request.url.scheme == "https" and request.url.host == "api.enablebanking.com"
        _check_token(request.headers["Authorization"].removeprefix("Bearer "))
        name = f"{request.method} {request.url.path}"
        sent = json.loads(request.content) if request.content else dict(request.url.params)
        self.asked.append((name, sent))
        answer = self.answers[name]
        if callable(answer):
            answer = answer(request)
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)


def refusal(status: int, code: str = "", message: str = "secret de la banque") -> httpx.Response:
    """Un refus, écrit comme le service."""
    content = {"code": status, "message": message, "detail": {"iban": "FR7600004567"}}
    return httpx.Response(status, json={**content, "error": code} if code else content)


def _check_token(token: str) -> None:
    header, body, proof = token.split(".")
    bank_key().private.public_key().verify(
        _decoded(proof), f"{header}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256()
    )
    assert json.loads(_decoded(header)) == {"typ": "JWT", "alg": "RS256", "kid": APPLICATION}
    known = json.loads(_decoded(body))
    assert (known["iss"], known["aud"]) == ("enablebanking.com", "api.enablebanking.com")
    assert known["exp"] - known["iat"] == 3600


def _decoded(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
