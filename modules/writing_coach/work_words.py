"""Mots anglais du travail et abréviations, que le correcteur prend pour des fautes.

Sans cette liste, « Appliquer » changerait « trade » en « grade », « merge » en
« m'érige » et « ebitda » en « édita ». N'y mettre que des mots absents du dictionnaire
français : « long » ou « machine » n'auraient plus jamais été accordés.
"""

from __future__ import annotations

import re

_WORDS = """
ask backtest backtesting backtests basis bearish bid bookbuilding breakout bullish capex carry
collateral convexity dcf drawdown drawdowns duration ebitda equity etf etfs euribor forward
forwards fund funds hedge hedger hedges hedging ipo kurtosis leverage libor margin margins
momentum notional opex orderbook pricer pricers pricing put puts quants reversion roll rollover
scalping scalp sharpe skew slippage smile sofr sortino spread spreads stoploss swaption
swaptions tenor theta tick ticks trade trades trailing vega volatility wacc yield yields ytm

apis bash bootstrap branch bugfix cgroup cgroups checkbox dataframe dataset datasets
debug deploy download downloads dropdown embedding embeddings endpoint endpoints fix
fixes hotfix install kernel layout learning logout merge mutex namespace namespaces
notebook notebooks password pip pipeline pipelines pod pods popup popups pull query
readme rebase refacto refactoring release releases repo repos request requests staging
tensor thread threads tooltip upload uploads username

asap deck desk feature features follow review reviews scrum weekly

amphi bde exam exams proba probas socio stat stats
"""
_WORK_WORDS = frozenset(_WORDS.split())
# « J'ai mergé la branche », « il faut pusher ».
_WORK_VERB = re.compile(
    r"(?:backtest|debug+|deploy|download|hedg|merg|pric|push|rebas|releas|short|trad|upload)"
    r"(?:er|é|ée|és|ées|ez|ait|ais)"
)
_WORD = re.compile(r"\w+")


def harms_work_word(wrong: str, fix: str) -> bool:
    """Vrai si `wrong` contient un mot de travail et si la correction n'est pas sûre.

    Seule est sûre celle qui l'accorde : « les trade » devient « les trades ». Le correcteur
    ne connaît pas son genre (« ma pull request » deviendrait « mon pull request »).
    """
    before, after = _words(wrong), _words(fix)
    if not any(map(_is_work_word, before)):
        return False
    changed = before ^ after
    return not changed or not all(map(_is_work_word, changed))


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def _is_work_word(word: str) -> bool:
    return word in _WORK_WORDS or _WORK_VERB.fullmatch(word) is not None
