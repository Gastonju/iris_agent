"""Mots anglais du travail, absents du dictionnaire français sans être des fautes.

Sans cette liste, « Appliquer » changerait « trade » en « grade », « merge » en
« m'érige » et « dataset » en « datasse ». Les mots que le correcteur laisse
tranquilles y sont aussi : ses propositions changent avec la phrase.
"""

from __future__ import annotations

import re

_WORDS = """
alpha backtest backtesting backtests bearish benchmark benchmarks bond bonds breakout broker
brokers bullish call calls carry cash cashflow cashflows collateral convexity coupon covenant
drawdown drawdowns duration equity forward forwards fund funds gamma hedge hedger hedges hedging
leverage long margin margins pricer pricing put puts quant quants ratio risk scalping sharpe
short skew smile sortino spread spreads strike strikes swap swaps swaption swaptions swing theta
tracking trade trader traders trades trading vega volatility yield yields

backend branch bug bugfix bugs build cloud commit commits data dataset datasets deploy deployer
framework frameworks frontend hotfix login logs machine learning merge merger notebook notebooks
pipeline pipelines prompt prompts pull push release releases request requests script scripts
staging token tokens update updates upgrade

asap backlog brainstorming briefing burnout business coaching deadline deadlines deck desk
feature features feedback feedbacks follow freelance lead leads mail mails manager managers
meeting meetings newsletter onboarding pitch planning podcast process reporting review reviews
roadmap scrum setup slide slides sprint sprints startup startups stream team timing weekly workflow
workshop workshops
"""
_WORK_WORDS = frozenset(_WORDS.split())
_WORD = re.compile(r"\w+")


def loses_work_word(wrong: str, fix: str) -> bool:
    """Vrai si la correction ferait disparaître un mot de travail de `wrong`."""
    lost = set(_WORD.findall(wrong)) - set(_WORD.findall(fix))
    return any(word.lower() in _WORK_WORDS for word in lost)
