"""Accorde ou révoque un consentement en CLI.

Équivalent en ligne de commande de l'écran Consentements. La classification
IA niveau 2 de Focus Guard est active tant qu'elle n'a pas été refusée (voir
`ENABLED_BY_DEFAULT`) ; il faut aussi la clé API dans le trousseau.

Révoquer `bank_connection` déconnecte aussi les banques, mais plus tard : Iris s'en charge.

Usage :
    python scripts/grant_consent.py cloud_activity_classification --grant
    python scripts/grant_consent.py cloud_activity_classification --revoke
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.iris_memory.adapters.sqlite_consent_repository import (
    SqliteConsentRepository,  # noqa: E402
)
from shared.iris_memory.entities.consent import ConsentFeature  # noqa: E402
from shared.iris_memory.use_cases.manage_consent import ConsentManager  # noqa: E402


def main() -> None:
    """Accorde ou révoque un `ConsentFeature` depuis la ligne de commande."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "feature",
        choices=[feature.value for feature in ConsentFeature],
        help="Fonctionnalité concernée.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--grant", action="store_true", help="Accorde le consentement.")
    group.add_argument("--revoke", action="store_true", help="Révoque le consentement.")
    args = parser.parse_args()

    manager = ConsentManager(SqliteConsentRepository())
    feature = ConsentFeature(args.feature)
    manager.set_consent(feature, granted=args.grant)
    state = "accordé" if args.grant else "révoqué"
    print(f"Consentement '{feature.value}' {state}.")
    if feature is ConsentFeature.BANK_CONNECTION and args.revoke:
        print("Iris déconnectera tes banques dès qu'il ouvrira tes comptes.")


if __name__ == "__main__":
    main()
