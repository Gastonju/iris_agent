"""Mots qui rattachent un titre de presse, en anglais, à un sujet ou à un événement.

Essayés le 26 décembre 2026 sur 411 000 titres d'une année entière. Ils laissent passer quelques
titres de trop, et en manquent : ils servent à comparer un mois à l'autre, pas à compter juste.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from modules.portfolio.entities.news import Event
from modules.portfolio.entities.trend import Topic

# À augmenter dès qu'un motif change : les jours comptés avec l'ancien sont alors relus.
READING = 2

_ARTIFICIAL_INTELLIGENCE = r"\bA\.?I\.?\b(?! Jazeera)"
# « 226 billion parameters » compte la taille d'un modèle, pas de l'argent.
_NOT_MONEY = (
    r"(?![ -](?:param|token|user|gallon|lit(?:er|re)|people|view|download|device|transistor|quer"
    r"|message|time|year|record|image|video|password)\w*)"
)
_BIG_MONEY = (
    rf"(?i:\b(?:b|tr)illions?\b{_NOT_MONEY}|\d ?bn\b|\bcapex\b|\bspending\b|\bpower demand\b)"
)
_DATA_CENTRES = r"(?i:\bdata cent(?:er|re)s?\b|\bhyperscalers?\b|\bnvidia\b|\bopenai\b)"
_RATES = r"(?:interest |key |policy |benchmark |repo |main )rates?"
# « Rate hike » est aussi une hausse du prix de l'eau ou de l'électricité.
_BILLS = (
    r"(?!.*\b(?:utilit\w+|water|sewer|electric\w*|insur\w*|premiums?|ratepayers?|customers?"
    r"|\w*power|hydro|natural gas|xcel|peco|duke energy|pg&e|city council|savings rate)\b)"
)
_GAS = r"natural gas|f?lng|gas (?:suppl|storage|pipeline|field|export|import|market)\w*"
_EUROPE = (
    r"europe\w*|eu|ttf|dutch|netherlands|german\w*|brit(?:ain|ish)|uk|norw\w+|ital\w+|fr(?:ance|ench)"
    r"|spain|spanish|nord stream|russia\w*|ukrain\w*"
)
_AMERICA = (
    r"henry hub|u\.s\.?|america\w*|united states|texas|permian|appalachia\w*|marcellus|haynesville"
    r"|louisiana|eia"
)
_CHIPS = r"(?:chips?|semiconductors?|nvidia|asml|rare[- ]earths?|critical minerals?)"
_BAN = r"(?:ban(?:s|ned)?|curbs?|restrict\w*|smuggl\w*|export (?:control|rule|licen[cs]e)s?)"


def _words(pattern: str) -> re.Pattern[str]:
    """Mots entiers, en minuscules comme en majuscules."""
    return re.compile(rf"(?i)\b(?:{pattern})\b")


TOPICS: Mapping[Topic, re.Pattern[str]] = {
    Topic.OIL: _words(
        r"crude|opec\+?|brent (?:crude|oil|price|futures|at|above|below|near|tops|hits)"
        r"|oil (?:price|market|suppl|export|import|output|production|demand|tanker|refiner|stock"
        r"|field|giant|compan|major|rig|sanction|futures)\w*|(?:price|barrel)s? of oil"
        r"|oil (?:rises|falls|jumps|drops|slips|gains|climbs|surges|soars|slides|steady|settles)"
    ),
    Topic.GAS: re.compile(
        rf"(?i)^(?=.*\b(?:{_GAS})\b)(?=.*\b(?:(?-i:US\b)|(?:{_AMERICA})(?!\w)))"
        # Sans pays, le prix du gaz est en anglais celui de New York.
        rf"|^(?!.*\b(?:{_EUROPE})\b).*\bnatural gas (?:price|futures|forward|inventor)"
    ),
    # Le gaz liquéfié voyage par bateau : ce qui arrive au Qatar fait aussi le prix en Europe.
    Topic.EUROPEAN_GAS: re.compile(
        rf"(?i)\b(?:f?lng|ttf)\b"
        rf"|^(?=.*\b(?:{_GAS}|gas prices?)\b)(?=.*\b(?:{_EUROPE}|qatar\w*)\b)"
    ),
    Topic.GOLD: _words(
        r"bullion|price of gold|gold (?:price|rate|hits|record|rall|falls|slips|rises|steadies"
        r"|futures|demand|reserves|jumps|drops|gains|climbs)\w*"
    ),
    Topic.SILVER: _words(
        r"silver (?:price|rate|hits|rall|falls|slips|rises|futures|demand|jumps|drops|gains"
        r"|climbs|surges)\w*"
    ),
    Topic.COPPER: re.compile(
        r"(?i)\bcopper\b(?!.*\b(?:theft|thie|stolen|steal|wire|pipe|river|canyon|harbor|mountain)"
        r"\w*)"
    ),
    Topic.AGRICULTURE: _words(
        r"food prices|(?:wheat|corn|soybeans?|maize|grain|cocoa|coffee|sugar|crop|fertili[sz]er) "
        r"(?:price|futures|market|export|import|suppl|harvest|yield|shortage|output|production)\w*"
    ),
    Topic.RARE_EARTHS: _words(r"rare[- ]earths?|critical minerals?"),
    Topic.URANIUM: _words(
        r"uranium|nuclear (?:power|energy|plant|reactor|fuel)s?|small modular reactors?"
    ),
    Topic.CLEAN_ENERGY: _words(
        r"renewables?|offshore wind|green hydrogen|wind (?:farm|power|energy|turbine)s?"
        r"|solar (?:power|energy|farm|panel|project|plant)s?"
    ),
    Topic.POWER_GRIDS: _words(
        r"transmission lines?"
        r"|(?:power|electric(?:al|ity)?) (?:grid|network|transmission|demand|transformer)s?"
    ),
    Topic.BATTERIES: _words(
        r"lithium|gigafactory|solid[- ]state batter\w+"
        r"|battery (?:plant|factory|maker|storage|suppl|material|technolog|cell|recycl|energy)\w*"
    ),
    Topic.SEMICONDUCTORS: _words(
        r"semiconductors?|chip ?makers?|(?:ai|memory|computer|advanced) chips?"
        r"|chip (?:stock|export|plant|factory|maker|industry|design|giant|sale)s?"
        r"|nvidia|tsmc|asml|sk hynix|micron technology"
    ),
    Topic.ARTIFICIAL_INTELLIGENCE: re.compile(
        rf"{_ARTIFICIAL_INTELLIGENCE}"
        r"|(?i:\b(?:artificial intelligence|openai|anthropic|chatgpt|generative ai)\b)"
    ),
    Topic.CYBERSECURITY: _words(
        r"cyber[- ]?(?:attack|secur|crime|threat|criminal|defen[cs]e)\w*|ransomware|data breach\w*"
        r"|hackers?|phishing"
    ),
    Topic.QUANTUM: _words(
        r"quantum (?:comput|technolog|chip|processor|physics|science|research|startup|stock)\w*"
    ),
    Topic.SPACE: _words(
        r"spacex|satellites?(?! (?:town|cit|campus|office|clinic|tv|radio))|starlink"
        r"|starship|nasa|blue origin|rocket (?:launch|lab|engine)"
        r"|space (?:industry|station|launch|agency|economy|force|mission)"
    ),
    Topic.ROBOTICS: re.compile(
        r"(?i)\b(?:robots?|robotics|robotaxis?|humanoids?)\b(?!.*\b(?:vacuum|mop|mower)s?\b)"
    ),
    Topic.DEFENCE: _words(
        r"defen[cs]e (?:stock|spend|budget|contract|industr|deal|compan|firm)\w*|rearm\w*"
        r"|military (?:spending|budget|contract)|arms (?:deal|sale|maker|export)s?"
        r"|lockheed|rheinmetall|raytheon"
    ),
    Topic.BIOTECH: _words(
        r"biotech\w*|gene (?:therap|edit)\w*|clinical trials?|crispr"
        r"|phase (?:2|3|ii|iii) (?:trial|stud|data|clinical|result)\w*"
    ),
    Topic.WATER: _words(
        r"water (?:infrastructure|utilit|treatment|shortage|crisis|scarcity)\w*"
        r"|desalination|wastewater|drought"
    ),
    Topic.LUXURY: re.compile(
        r"(?i)\b(?:lvmh|kering|gucci|(?<!federated )herm[eè]s|richemont|louis vuitton"
        r"|luxury (?:brand|goods|market|sales|group|fashion|sector|retail)\w*)\b(?!.*\bmane\b)"
    ),
}
EVENTS: Mapping[Event, re.Pattern[str]] = {
    Event.OIL_ROUTE: _words(
        r"hormuz|bab[- ]el[- ]mandeb|oil (?:embargo|blockade)"
        r"|(?:red sea|houthis?)\b.*\b(?:ships?|shipping|tankers?|vessels?)"
        r"|tankers?\b.*\b(?:seiz|attack|strike|struck|blockade|mines?)\w*"
    ),
    Event.AI_SPENDING: re.compile(
        rf"(?:{_ARTIFICIAL_INTELLIGENCE}|{_DATA_CENTRES}).*{_BIG_MONEY}"
        rf"|{_BIG_MONEY}.*(?:{_ARTIFICIAL_INTELLIGENCE}|{_DATA_CENTRES})"
    ),
    Event.RATE_CUTS: re.compile(
        rf"(?i)^{_BILLS}.*\b(?:"
        r"(?<!crime )(?<!tax )rate[- ]cuts?"
        rf"|(?:cut|lower|slash|reduc|trim)\w* (?:its |the )?{_RATES}"
        r"|interest rates? cut)\b"
    ),
    Event.RATE_HIKES: re.compile(
        rf"(?i)^{_BILLS}.*\b(?:"
        rf"rate[- ]hikes?|(?:hik|rais|lift|increas)\w* (?:its |the )?{_RATES}"
        r"|(?:interest|repo|policy|key|bank) rates? (?:hike|rise|increase)s?)\b"
    ),
    Event.TRADE_WAR: re.compile(
        r"(?i)\btrade (?:war|tension|dispute)s?\b|(?<!power )(?<!electricity )\btariffs?\b"
        r"(?!.*\b(?:electric\w*|power|water|telecom|bus|taxi|grid|energy|hotel)\b)"
    ),
    Event.CHIP_CURBS: _words(rf"{_CHIPS}\b.*\b{_BAN}|export {_BAN}\b.*\b{_CHIPS}"),
    Event.REARMAMENT: re.compile(
        r"(?i)^(?!.*\b(?:fc|premier league|transfer|striker|midfield\w*|man (?:united|city|utd)"
        r"|arsenal|chelsea|liverpool|tottenham)\b).*\b(?:"
        r"(?:defen[cs]e|military|nato) (?:spending|budget|expenditure|procurement|contract)s?"
        r"|rearm(?:ament|ing|s)?|nato\b.*\bgdp)\b"
    ),
}
# Sites dont un article peut être proposé : agences, journaux et presse spécialisée reconnus. Les
# autres sont comptés, jamais montrés : on y trouve des communiqués payés et des copies.
SHOWN_SITES = frozenset(
    """
    reuters.com apnews.com bbc.com bbc.co.uk cnbc.com theguardian.com bloomberg.com ft.com wsj.com
    nytimes.com washingtonpost.com economist.com marketwatch.com barrons.com fortune.com
    businessinsider.com cbsnews.com nbcnews.com abcnews.com npr.org latimes.com usatoday.com
    axios.com politico.com politico.eu thehill.com time.com bostonglobe.com seattletimes.com
    independent.co.uk telegraph.co.uk thetimes.co.uk sky.com itv.com cityam.com irishtimes.com
    rte.ie dw.com france24.com rfi.fr lemonde.fr euronews.com swissinfo.ch cbc.ca globalnews.ca
    financialpost.com theglobeandmail.com bnnbloomberg.ca abc.net.au smh.com.au theage.com.au
    afr.com scmp.com nikkei.com japantimes.co.jp koreaherald.com koreatimes.co.kr yna.co.kr
    taipeitimes.com straitstimes.com businesstimes.com.sg channelnewsasia.com thehindu.com
    thehindubusinessline.com livemint.com business-standard.com indianexpress.com
    hindustantimes.com indiatimes.com moneycontrol.com arabnews.com thenationalnews.com
    aljazeera.com oilprice.com mining.com kitco.com world-nuclear-news.org spacenews.com
    defensenews.com techcrunch.com theverge.com wired.com arstechnica.com tomshardware.com
    theregister.com siliconangle.com digitimes.com eetimes.com datacenterdynamics.com nature.com
    pv-magazine.com utilitydive.com maritime-executive.com hellenicshippingnews.com
    insurancejournal.com bankinfosecurity.com
    """.split()
)
