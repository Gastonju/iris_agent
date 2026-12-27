"""Passer d'un contrat à terme au suivant : ce que ça coûte, et ce que la page en dit."""

from __future__ import annotations

import pytest

from modules.portfolio.use_cases.imagine_contracts import hold_contracts, imagine_contracts


class TestHoldContracts:
    @pytest.mark.parametrize(
        ("gap", "expected"),
        [
            # Un contrat acheté 101 et revendu 100, douze fois de suite.
            (0.01, (100 / 101) ** 12 - 1),
            (0.0, 0.0),
            (-0.01, (100 / 99) ** 12 - 1),
        ],
    )
    def test_a_price_that_does_not_move_can_lose_or_win(self, gap: float, expected: float) -> None:
        assert hold_contracts(0, gap, 0, 0) == pytest.approx(expected)

    def test_month_after_month_it_buys_less(self) -> None:
        # Le même calcul, à la main : 1 000 $ de contrats, le pétrole reste à 80 $.
        barrels, money = 0.0, 1_000.0
        for _ in range(12):
            barrels = money / (80 * 1.01)
            money = barrels * 80
        assert hold_contracts(0, 0.01, 0, 0) == pytest.approx(money / 1_000 - 1)

    def test_the_price_the_waiting_money_and_the_fee_all_count(self) -> None:
        # +20 % sur le prix, 4 % sur l'argent, 0,5 % de frais.
        assert hold_contracts(0.2, 0, 0.04, 0.005) == pytest.approx(1.2 * 1.04 * 0.995 - 1)

    def test_a_rise_can_be_eaten_by_the_switches(self) -> None:
        assert hold_contracts(0.2, 0.02, 0, 0) < 0 < hold_contracts(0.2, 0.01, 0, 0)


class TestImagineContracts:
    def test_the_dearest_next_contract_comes_first(self) -> None:
        study = imagine_contracts(0.04, 0.005)
        assert [case.gap for case in study.cases] == [0.01, 0, -0.01]
        assert study.price_changes == (-0.2, 0, 0.2)
        for case in study.cases:
            assert case.results == pytest.approx(
                [hold_contracts(change, case.gap, 0.04, 0.005) for change in (-0.2, 0, 0.2)]
            )

    def test_what_is_not_known_is_said_and_not_counted(self) -> None:
        study = imagine_contracts(None, None)
        assert (study.interest, study.fee) == (None, None)
        assert study.cases[1].results == pytest.approx((-0.2, 0, 0.2))
