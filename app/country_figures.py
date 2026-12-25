"""Official figures about countries: people, economy, prices, work, health, energy. From the World Bank's open data.

"What is India's GDP?", "how big is Canada?" and "which countries have the most people?" were answered from the model's memory, and
"draw a chart of the population of Europe" painted a picture with invented figures (2026-12-22). The World Bank publishes about 1,500
series for 217 countries, without a key, renewed several times a year. Every reply names the series and the year of the figure.

Surface areas come from the United Nations' yearbook, because the World Bank's series counts sea waters for some countries (Canada 15.6
million km², Monaco 75 km²). The questions are read by fixed patterns that have to fit the whole sentence, so "why is India's population growing?" or "the population
of pandas in China" stay with the brain and the web.
"""
from __future__ import annotations

import gzip
import json
import logging
import re
import threading
import time
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)
TOOL_NAMES = ("country_figures",)
_API = "https://api.worldbank.org/v2/country/"
_KEEP = 24 * 3600
#: How long HAYAT leaves the World Bank alone after it didn't answer.
_WAIT = 300
_OLD = 6                                                               # a figure older than this many years is called old


@dataclass(frozen=True)
class Figure:
    code: str
    name: str
    words: str
    form: str
    adds: bool = False                                                 # the figures of several countries can be added up
    least: str = "lowest"
    most: str = "highest"


#: In the order in which they are looked for: "GDP per person" before "GDP".
FIGURES = {
    "gdp_person_ppp": Figure("NY.GDP.PCAP.PP.CD", "GDP per person at local prices (PPP)", r"gdp\s+(?:\(?ppp\)?\s+)?per\s+(?:capita|person|head)\s*[,(]?\s*(?:at\s+|in\s+|by\s+)?(?:ppp|purchasing\s+power(?:\s+parity)?)\)?|gdp\s+\(?ppp\)?\s+per\s+(?:capita|person|head)", "usd"),
    "gdp_person": Figure("NY.GDP.PCAP.CD", "GDP per person", r"(?:gdp|gross\s+domestic\s+product)\s+per\s+(?:capita|person|head|inhabitant)|per\s+capita\s+gdp", "usd"),
    "income": Figure("NY.GNP.PCAP.CD", "average income (GNI per person)", r"average\s+(?:national\s+)?income|(?:gni|gnp|national\s+income|income)\s+per\s+(?:capita|person|head)|per\s+capita\s+income", "usd"),
    "gdp_growth": Figure("NY.GDP.MKTP.KD.ZG", "economic growth", r"(?:real\s+)?(?:gdp|economic|economy)\s+growth(?:\s+rate)?|growth\s+of\s+the\s+economy", "percent"),
    "gdp": Figure("NY.GDP.MKTP.CD", "GDP", r"(?:total\s+|nominal\s+)?(?:gdp|gross\s+domestic\s+product)|(?:national\s+)?economy|economic\s+output|size\s+of\s+(?:the|its)\s+economy", "usd", adds=True, most="largest", least="smallest"),
    "population_growth": Figure("SP.POP.GROW", "population growth", r"population\s+growth(?:\s+rate)?|growth\s+of\s+the\s+population", "percent"),
    "density": Figure("EN.POP.DNST", "population density", r"population\s+density|people\s+per\s+(?:square\s+(?:kilomet(?:re|er)|km)|km2|km²)", "density"),
    "urban": Figure("SP.URB.TOTL.IN.ZS", "share of people in towns and cities", r"urban\s+(?:population|share)|urbani[sz]ation(?:\s+rate)?|(?:share|percentage)\s+of\s+(?:the\s+)?(?:people|population)\s+(?:living\s+)?in\s+(?:towns|cities|towns\s+and\s+cities)", "percent"),
    "over_65": Figure("SP.POP.65UP.TO.ZS", "share of people aged 65 and older", r"(?:(?:share|percentage)\s+of\s+(?:the\s+)?)?(?:people|population|pensioners)\s+(?:over|aged|above|older\s+than)\s+65(?:\s+and\s+(?:over|above|older))?|elderly\s+population|share\s+of\s+(?:old|elderly|older)\s+people", "percent"),
    "under_15": Figure("SP.POP.0014.TO.ZS", "share of children under 15", r"(?:(?:share|percentage)\s+of\s+)?(?:children|people|population)\s+(?:under|below|younger\s+than)\s+15|child\s+population|share\s+of\s+children", "percent"),
    "population": Figure("SP.POP.TOTL", "population", r"(?:total\s+)?population(?:\s+size)?|number\s+of\s+(?:people|inhabitants|residents|citizens)", "people", adds=True, most="largest", least="smallest"),
    "youth_unemployment": Figure("SL.UEM.1524.ZS", "youth unemployment", r"youth\s+(?:unemployment|joblessness)(?:\s+rate)?|unemployment(?:\s+rate)?\s+(?:among|of|for)\s+(?:the\s+)?(?:young(?:\s+people)?|youth)", "percent"),
    "unemployment": Figure("SL.UEM.TOTL.ZS", "unemployment", r"(?:total\s+)?(?:unemployment|jobless(?:ness)?)(?:\s+rate)?|rate\s+of\s+unemployment", "percent"),
    "inflation": Figure("FP.CPI.TOTL.ZG", "inflation", r"(?:consumer\s+(?:price\s+)?|price\s+)?inflation(?:\s+rate)?|rate\s+of\s+inflation", "percent"),
    "life_expectancy_women": Figure("SP.DYN.LE00.FE.IN", "life expectancy of women", r"(?:female|women['’]?s)\s+life\s*expectancy|life\s*expectancy\s+(?:of|for|among)\s+(?:women|females|girls)", "years", most="longest", least="shortest"),
    "life_expectancy_men": Figure("SP.DYN.LE00.MA.IN", "life expectancy of men", r"(?:male|men['’]?s)\s+life\s*expectancy|life\s*expectancy\s+(?:of|for|among)\s+(?:men|males|boys)", "years", most="longest", least="shortest"),
    "life_expectancy": Figure("SP.DYN.LE00.IN", "life expectancy", r"life\s*(?:expectancy|span)(?:\s+at\s+birth)?", "years", most="longest", least="shortest"),
    "infant_mortality": Figure("SP.DYN.IMRT.IN", "infant mortality (deaths before the first birthday)", r"infant\s+(?:mortality|death)(?:\s+rate)?", "infants"),
    "child_mortality": Figure("SH.DYN.MORT", "child mortality (deaths before the fifth birthday)", r"child\s+(?:mortality|deaths?)(?:\s+rate)?|under[\s-](?:5|five)\s+mortality(?:\s+rate)?", "children_dying"),
    "maternal_mortality": Figure("SH.STA.MMRT", "deaths of mothers at birth", r"maternal\s+(?:mortality|deaths?)(?:\s+(?:rate|ratio))?", "mothers"),
    "birth_rate": Figure("SP.DYN.CBRT.IN", "birth rate", r"birth\s*rate", "births"),
    "death_rate": Figure("SP.DYN.CDRT.IN", "death rate", r"(?:death|mortality)\s+rate", "deaths"),
    "fertility": Figure("SP.DYN.TFRT.IN", "fertility rate", r"fertility(?:\s+rate)?|(?:number\s+of\s+)?(?:children|births|babies)\s+per\s+woman", "children"),
    "poverty": Figure("SI.POV.DDAY", "extreme poverty", r"(?:extreme\s+)?poverty(?:\s+rate)?", "percent"),
    "inequality": Figure("SI.POV.GINI", "income inequality (Gini index)", r"(?:income\s+)?inequality|gini(?:\s+(?:index|coefficient|score))?", "gini"),
    "literacy": Figure("SE.ADT.LITR.ZS", "literacy", r"(?:adult\s+)?literacy(?:\s+rate)?", "percent"),
    "internet": Figure("IT.NET.USER.ZS", "share of people online", r"internet\s+(?:users?|use|usage|access|penetration)|(?:(?:share|percentage)\s+of\s+)?people\s+(?:online|(?:on|using|with)\s+(?:the\s+)?internet(?:\s+access)?)", "percent"),
    "co2_person": Figure("EN.GHG.CO2.PC.CE.AR5", "CO₂ per person", r"(?:co2|co₂|carbon(?:\s+dioxide)?)\s+(?:emissions?\s+|output\s+)?per\s+(?:capita|person|head)|per\s+capita\s+(?:co2|co₂|carbon(?:\s+dioxide)?)(?:\s+emissions?)?", "tonnes"),
    "co2": Figure("EN.GHG.CO2.MT.CE.AR5", "CO₂ emissions", r"(?:total\s+)?(?:co2|co₂|carbon(?:\s+dioxide)?)(?:\s+(?:emissions?|output|footprint))?", "megatonnes", adds=True),
    "renewables": Figure("EG.FEC.RNEW.ZS", "share of renewable energy", r"(?:share\s+of\s+)?renewables?(?:\s+energy)?(?:\s+(?:share|use|consumption))?", "percent"),
    "electricity": Figure("EG.USE.ELEC.KH.PC", "electricity use per person", r"(?:electricity|power)\s+(?:use|consumption|usage)(?:\s+per\s+(?:capita|person|head))?", "kwh"),
    "military_share": Figure("MS.MIL.XPND.GD.ZS", "military spending as a share of GDP", r"(?:military|defen[cs]e)\s+(?:spending|budget|expenditure)\s+(?:as\s+a\s+(?:share|percentage|percent)|in\s+percent)\s+of\s+(?:the\s+)?gdp", "percent"),
    "soldiers": Figure("MS.MIL.TOTL.P1", "armed forces", r"(?:armed\s+forces|army|military)(?:\s+(?:size|personnel|strength))?|(?:number\s+of\s+)?(?:soldiers|troops)|size\s+of\s+(?:the|its)\s+(?:army|military|armed\s+forces)", "people", adds=True, most="largest", least="smallest"),
    "military": Figure("MS.MIL.XPND.CD", "military spending", r"(?:military|defen[cs]e|army)\s+(?:spending|budget|expenditure|expenses)", "usd", adds=True),
    "area": Figure("", "area", r"(?:total\s+|surface\s+|land\s+)?area|land\s*mass|size", "km2", adds=True, most="largest", least="smallest"),
    "forest": Figure("AG.LND.FRST.ZS", "share of forest", r"(?:share\s+of\s+)?forests?(?:\s+(?:area|cover(?:age)?|share))?|woodland", "percent"),
    "health": Figure("SH.XPD.CHEX.GD.ZS", "health spending as a share of GDP", r"health\s*(?:care)?\s+(?:spending|expenditure|budget)(?:\s+as\s+a\s+(?:share|percentage)\s+of\s+(?:the\s+)?gdp)?", "percent"),
    "doctors": Figure("SH.MED.PHYS.ZS", "number of doctors per 1,000 people", r"(?:number\s+of\s+)?(?:doctors|physicians)(?:\s+per\s+(?:1,?000\s+(?:people|inhabitants)|capita|person|head))?", "per_1000"),
    "hospital_beds": Figure("SH.MED.BEDS.ZS", "number of hospital beds per 1,000 people", r"(?:number\s+of\s+)?hospital\s+beds(?:\s+per\s+(?:1,?000\s+(?:people|inhabitants)|capita|person|head))?", "per_1000"),
    "smoking": Figure("SH.PRV.SMOK", "share of adults who use tobacco", r"(?:share\s+of\s+)?smok(?:ing|ers)(?:\s+rate)?|tobacco\s+use", "percent"),
    "overweight": Figure("SH.STA.OWAD.ZS", "share of overweight adults", r"(?:share\s+of\s+)?overweight(?:\s+(?:people|adults|rate))?", "percent"),
    "alcohol": Figure("SH.ALC.PCAP.LI", "alcohol per person", r"alcohol(?:\s+(?:consumption|use|drinking))?(?:\s+per\s+(?:capita|person|head))?", "litres"),
    "hiv": Figure("SH.DYN.AIDS.ZS", "share of people with HIV", r"hiv(?:\s*/\s*aids)?(?:\s+(?:rate|prevalence))?|aids(?:\s+rate)?", "percent"),
    "air": Figure("EN.ATM.PM25.MC.M3", "fine dust in the air (PM2.5)", r"(?:air\s+)?(?:pollution|quality)|pm\s?2\.?5|fine\s+dust", "dust"),
    "water": Figure("SH.H2O.BASW.ZS", "share of people with basic drinking water", r"(?:access\s+to\s+)?(?:clean|drinking|safe)\s+(?:drinking\s+)?water(?:\s+access)?", "percent"),
    "road_deaths": Figure("SH.STA.TRAF.P5", "deaths in road traffic", r"(?:road|traffic|road\s+traffic|car)\s+(?:deaths|fatalities)(?:\s+rate)?", "per_100000"),
    "nuclear": Figure("EG.ELC.NUCL.ZS", "share of nuclear power in electricity", r"(?:share\s+of\s+)?nuclear\s+(?:power|energy|electricity)(?:\s+share)?", "percent"),
    "immigrants_number": Figure("SM.POP.TOTL", "number of immigrants", r"number\s+of\s+(?:immigrants|migrants|foreigners)", "people", adds=True, most="largest", least="smallest"),
    "immigrants": Figure("SM.POP.TOTL.ZS", "share of immigrants", r"(?:(?:share|percentage)\s+of\s+)?(?:immigrants|migrants|foreigners|foreign[\s-]born(?:\s+(?:people|population))?)|immigration", "percent"),
    "women_working": Figure("SL.TLF.CACT.FE.ZS", "share of women in the workforce", r"(?:share\s+of\s+)?(?:working\s+women|women\s+(?:in\s+work|working|at\s+work|in\s+the\s+(?:work\s*force|labou?r\s+force)))|female\s+(?:labou?r\s+force\s+participation|employment)(?:\s+rate)?", "percent"),
    "research": Figure("GB.XPD.RSDV.GD.ZS", "spending on research and development as a share of GDP", r"(?:research(?:\s+and\s+development)?|r\s*&\s*d)\s+(?:spending|expenditure|budget)", "percent"),
    "patents": Figure("IP.PAT.RESD", "patent applications", r"(?:number\s+of\s+)?patents?(?:\s+applications?)?", "count", adds=True, most="most", least="fewest"),
    "foreign_investment": Figure("BX.KLT.DINV.CD.WD", "foreign direct investment", r"(?:direct\s+)?foreign\s+(?:direct\s+)?investment|fdi", "usd", adds=True),
    "reserves": Figure("FI.RES.TOTL.CD", "gold and currency reserves", r"(?:foreign\s+(?:currency\s+|exchange\s+)?|currency\s+|gold\s+and\s+(?:foreign\s+)?currency\s+)?reserves", "usd", adds=True),
    "current_account": Figure("BN.CAB.XOKA.GD.ZS", "current account balance as a share of GDP", r"current\s+account(?:\s+(?:balance|surplus|deficit))?", "percent"),
    "manufacturing": Figure("NV.IND.MANF.ZS", "share of manufacturing in the economy", r"(?:share\s+of\s+)?manufacturing(?:\s+share)?", "percent"),
    "farming": Figure("NV.AGR.TOTL.ZS", "share of farming in the economy", r"(?:share\s+of\s+)?(?:agriculture|farming)(?:\s+share)?", "percent"),
    "education": Figure("SE.XPD.TOTL.GD.ZS", "state spending on education as a share of GDP", r"(?:education|school)\s+(?:spending|expenditure|budget)(?:\s+as\s+a\s+(?:share|percentage)\s+of\s+(?:the\s+)?gdp)?", "percent"),
    "exports": Figure("NE.EXP.GNFS.CD", "exports", r"(?:total\s+)?exports?", "usd", adds=True),
    "imports": Figure("NE.IMP.GNFS.CD", "imports", r"(?:total\s+)?imports?", "usd", adds=True),
    "women_in_parliament": Figure("SG.GEN.PARL.ZS", "share of women in parliament", r"(?:(?:share|percentage|number)\s+of\s+)?women\s+in\s+(?:the\s+)?parliament", "percent"),
    "murders": Figure("VC.IHR.PSRC.P5", "murder rate", r"(?:murder|homicide)(?:s|\s+rate)?", "murders"),
    "remittances": Figure("BX.TRF.PWKR.CD.DT", "money sent home by people abroad", r"remittances", "usd", adds=True),
}
#: Groups of countries. A code is the World Bank's own total; without one the members are added up where that makes sense.
_EU = "AUT BEL BGR HRV CYP CZE DNK EST FIN FRA DEU GRC HUN IRL ITA LVA LTU LUX MLT NLD POL PRT ROU SVK SVN ESP SWE"
GROUPS = {
    "world": ("the world", "WLD", "", r"the\s+(?:whole\s+|entire\s+)?world|world(?:wide)?|globally|(?:the\s+)?(?:planet\s+)?earth|the\s+(?:planet|globe)"),
    "eu": ("the European Union", "EUU", _EU, r"(?:the\s+)?(?:eu|e\.u\.|european\s+union)"), "euro area": ("the euro area", "EMU", "", r"(?:the\s+)?(?:euro\s*zone|euro\s+area)"),
    "sub-saharan africa": ("Sub-Saharan Africa", "SSF", "", r"sub[\s-]saharan\s+africa"), "latin america": ("Latin America and the Caribbean", "LCN", "", r"latin\s+america(?:\s+and\s+the\s+caribbean)?"),
    "africa": ("Africa", "", "Africa", r"africa"), "asia": ("Asia", "", "Asia", r"asia"), "europe": ("Europe", "", "Europe", r"europe"), "north america": ("North America", "", "North America", r"north\s+america"),
    "south america": ("South America", "", "South America", r"south\s+america"), "oceania": ("Oceania", "", "Oceania", r"oceania"),
    "middle east": ("the Middle East", "", "BHR EGY IRN IRQ ISR JOR KWT LBN OMN PSE QAT SAU SYR TUR ARE YEM", r"(?:the\s+)?middle\s+east"),
    "g7": ("the G7", "", "CAN FRA DEU ITA JPN GBR USA", r"(?:the\s+)?g\s?7(?:\s+countries)?"), "g20": ("the 19 countries of the G20", "", "ARG AUS BRA CAN CHN FRA DEU IND IDN ITA JPN KOR MEX RUS SAU ZAF TUR GBR USA", r"(?:the\s+)?g\s?20(?:\s+countries)?"),
    "brics": ("the BRICS", "", "BRA RUS IND CHN ZAF EGY ETH IRN ARE IDN", r"(?:the\s+)?brics(?:\s+countries)?"), "asean": ("ASEAN", "", "BRN KHM IDN LAO MYS MMR PHL SGP THA VNM TLS", r"(?:the\s+)?asean(?:\s+countries)?|south[\s-]?east\s+asia"),
    "gulf": ("the Gulf states", "", "BHR KWT OMN QAT SAU ARE", r"(?:the\s+)?gulf(?:\s+(?:states|countries|region))?|(?:the\s+)?gcc"), "nordic": ("the Nordic countries", "", "DNK FIN ISL NOR SWE", r"(?:the\s+)?nordic\s+(?:countries|states|region)|the\s+nordics"),
    "scandinavia": ("Scandinavia", "", "DNK NOR SWE", r"scandinavia"), "baltic": ("the Baltic states", "", "EST LVA LTU", r"(?:the\s+)?baltic\s+(?:states|countries)|the\s+baltics"),
}
_GROUP_ADJECTIVE = {"african": "africa", "asian": "asia", "european": "europe", "north american": "north america", "south american": "south america", "eu": "eu", "middle eastern": "middle east", "latin american": "latin america", "g7": "g7", "g20": "g20", "brics": "brics", "asean": "asean", "gulf": "gulf", "nordic": "nordic"}
_DIVIDED = ("europe", "asia")
#: On the World Bank's list, but no states of their own: left out of rankings.
_TERRITORIES = frozenset("ABW ASM BMU VGB CYM CHI CUW FRO PYF GIB GRL GUM HKG IMN MAC NCL MNP PRI SXM MAF TCA VIR".split())
_AREA_YEAR = 2022
_SOURCES = re.compile(r"Source: (?:World Bank, series|United Nations Demographic Yearbook|(?:Wikidata \(Q\d+\) and )?GeoNames)")


class NotKnown(ValueError):
    """A figure the World Bank does not have. The text is an answer."""

    for_owner = True


# ---------------------------------------------------------------------- the countries and their names
@cache
def _countries() -> dict[str, tuple[str, str, tuple[str, ...], tuple[str, ...]]]:
    return {code: (name, continent, tuple(others), tuple(adjectives)) for code, (name, continent, others, adjectives, _area) in _table().items()}


@cache
def _table() -> dict[str, list[Any]]:
    return json.loads((Path(__file__).parent / "assets" / "countries.json").read_text(encoding="utf-8"))["countries"]


def _key(name: str) -> str:
    return re.sub(r"^the\s+", "", " ".join(str(name).casefold().replace("’", "'").split()))


@cache
def _names() -> dict[str, str]:
    """Every name in small letters -> the country's code or "group:…"."""
    found = {_key(name): code for code, (name, *_rest) in _countries().items()}
    for code, (_name, _continent, others, _adjectives) in _countries().items():
        found.update({_key(other): code for other in others})
    found.update({code.casefold(): code for code in _countries() if code not in ("AND", "CAN", "PER", "TON", "GUM", "COM", "NOR", "MAR")})
    return found


@cache
def _adjectives() -> dict[str, str]:
    return {word: code for code, (_name, _continent, _others, words) in _countries().items() for word in words}


def place_named(name: str) -> str:
    """ "India" -> "IND", "the EU" -> "group:eu", "German" -> "DEU"; "" when it is no country."""
    wanted = _key(name)
    if code := _names().get(wanted) or _adjectives().get(wanted):
        return code
    return next((f"group:{key}" for key, (_said, _code, _members, words) in GROUPS.items() if re.fullmatch(words, wanted, re.I) or re.fullmatch(words, "the " + wanted, re.I)), "")


def said_place(place: str) -> str:
    if place.startswith("group:"):
        return GROUPS[place[6:]][0]
    return _countries()[place][0]


def _start(name: str) -> str:
    return name[:1].upper() + name[1:]


def _members(group: str) -> list[str]:
    members = GROUPS[group][2]
    if not members:
        return []
    return [code for code, row in _countries().items() if row[1] == members] if members in {row[1] for row in _countries().values()} else members.split()


# ---------------------------------------------------------------------- how it is asked for
_YEAR = r"(?:19[6-9]\d|20[0-3]\d)"
_NUMBER = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "few": 5, "couple of": 2}
_COUNT = r"\d{1,2}|" + "|".join(name.replace(" ", r"\s+") for name in _NUMBER)
_TIME = (rf"(?:[\s,]+(?P<since3>{_YEAR})\s*(?:to|until|till|through|-|–)\s*(?P<until3>{_YEAR})|[\s,]+(?:(?:in|for|as\s+of|back\s+in)\s+)?(?P<year>{_YEAR})|\s+(?:since|from)\s+(?P<since>{_YEAR})(?:\s*(?:to|until|till|through|-|–)\s*(?P<until>{_YEAR}|now|today))?|\s+between\s+(?P<since2>{_YEAR})\s+and\s+(?P<until2>{_YEAR})"
         rf"|\s+(?:over|in|for|during)\s+the\s+(?:last|past)\s+(?P<last>{_COUNT})\s+(?P<unit>years|decades)|\s+(?P<over>over\s+(?:time|the\s+(?:years|decades)))|\s+(?P<now>(?:right\s+)?now|today|currently|at\s+the\s+moment|these\s+days|this\s+year|last\s+year))?")
_LEAD = r"(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:(?:please|and|now|so)\s+)*(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?(?:(?:tell\s+me|do\s+you\s+know|find\s+out|look\s+up|check|i(?:['’]d|\s+would)\s+like\s+to\s+know|i\s+want\s+to\s+know|i\s+wonder)\s*,?\s*)?(?:about\s+)?"
_END = r"(?:\s*,?\s*please)?\s*[?.!]*$"
_WHAT = r"(?:(?:what|how\s+(?:high|big|large|low|much|long|many))(?:['’]?s|\s+(?:is|was|are|were))?\s+|(?:show|give|tell)\s+(?:me\s+)?|find\s+)?(?:the\s+)?(?:(?:current|latest|newest|total|average|overall|exact|official|present|annual|yearly|average\s+annual)\s+)*"
_CHART = r"(?:(?:chart|graph|plot|diagram)s?)"
_MAP = r"(?:(?:colou?red|colou?r|simple|nice|big|small|political|new|heat|choropleth|interactive)\s+)*(?:(?:world|global)\s+)?(?:heat)?map(?:\s+of\s+(?:the\s+)?(?:whole\s+)?world)?"
#: Everywhere: "inflation around the world", "birth rates worldwide".
_WORLDWIDE = r"(?:(?:around|across|all\s+over|throughout)\s+the\s+(?:whole\s+|entire\s+)?(?:world|globe)|world\s*wide|globally)"
_DRAW = (r"(?:(?:show(?:\s+me)?|draw(?:\s+me)?|make(?:\s+me)?|create|plot|put|give\s+me|generate|display|visuali[sz]e|let\s+me\s+see|(?:can|could|may)\s+i\s+see|i(?:['’]d|\s+would)\s+like(?:\s+to\s+see)?|i\s+(?:want|need)(?:\s+to\s+see)?)\s+)?"
         r"(?:(?:a|an|the)\s+)?")
_KIND = r"(?:(?P<kind>bar|column|line|pie)\s+)?"
_AS_CHART = rf"(?P<chart>\s+(?:as|in|on)\s+(?:an?\s+)?{_KIND}{_CHART})?"
_BIGGER = {"bigger": ("area", 1), "larger": ("area", 1), "smaller": ("area", -1), "richer": ("gdp_person", 1), "wealthier": ("gdp_person", 1), "poorer": ("gdp_person", -1), "more populous": ("population", 1), "more populated": ("population", 1), "less populous": ("population", -1)}
_MORE_OF = r"(?P<more>more|fewer|less|(?:an?|the)\s+(?:higher|bigger|larger|greater|longer|lower|smaller|shorter))"
_SUPERLATIVE = r"(?P<super>largest|biggest|smallest|tiniest|richest|wealthiest|poorest|most\s+populous|most\s+populated|most\s+polluted|least\s+populous|least\s+populated|least\s+polluted|fastest[\s-]growing|most|fewest|least|highest|lowest|longest|shortest|greatest|worst|best)"
_LEAST = {"smallest", "tiniest", "poorest", "least populous", "least populated", "least polluted", "fewest", "least", "lowest", "shortest"}

#: What people do or are, as a question says it, and the series it belongs to: "how many people smoke in France?", "do people in Chad have clean water?"
_DOES = {"smoking": r"smokes?|uses?\s+tobacco", "overweight": r"(?:is|are)\s+(?:overweight|fat|too\s+heavy)", "immigrants": r"(?:is|are)\s+(?:immigrants?|migrants?|foreigners?|foreign[\s-]born)|(?:was|were)\s+born\s+(?:abroad|in\s+another\s+country)",
         "poverty": r"(?:is|are)\s+(?:very\s+)?poor|lives?\s+in\s+(?:extreme\s+)?poverty", "unemployment": r"(?:is|are)\s+(?:unemployed|jobless|out\s+of\s+work)", "internet": r"uses?\s+(?:the\s+)?internet|(?:is|are)\s+(?:online|on\s+the\s+internet)|ha(?:s|ve)\s+(?:access\s+to\s+the\s+)?internet(?:\s+access)?",
         "urban": r"lives?\s+in\s+(?:cities|towns|towns\s+and\s+cities|urban\s+areas)", "hiv": r"(?:ha(?:s|ve)|lives?\s+with)\s+(?:hiv|aids)", "water": r"ha(?:s|ve)\s+(?:access\s+to\s+)?(?:clean|safe|drinking)\s+(?:drinking\s+)?water",
         "literacy": r"can\s+read(?:\s+and\s+write)?", "over_65": r"(?:is|are)\s+(?:over|above|older\s+than)\s+65", "under_15": r"(?:is|are)\s+(?:under|below|younger\s+than)\s+15"}
#: What a country does "the most": "which country drinks the most alcohol?"
_MOST = {"smoking": r"smokes?\s+the\s+{most}", "alcohol": r"drinks?\s+the\s+{most}(?:\s+alcohol)?", "co2": r"(?:emits?|produces?|releases?|puts?\s+out|causes?)\s+the\s+{most}\s+(?:co2|co₂|carbon(?:\s+dioxide)?)(?:\s+emissions)?", "electricity": r"(?:uses?|consumes?)\s+the\s+{most}\s+(?:electricity|power)",
         "military": r"spends?\s+the\s+{most}(?:\s+money)?\s+on\s+(?:(?:its|the|their)\s+)?(?:military|defen[cs]e|army|armed\s+forces|weapons)", "health": r"spends?\s+the\s+{most}(?:\s+money)?\s+on\s+health(?:\s*care)?", "education": r"spends?\s+the\s+{most}(?:\s+money)?\s+on\s+(?:education|(?:its\s+)?schools)",
         "research": r"spends?\s+the\s+{most}(?:\s+money)?\s+on\s+(?:research(?:\s+and\s+development)?|r\s*&\s*d|science)", "exports": r"exports?\s+the\s+{most}(?:\s+goods)?", "imports": r"imports?\s+the\s+{most}(?:\s+goods)?", "patents": r"(?:files?|registers?|applies\s+for|apply\s+for|gets?)\s+the\s+{most}\s+patents",
         "foreign_investment": r"(?:gets?|attracts?|receives?)\s+the\s+{most}\s+foreign\s+(?:direct\s+)?investment"}
#: The parts of a country's economy, energy or land: "how much of France's electricity comes from nuclear power?"
_PART = {"nuclear": r"(?:electricity|power)\s+(?:comes?\s+from|is\s+(?:made\s+(?:by|from|with)|from))\s+nuclear(?:\s+(?:power|energy|plants))?|(?:electricity|power)\s+is\s+nuclear", "renewables": r"energy\s+(?:comes?\s+from|is\s+from|is)\s+(?:renewables?(?:\s+(?:sources|energy))?|renewable)",
         "farming": r"(?:economy|gdp)\s+(?:comes?\s+from|is(?:\s+from)?)\s+(?:farming|agriculture)", "manufacturing": r"(?:economy|gdp)\s+(?:comes?\s+from|is(?:\s+from)?)\s+(?:manufacturing|factories)", "forest": r"(?:land|area|territory)\s+is\s+(?:covered\s+(?:by|with|in)\s+)?(?:forests?|woodland|woods)",
         "military_share": r"gdp\s+(?:goes\s+to|is\s+spent\s+on)\s+(?:the\s+)?(?:military|defen[cs]e|army)", "health": r"gdp\s+(?:goes\s+to|is\s+spent\s+on)\s+health(?:\s*care)?", "education": r"gdp\s+(?:goes\s+to|is\s+spent\s+on)\s+(?:education|schools)", "research": r"gdp\s+(?:goes\s+to|is\s+spent\s+on)\s+(?:research(?:\s+and\s+development)?|science)"}
#: Shares of all people, and what 1,000 people have: with the population they give a number of people, doctors or beds.
_COUNTABLE = {"immigrants": "people", "poverty": "people", "internet": "people", "urban": "people", "over_65": "people", "under_15": "children", "water": "people", "doctors": "doctors", "hospital_beds": "beds"}


#: A map asked for around a question: "show me on a map which countries have the most people", "which country drinks the most? Draw a map."
_MAP_FIRST = re.compile(rf"^{_LEAD}(?:(?:show|tell)\s+me\s+)?(?:on|in)\s+(?:a|an|the)\s+(?P<on>{_MAP}|(?:3d\s+)?globe|atlas)\s*[,:]?\s+(?P<rest>(?:which|what|where)\b.+)$", re.I)
_MAP_LAST = re.compile(rf"^(?P<rest>.{{8,}}?)(?:\s*[?.!;,]+\s*|\s+)(?:(?:and|please|now|then)\s+)*(?:(?:can|could)\s+you\s+)?(?:show|draw|put|give|display|make|see)(?:\s+(?:me|it|them|that|this|those|these))*\s*(?:(?:on|as|in)\s+)?"
                       rf"(?:a|an|the)\s+(?P<on>{_MAP}|(?:3d\s+)?globe|atlas){_END}", re.I)


def _which_of(table: dict[str, str], words: str, **fill: str) -> str:
    said = " ".join((words or "").split())
    return next((key for key, pattern in table.items() if re.fullmatch(pattern.format(**fill) if fill else pattern, said, re.I)), "")


@cache
def _forms() -> dict[str, Any]:
    figures = "|".join(figure.words for figure in FIGURES.values())
    names = "|".join(sorted((re.escape(name).replace(r"\ ", r"\s+").replace("'", "['’]") for name in _names()), key=len, reverse=True))
    groups = "|".join(words for _said, _code, _members, words in GROUPS.values())
    adjectives = "|".join(sorted((re.escape(name).replace(r"\ ", r"\s+") for name in _adjectives()), key=len, reverse=True))
    groups_adjective = "|".join(sorted((re.escape(name).replace(r"\ ", r"\s+") for name in _GROUP_ADJECTIVE), key=len, reverse=True))
    one = rf"(?:the\s+)?(?:{groups}|{names})"
    several = rf"(?P<several>{one}(?:['’]s)?(?:\s*(?:,\s*(?:and\s+)?|\s(?:and|&|or|vs\.?|versus|with|to|against|compared\s+(?:to|with))\s+){one}(?:['’]s)?){{1,5}})"
    fig, place, of = rf"(?P<fig>{figures})", rf"(?P<place>{one})", r"(?:of|in|for|across)"
    thing = rf"(?:(?:the\s+)?{fig}\s+{of}\s+(?:{several}|{place})|{several.replace('several', 'several2')}\s+{fig.replace('fig', 'fig2')}|{place.replace('place', 'place2')}(?:['’]s?)?\s+{fig.replace('fig', 'fig3')}|(?:the\s+)?(?P<adjective>{adjectives})\s+{fig.replace('fig', 'fig4')}|{fig.replace('fig', 'fig6')}\s+{place.replace('place', 'place4')})"
    among = rf"(?:\s+(?:in|of|from|within|across)\s+(?P<among>{one}))?"
    each = rf"(?:\s+(?:by|per|of|in|for|across)\s+(?:(?:each|every|all|the)\s+)*(?:(?P<group>{groups_adjective})\s+)?(?:countr(?:y|ies)|nations?))?"
    each_map = rf"(?:{each[:-1]}|\s+{_WORLDWIDE})?"
    by = rf"(?:\s+(?:by|in\s+terms\s+of|ranked\s+by|according\s+to|measured\s+by)\s+(?:their\s+|total\s+)?{fig.replace('fig', 'fig5')})"
    changed = r"(?:chang(?:e|ed|ing)|develop(?:ed|ing)?|evolv(?:e|ed|ing)|gr(?:ow|own|ew|owing)|f(?:all|allen|alling|ell)|r(?:ise|isen|ising|ose)|increas(?:e|ed|ing)|decreas(?:e|ed|ing)|declin(?:e|ed|ing)|gone\s+(?:up|down)|go\s+(?:up|down)|mov(?:e|ed|ing)|do(?:ne|ing)?)"
    form = lambda text: re.compile(_LEAD + text + _END, re.I)
    does, most, part = "|".join(_DOES.values()), "|".join(pattern.format(most="(?:most|least)") for pattern in _MOST.values()), "|".join(_PART.values())
    folk = r"(?:people|persons|adults|inhabitants|residents|citizens|the\s+(?:people|population|adults))"
    return {
        "value": form(_WHAT + thing + _TIME + _AS_CHART),
        "people": form(rf"how\s+many\s+(?:people|inhabitants|residents|citizens|humans)\s+(?:(?:live|lived|are\s+living|are\s+there|were\s+there|reside)\s+(?:in|on)\s+(?:{several}|{place})|(?:does|did|do)\s+{place.replace('place', 'place2')}\s+have)" + _TIME),
        "world": form(r"how\s+many\s+(?:people|humans)\s+(?:are\s+(?:there|alive)|live|exist)(?:\s+(?:in\s+total|altogether))?" + _TIME),
        "populous": form(rf"how\s+populous\s+(?:is|was)\s+{place}" + _TIME),
        "economy": form(rf"how(?:['’]?s|\s+(?:is|was))\s+(?:{place}(?:['’]s?)?\s+economy|(?:the\s+)?(?P<adjective>{adjectives})\s+economy|the\s+economy\s+(?:in|of)\s+{place.replace('place', 'place2')})(?:\s+(?:doing|going))?" + _TIME),
        "big_part": form(rf"(?:how\s+(?:big|large|small)\s+(?:is|was)|what(?:['’]?s|\s+(?:is|was))\s+the\s+size\s+of)\s+(?:the\s+)?(?:{place}(?:['’]s?)?|(?P<adjective>{adjectives}))\s+(?P<what>economy|population)" + _TIME),
        "big": form(rf"how\s+(?:big|large|small)\s+(?:is|was)\s+{place}"), "rich": form(rf"how\s+(?:rich|wealthy|poor)\s+(?:is|are|was|were)\s+(?:the\s+people\s+(?:of|in)\s+)?{place}" + _TIME),
        "live_long": form(rf"how\s+(?:long|old)\s+do\s+(?:people|men\s+and\s+women)\s+(?:live|get|become)\s+in\s+{place}"), "children": form(rf"how\s+many\s+(?:children|babies|kids)\s+(?:do\s+women|does\s+a\s+woman)\s+(?:have\s+)?in\s+{place}(?:\s+have)?" + _TIME),
        "emits": form(rf"how\s+much\s+(?:co2|co₂|carbon(?:\s+dioxide)?)\s+(?:does|did)\s+{place}\s+(?:emit|produce|release|put\s+out)" + _TIME),
        "spends": form(rf"how\s+much\s+(?:does|did)\s+{place}\s+spend\s+on\s+(?:its\s+|the\s+)?(?P<what>military|defen[cs]e|army|armed\s+forces|health(?:\s*care)?|education|schools|research(?:\s+and\s+development)?|r\s*&\s*d|science)" + _TIME),
        "uses": form(rf"how\s+(?:much|many)\s+(?:{fig}|(?P<what>power|electricity))\s+(?:(?:does|did|do)\s+{place}\s+(?:have|use|consume|need|file|apply\s+for|hold|own|get|receive|attract|drink|make|produce|sell|buy)|(?:is|are|was|were)\s+(?:there\s+)?in\s+{place.replace('place', 'place2')}|(?:live|work|serve)\s+in\s+{place.replace('place', 'place4')}|(?:do|did)\s+(?:people|{folk})\s+(?:drink|use|consume)\s+in\s+(?:the\s+)?(?P<place3>{one}))" + _TIME),
        "people_do": form(rf"(?:how\s+many|(?:what|which)\s+(?:percentage|percent|share|part|proportion)\s+of|do(?:es)?(?:\s+(?:all|most|many|enough))?|can(?:\s+(?:all|most|many))?)\s+{folk}\s+(?:(?P<does>{does})\s+in\s+{place}|in\s+{place.replace('place', 'place2')}\s+(?P<does2>{does}))" + _TIME),
        "women_work": form(rf"how\s+many\s+women\s+(?:(?:work|have\s+(?:a\s+job|jobs)|are\s+(?:in\s+work|working|employed))\s+in\s+{place}|in\s+{place.replace('place', 'place2')}\s+(?:work|have\s+(?:a\s+job|jobs)|are\s+(?:in\s+work|working|employed)))" + _TIME),
        "most_does": form(rf"(?:which|what)\s+(?:(?P<group>{groups_adjective})\s+)?(?P<what>country|nation|countries|nations)(?:\s+(?:in|of)\s+(?P<among>{one}))?\s+(?P<does>{most})(?:\s+(?:in|of)\s+(?P<among2>{one}))?" + _TIME),
        "part": form(rf"(?:how\s+much|(?:what|which)\s+(?:percentage|percent|share|part|proportion))\s+of\s+(?:{place}(?:['’]s?)?|the\s+(?P<adjective>{adjectives})|(?P<adjective2>{adjectives}))\s+(?P<does>{part})" + _TIME),
        "matters": form(rf"(?:how\s+(?:important|big|large)\s+(?:is|was)|(?:what(?:['’]?s|\s+(?:is|was))\s+)?(?:the\s+)?(?:share|importance)\s+of)\s+(?P<what>manufacturing|agriculture|farming)\s+(?:in|for|of)\s+(?:the\s+economy\s+of\s+)?{place}(?:['’]s?)?(?:\s+(?:economy|gdp))?" + _TIME),
        "surplus": form(rf"(?:does|did|has)\s+{place}\s+(?:have\s+|run\s+)?an?\s+current\s+account\s+(?P<what>surplus|deficit)" + _TIME),
        "air_is": form(rf"how\s+(?P<what>bad|clean|dirty|good|polluted)\s+is\s+(?:the\s+)?(?:air(?:\s+(?:pollution|quality))?|pollution)\s+in\s+{place}" + _TIME), "air_gets": form(rf"is\s+(?:the\s+)?(?:air(?:\s+(?:pollution|quality))?|pollution)\s+in\s+{place}\s+(?:getting|becoming)\s+(?P<what>better|cleaner|worse|dirtier)" + _TIME),
        "air_most": form(rf"(?:which|what)\s+(?:(?P<group>{groups_adjective})\s+)?(?P<what>country|countries|nations?)(?:\s+(?:in|of)\s+(?P<among>{one}))?\s+(?:has|have)\s+the\s+(?P<super>cleanest|best|dirtiest|worst|most\s+polluted)\s+air(?:\s+quality)?(?:\s+(?:in|of)\s+(?P<among2>{one}))?" + _TIME),
        "share": form(rf"(?:what|which)\s+(?:percentage|percent|share|part|proportion)\s+of\s+(?:the\s+)?(?:people|population|land|country|area)\s+(?P<what>(?:use|uses|have|has|is\s+on)\s+(?:the\s+)?internet(?:\s+access)?|live[s]?\s+in\s+(?:cities|towns)|(?:is|are)\s+(?:over|above|older\s+than)\s+65|(?:is|are)\s+(?:under|below|younger\s+than)\s+15|(?:is|are)\s+(?:unemployed|poor|forest|covered\s+(?:by|with|in)\s+forests?)|can\s+read(?:\s+and\s+write)?)\s+in\s+{place}" + _TIME),
        "fast": form(rf"how\s+fast\s+(?:is|was|does|did)\s+{place}(?:['’]s?)?(?:\s+(?P<what>economy|population))?\s+grow(?:ing)?" + _TIME),
        "trend": form(rf"how\s+(?:much\s+)?(?:has|have|had|did|does|is|was)\s+{thing}\s+(?P<changed>{changed}){_TIME}" + _AS_CHART), "has": form(rf"(?:has|did|is|was)\s+{thing}\s+(?:been\s+)?(?P<changed>{changed}){_TIME}"),
        "chart": form(rf"(?:(?:show(?:\s+me)?|draw(?:\s+me)?|make(?:\s+me)?|create|plot|give\s+me|generate|display)\s+)?(?:(?:a|an|the)\s+)?{_KIND}{_CHART}\s+(?:of|for|with|showing|about)\s+(?:the\s+)?(?:development\s+of\s+(?:the\s+)?)?{thing}" + _TIME),
        "map": form(rf"{_DRAW}{_MAP}\s+(?:of|for|with|showing|about|by|that\s+shows)\s+(?:the\s+)?(?:(?:world(?:['’]s)?|global)\s+)?{fig}{each_map}{among}" + _TIME),
        "map_place": form(rf"{_DRAW}(?:{_MAP}\s+of\s+(?P<among>{one})|{_MAP})\s+(?:by|with|showing|colou?red\s+(?:by|in\s+by|after)|that\s+shows)\s+(?:the\s+|its\s+|their\s+)?{fig}{each}" + _TIME),
        "map_it": form(rf"map\s+(?:out\s+)?(?:the\s+)?(?:(?:world(?:['’]s)?|global)\s+)?{fig}{each_map}{among}" + _TIME),
        # "Show inflation around the world", "how does life expectancy vary between countries?": one figure of every country is a map.
        "map_world": form(rf"(?:(?:show(?:\s+me)?|draw(?:\s+me)?|display|visuali[sz]e|let\s+me\s+see|i\s+want\s+to\s+see)\s+(?:how\s+)?(?:the\s+)?{fig}(?:\s+(?:varies|differs|compares))?\s+{_WORLDWIDE}"
                          rf"|how\s+does\s+(?:the\s+)?{fig.replace('fig', 'fig2')}\s+(?:vary|differ|compare|change)\s+(?:{_WORLDWIDE}|(?:between|across|among|by|from)\s+(?:the\s+)?(?:countries|nations|country(?:\s+to\s+country)?)))" + _TIME),
        "map_on": form(rf"{_DRAW}(?:the\s+)?(?:(?:world(?:['’]s)?|global)\s+)?{fig}{each_map}{among}{_TIME}\s+(?:on|as|in)\s+(?:a|an|the)\s+(?P<on>{_MAP}|(?:3d\s+)?globe|(?:world\s+)?atlas)"),
        "map_by": form(rf"(?:colou?r|paint|shade|show)\s+(?:in\s+)?(?:(?:the|a|me\s+(?:the|a))\s+)?(?P<on>(?:world\s+)?map|(?:3d\s+)?globe|(?:world\s+)?atlas|(?:world['’]s\s+)?countries(?:\s+(?:on|in|of)\s+the\s+(?:map|globe|atlas|world))?)(?:\s+of\s+(?P<among>{one}))?\s+(?:colou?red\s+)?(?:by|after)\s+(?:the\s+|their\s+)?{fig}" + _TIME),
        "again_map": form(rf"{_DRAW}(?:(?:that|it|this|these|those|them)\s+)?(?:as|in|on|into)\s+(?:a|an|the)\s+{_MAP}"),
        "chart_it": form(rf"(?:chart|plot|graph|draw|visuali[sz]e)\s+{thing}" + _TIME), "chart_after": form(rf"{thing}{_TIME}\s+{_KIND}{_CHART}"),
        "chart_rank": form(rf"(?:(?:show(?:\s+me)?|draw(?:\s+me)?|make(?:\s+me)?|create|plot|give\s+me|generate|display)\s+)?(?:(?:a|an|the)\s+)?{_KIND}(?P<chart>{_CHART})\s+(?:of|for|with|showing)\s+(?:the\s+)?(?:(?:world(?:['’]s)?|global)\s+)?{fig}\s+(?:by|per|of|in)\s+(?:(?:each|every|all|the)\s+)?(?:(?P<group>{groups_adjective})\s+)?countr(?:y|ies)(?:\s+of\s+the\s+world)?{among}" + _TIME),
        "compare": form(rf"(?:(?:compare|comparison\s+of|comparing)\s+(?:the\s+)?(?:{fig}\s+(?:of|in|between|for|across)\s+{several}|{several.replace('several', 'several2')}(?:\s+(?:by|on|in|in\s+terms\s+of)\s+(?:their\s+)?|\s+){fig.replace('fig', 'fig2')})|(?:the\s+)?{fig.replace('fig', 'fig3')}\s+{several.replace('several', 'several3')})" + _TIME + _AS_CHART),
        "than": form(rf"(?:is|was)\s+{place}\s+(?P<bigger>{'|'.join(word.replace(' ', chr(92) + 's+') for word in _BIGGER)})(?:\s+(?:in|by)\s+{fig})?\s+than\s+{place.replace('place', 'place2')}(?:\s+(?:in|by)\s+(?P<fig2>{figures}))?" + _TIME),
        "than_has": form(rf"(?:does|did|has)\s+{place}\s+(?:have\s+)?{_MORE_OF}\s+(?:{fig}|(?P<people>people|inhabitants))\s+than\s+{place.replace('place', 'place2')}(?:\s+(?:does|has|did))?" + _TIME),
        "than_of": form(rf"(?:is|was)\s+(?:{place}(?:['’]s?)?\s+{fig}|(?:the\s+)?(?P<fig2>{figures})\s+(?:of|in)\s+(?P<place3>{one}))\s+(?P<more>higher|bigger|larger|greater|longer|lower|smaller|shorter)\s+than\s+(?:(?:in|that\s+of|the\s+one\s+(?:of|in))\s+)?{place.replace('place', 'place2')}(?:['’]s?)?" + _TIME),
        "which": form(rf"(?:which|what|who)(?:\s+(?:country|one|economy))?\s+(?:is\s+(?:the\s+)?(?P<bigger>{'|'.join(word.replace(' ', chr(92) + 's+') for word in _BIGGER)})(?:\s+(?:country|one|economy))?|has\s+(?P<more>more|fewer|(?:an?|the)\s+(?:higher|bigger|larger|greater|longer|lower|smaller|shorter))\s+(?:{fig}|(?P<people>people|inhabitants)))\s*[,:;–—-]?\s*{place}\s+or\s+{place.replace('place', 'place2')}" + _TIME),
        "rank": form(rf"(?:(?:what|which|who)(?:['’]?s|\s+(?:are|is|were|was))\s+|(?:show|give|list|tell|name)\s+(?:me\s+)?)?(?:the\s+)?(?:(?:top|first)\s+)?(?P<count>{_COUNT})?\s*(?:(?:top|world['’]?s)\s+)?{_SUPERLATIVE}\s+(?:(?P<group>{groups_adjective})\s+)?(?P<what>countries|country|nations?|economies|economy|states|populations?){among}(?:{by})?{among.replace('among', 'among2')}" + _TIME),
        "top": form(rf"(?:(?:what|which)(?:['’]?s|\s+(?:are|is))\s+|(?:show|give|list|tell|name)\s+(?:me\s+)?)?(?:the\s+)?top\s*(?P<count>{_COUNT})?\s+(?:(?P<group>{groups_adjective})\s+)?(?P<what>countries|nations|economies){among}(?:{by})?{among.replace('among', 'among2')}" + _TIME),
        "with_most": form(rf"(?:(?:(?:what|which)\s+(?P<group>(?:{groups_adjective})\s+)?(?P<what>country|countries|nations?|place)(?:\s+(?:in|of)\s+(?P<among>{one}))?\s+(?:has|have|had)|who\s+has|(?:the\s+)?(?:(?:top\s+)?(?P<count>{_COUNT})\s+)?(?:(?P<group2>{groups_adjective})\s+)?(?P<what2>countries|country|nations?)(?:\s+(?:in|of)\s+(?P<among3>{one}))?\s+with)\s+(?:the\s+)?{_SUPERLATIVE}\s+(?:{fig}|(?P<people>people|inhabitants|citizens)))(?:\s+(?:in|of|on)\s+(?P<among2>{one}))?" + _TIME),
        "by_country": form(rf"(?:(?:show|give|list|tell)\s+(?:me\s+)?)?(?:(?:a|the)\s+)?(?:(?:list|ranking|table)\s+of\s+)?(?:(?:the\s+)?(?:(?:world(?:['’]s)?|global)\s+)?(?:{fig}\s+(?:by|per|of\s+(?:all|the))\s+countr(?:y|ies)|(?:(?P<group>{groups_adjective})\s+)?countries\s+(?:by|ranked\s+by|sorted\s+by)\s+(?P<fig2>{figures})))(?:\s+(?:of|in)\s+(?P<among>{one}))?" + _TIME),
        "rank_by": form(rf"rank\s+(?:the\s+)?(?:(?P<group>{groups_adjective})\s+)?countries{among}\s+by\s+{fig}" + _TIME),
        "again": form(rf"(?:and|what\s+about|how\s+about|(?:and\s+)?compared\s+(?:to|with)|compare\s+(?:it|that|this)\s+(?:to|with)|versus|vs\.?)\s+(?:(?:in|for|of|with)\s+)?(?:{place}|(?P<adjective>{adjectives})\s+one)" + _TIME),
        "again_end": form(rf"(?:(?:and|so|then|ok(?:ay)?)\s+)?(?:(?:(?:which|what)(?:\s+(?:country|one|state|nation|place|(?P<several>countries|ones|states|nations|places)))?|who)(?:['’]?s|\s+(?:is|are|was|were|has|have|had))?\s+|(?P<list>(?:show|give|tell|list)\s+(?:me\s+)?))?"
                          rf"the\s+(?:(?P<low>lowest|least|smallest|fewest|shortest|poorest|bottom)|highest|most|largest|biggest|greatest|longest|richest|top)(?:\s+(?P<count>{_COUNT}))?(?:\s+(?:one|country|(?P<several2>ones|countries)))?"
                          rf"(?:\s+(?:there|then|of\s+(?:them|those|all(?:\s+of\s+them)?)|on\s+(?:it|(?:the|that|this)\s+(?:map|list))|in\s+(?:the|that|this)\s+(?:map|list|year))|\s+in\s+(?P<among>{one}))?"),
        "again_than": form(rf"(?:(?:and|or|but|what\s+about|how\s+about)\s+)*(?:is\s+it\s+)?(?:also\s+)?(?:\w+er\s+|(?:more|less)\s+)?than\s+{place}"),
        "again_year": form(rf"(?:and|what\s+about|how\s+about|how\s+was\s+it|what\s+was\s+it)\s+(?:(?:in|back\s+in)\s+)?(?P<year>{_YEAR})"),
        "again_chart": form(rf"(?:(?:show|draw|make|plot|put|give)(?:\s+me)?\s+)?(?:(?:that|it|this|these|those|them)\s+)?(?:(?:as|in|on|into)\s+)?(?:an?\s+)?{_KIND}{_CHART}(?:\s+(?:of\s+(?:that|it|this)|instead|over\s+time))*|(?:chart|plot|graph)\s+(?:that|it|this)|how\s+has\s+(?:it|that)\s+(?:changed|developed|grown)" + _TIME),
    }


def _figure_of(words: str) -> str:
    said = " ".join(words.split())
    return next((key for key, figure in FIGURES.items() if re.fullmatch(figure.words, said, re.I)), "")


def _places_of(words: str) -> list[str]:
    names = [re.sub(r"['’]s$", "", part.strip()) for part in re.split(r"(?i)\s*,\s*(?:and\s+)?|\s+(?:&|or|vs\.?|versus|with|to|against|compared\s+(?:to|with))\s+", words.strip()) if part.strip()]
    found: list[str] = []
    for name in names:                                                  # "Bosnia and Herzegovina" is one country, "India and China" are two
        pieces = [name] if place_named(name) else re.split(r"(?i)\s+and\s+", name)
        if len(pieces) > 2:
            joined = [" and ".join(pieces[:2]), *pieces[2:]] if place_named(" and ".join(pieces[:2])) else [*pieces[:-2], " and ".join(pieces[-2:])] if place_named(" and ".join(pieces[-2:])) else pieces
            pieces = joined
        found += [place for piece in pieces if (place := place_named(re.sub(r"['’]s$", "", piece.strip())))]
    return list(dict.fromkeys(found))


def _times(parts: dict[str, Any], today: date) -> dict[str, int]:
    since, until = parts.get("since") or parts.get("since2") or parts.get("since3"), parts.get("until") or parts.get("until2") or parts.get("until3")
    if parts.get("year"):
        return {"year": int(parts["year"])}
    if since:
        return {"since": int(since), **({"until": int(until)} if until and until.isdigit() else {})}
    if last := parts.get("last"):
        years = _NUMBER.get(" ".join(last.casefold().split())) or int(last)
        return {"since": today.year - years * (10 if parts["unit"].casefold() == "decades" else 1) - 1}
    if parts.get("over"):
        return {"since": 1960}
    if re.fullmatch(r"(?i)last\s+year", parts.get("now") or ""):
        return {"year": today.year - 1}
    return {}


def _count(parts: dict[str, Any], plural: bool = True) -> int:
    said = " ".join((parts.get("count") or "").casefold().split())
    return max(3, min(20, _NUMBER.get(said) or int(said))) if said else 10 if plural else 5


def figures_request(text: str, session: Any = None, messages: Sequence[dict[str, Any]] | None = None, *, today: date | None = None) -> dict[str, Any] | None:
    """The arguments for country_figures: a country's figure, or the people of a town (app/town_people.py)."""
    from app.town_people import again_place, town_request

    last = getattr(session, "last_figures", None) or {}
    if not last.get("town"):
        return _country_request(text, session, messages, today=today) or ({"figure": "population", "town": town} if (town := town_request(text)) else None)
    if messages is not None:                                           # "and Mombasa?" while the last answer was about a town
        said = next((str(message.get("content") or "") for message in reversed(messages) if message.get("role") == "assistant"), "")
        if _SOURCES.search(said) and (named := again_place(text)):
            return {"figure": "population", **({"countries": [place]} if (place := place_named(named)) else {"town": named})}
    return _country_request(text, None, None, today=today) or ({"figure": "population", "town": town} if (town := town_request(text)) else None)


def _country_request(text: str, session: Any = None, messages: Sequence[dict[str, Any]] | None = None, *, today: date | None = None) -> dict[str, Any] | None:
    """The arguments for country_figures, or None when the sentence is about something else.

    ``session.last_figures`` and the last answer (``messages``) are for "and China?", "and in 1990?" and "chart that".
    """
    value = " ".join(str(text or "").split())
    if not 6 <= len(value) <= 200:
        return None
    value = re.sub(r"(?i)\b(birth|death|fertility|mortality|literacy|poverty|unemployment|employment|murder|homicide|inflation|growth)\s+rates\b", r"\1 rate", value)
    today = today or datetime.now().astimezone().date()
    if match := _MAP_FIRST.match(value) or _MAP_LAST.match(value):         # "… Show me on a map.": what the question ranks, on a map
        ranked = _country_request(match["rest"], today=today) or {}
        if ranked.get("among"):
            return {"figure": ranked["figure"], "among": ranked["among"], "chart": "map", **({"asked": "globe"} if re.search(r"(?i)globe|atlas", match["on"]) else {}), **({"year": ranked["year"]} if ranked.get("year") else {})}
    forms = _forms()
    if re.search(r"(?i)\b(?:latest|newest|current(?:ly)?|now|today|this\s+(?:month|week|quarter)|last\s+month)\b", value) and re.search(r"(?i)\b(?:inflation|unemployment|jobless)", value):
        return None                                                    # the rate of the latest month: from the news, not from a yearly series
    last = getattr(session, "last_figures", None) or {}
    if last and messages is not None:                                  # only while the last answer was about these figures
        said = next((str(message.get("content") or "") for message in reversed(messages) if message.get("role") == "assistant"), "")
        last = last if _SOURCES.search(said) else {}
    if last and (again := _again(value, last, today)):
        return again

    def asked(name: str) -> dict[str, Any] | None:
        match = forms[name].match(value)
        return match.groupdict() if match else None

    def group_of(parts: dict[str, Any]) -> dict[str, str]:
        named = next((parts[key] for key in ("among", "among2", "among3") if parts.get(key)), "")
        place = place_named(named) if named else f"group:{_GROUP_ADJECTIVE[adjective]}" if (adjective := " ".join((parts.get("group") or parts.get("group2") or "").casefold().split())) else ""
        return {"among": place[6:]} if place.startswith("group:") and place != "group:world" else {} if not named or place == "group:world" else {"among": "?"}

    def the_thing(parts: dict[str, Any]) -> tuple[str, list[str]]:
        figure = _figure_of(next((parts[key] for key in ("fig", "fig2", "fig3", "fig4", "fig6") if parts.get(key)), ""))
        listed = next((parts[key] for key in ("several", "several2", "several3") if parts.get(key)), "")
        single = parts.get("place") or parts.get("place2") or parts.get("place4") or parts.get("adjective") or ""
        places = _places_of(listed) if listed else [place] if (place := place_named(single)) else []
        return figure, places

    for name, figure in (("people", "population"), ("world", "population"), ("populous", "population"), ("big", "area"), ("rich", "gdp_person"), ("live_long", "life_expectancy"), ("children", "fertility"), ("emits", "co2")):
        if (parts := asked(name)) is not None:
            if parts.get("several") and len(places := _places_of(parts["several"])) > 1:
                return {"figure": figure, "countries": places, **_times(parts, today)}
            place = "group:world" if name == "world" else place_named(parts.get("place") or parts.get("place2") or parts.get("several") or "")
            return {"figure": figure, "countries": [place], **_times(parts, today)} if place else None
    if parts := asked("economy"):
        return {"figure": "gdp_growth", "countries": [place_named(parts.get("place") or parts.get("place2") or parts["adjective"])], **(_times(parts, today) or {"since": today.year - 6})}
    if parts := asked("big_part"):
        return {"figure": "gdp" if parts["what"].casefold() == "economy" else "population", "countries": [place_named(parts.get("place") or parts["adjective"])], **_times(parts, today)}
    if parts := asked("spends"):
        what = parts["what"].casefold()
        return {"figure": "health" if what.startswith("health") else "education" if what in ("education", "schools") else "research" if re.match("r|science", what) else "military", "countries": [place_named(parts["place"])], **_times(parts, today)}
    where = lambda parts: [place_named(next((parts[key] for key in ("place", "place2", "place3", "place4", "adjective", "adjective2") if parts.get(key)), ""))]
    if parts := asked("uses"):
        figure = _figure_of(parts["fig"]) if parts.get("fig") else "electricity"
        return {"figure": figure, "countries": where(parts), **({"asked": "many"} if figure in _COUNTABLE else {}), **_times(parts, today)} if figure and all(where(parts)) else None
    if parts := asked("people_do"):
        figure = _which_of(_DOES, parts.get("does") or parts.get("does2") or "")
        return {"figure": figure, "countries": where(parts), **({"asked": "many"} if figure in _COUNTABLE and re.search(r"(?i)\bhow\s+many\b", value) else {}), **_times(parts, today)} if figure and all(where(parts)) else None
    for name, figure in (("women_work", "women_working"), ("air_is", "air"), ("surplus", "current_account"), ("matters", "")):
        if parts := asked(name):
            return {"figure": figure or ("manufacturing" if parts["what"].casefold() == "manufacturing" else "farming"), "countries": where(parts), **({"asked": parts["what"].casefold()} if name == "surplus" else {}), **_times(parts, today)}
    if parts := asked("part"):
        return {"figure": figure, "countries": where(parts), **_times(parts, today)} if (figure := _which_of(_PART, parts["does"])) and all(where(parts)) else None
    if parts := asked("air_gets"):
        return {"figure": "air", "countries": where(parts), **(_times(parts, today) or {"since": today.year - 13}), "asked": "less" if parts["what"].casefold() in ("better", "cleaner") else "more"}
    for name in ("most_does", "air_most"):
        if parts := asked(name):
            figure = "air" if name == "air_most" else _which_of(_MOST, parts["does"], most="(?:most|least)")
            group = group_of(parts)
            if not figure or group.get("among") == "?":
                return None
            low = re.search(r"(?i)\bleast\b", parts.get("does") or "") or (parts.get("super") or "").casefold() in ("cleanest", "best")
            plural = parts["what"].casefold().endswith("s") and parts["what"].casefold() != "countrys"
            return {"figure": figure, "among": "world", **group, "order": "lowest" if low else "highest", "count": 10 if plural else 5, **({} if plural else {"asked": "one"}), **_times(parts, today)}
    if parts := asked("share"):
        figure = next(key for pattern, key in (("internet", "internet"), ("cities|towns", "urban"), ("65", "over_65"), ("15", "under_15"), ("unemployed", "unemployment"), ("poor", "poverty"), ("forest", "forest"), ("read", "literacy")) if re.search(pattern, parts["what"], re.I))
        return {"figure": figure, "countries": [place_named(parts["place"])], **_times(parts, today)}
    if parts := asked("fast"):
        return {"figure": "population_growth" if (parts["what"] or "").casefold() == "population" else "gdp_growth", "countries": [place_named(parts["place"])], **_times(parts, today)}
    for name in ("than", "than_has", "than_of", "which"):
        if parts := asked(name):
            word = " ".join((parts.get("bigger") or "").casefold().split())
            figure, direction = _BIGGER.get(word, ("", 1))
            if named := _figure_of(parts.get("fig") or parts.get("fig2") or ""):
                figure = named
            elif parts.get("people"):
                figure = "population"
            if parts.get("more") and re.search(r"(?i)few|less|low|small|short", parts["more"]):
                direction = -1
            places = [place_named(parts.get("place") or parts.get("place3") or ""), place_named(parts["place2"])]
            return {"figure": figure, "countries": places, "asked": ("which " if name == "which" else "") + ("more" if direction > 0 else "less"), **_times(parts, today)} if figure and all(places) else None
    for name in ("map", "map_place", "map_it", "map_on", "map_by", "map_world"):
        if parts := asked(name):
            figure, group = _figure_of(parts["fig"] or parts.get("fig2") or ""), group_of(parts)
            if not figure or group.get("among") == "?" or figure == "area" and not re.search(r"(?i)countr|by\s+(?:area|size)", value):
                return None                                            # "a map of the area" is about a place
            on_globe = {"asked": "globe"} if re.search(r"(?i)globe|atlas", parts.get("on") or "") else {}
            return {"figure": figure, "among": "world", **group, "chart": "map", **on_globe, **{key: number for key, number in _times(parts, today).items() if key == "year"}}
    for name in ("rank", "top", "with_most", "by_country", "rank_by", "chart_rank"):
        if parts := asked(name):
            word = " ".join(re.sub("-", " ", (parts.get("super") or "").casefold()).split())
            what = (parts.get("what") or parts.get("what2") or "").casefold()
            named = _figure_of(parts.get("fig5") or parts.get("fig") or parts.get("fig2") or "")
            figure = named or ("population" if parts.get("people") or "populous" in word or "populated" in word or what.startswith("population") else "gdp_person" if word in ("richest", "wealthiest", "poorest") else "gdp_growth" if word == "fastest growing"
                               else "gdp" if what.startswith("econom") else "area" if word in ("largest", "biggest", "smallest", "tiniest") else "")
            if word == "fastest growing" and what.startswith("population"):
                figure = "population_growth"
            figure = "air" if word.endswith(" polluted") else "immigrants_number" if figure == "immigrants" and word in ("most", "fewest", "least") else figure
            group = group_of(parts)
            if not figure or group.get("among") == "?" or word in ("worst", "best") and not named or name == "top" and not named and not what.startswith("econom"):
                return None
            plural = name in ("top", "by_country", "rank_by", "chart_rank") or what.endswith("s") or bool(parts.get("count"))
            return {"figure": figure, "among": "world", **group, "order": "lowest" if word in _LEAST else "highest", "count": _count(parts, plural), **({} if plural else {"asked": "one"}), **({"chart": _drawn_kind(parts) or "bar"} if name == "chart_rank" else {}), **_times(parts, today)}
    for name in ("compare", "chart", "chart_it", "chart_after", "trend", "has", "value"):
        if parts := asked(name):
            figure, places = the_thing(parts)
            if not figure or not places:
                return None
            times = _times(parts, today)
            kind = _drawn_kind(parts)
            if name.startswith("chart") or parts.get("chart"):
                kind = kind or "line"
                times = times or ({"since": 1960} if len(places) == 1 else {"since": 1990})
            elif name in ("trend", "has"):
                times = times if times.get("since") else {"since": times.get("year") or today.year - 11}
                if name == "has":
                    times["asked"] = "less" if re.match(r"(?i)f[ae]ll|decreas|declin|gone\s+down|go\s+down", parts["changed"]) else "more" if re.match(r"(?i)gr|r[io]|increas|gone\s+up|go\s+up", parts["changed"]) else ""
            return {"figure": figure, "countries": places, **times, **({"chart": kind} if kind else {})}
    return None


def _drawn_kind(parts: dict[str, Any]) -> str:
    kind = (parts.get("kind") or "").casefold()
    return {"column": "bar", "pie": "bar"}.get(kind, kind)


def _again(value: str, last: dict[str, Any], today: date) -> dict[str, Any] | None:
    """"And China?", "and in 1990?", "compare it with Japan", "chart that": about the figure that was asked for last."""
    forms = _forms()
    keep = {key: last[key] for key in ("figure", "since", "until", "year") if last.get(key)}
    ranked = {key: last[key] for key in ("figure", "among", "order", "count", "chart") if last.get(key)} if last.get("among") else {}
    if match := forms["again_year"].match(value):
        return {"figure": last["figure"], "countries": last["countries"], "year": int(match["year"])} if last.get("countries") else ranked | {"year": int(match["year"])} if ranked else None
    if last.get("asked") in ("more", "less") and len(last.get("countries") or []) == 2 and (match := forms["again_than"].match(value)) and (other := place_named(match["place"])):
        return {**keep, "countries": [last["countries"][0], other], "asked": last["asked"]}
    if (match := forms["again_end"].match(value)) and len(last.get("countries") or []) < 2:       # "which country has the lowest there?"
        among = place_named(match["among"]) if match["among"] else f"group:{last.get('among') or 'world'}"
        several = bool(match["several"] or match["several2"] or match["list"] or match["count"])
        if among.startswith("group:"):
            return {"figure": last["figure"], "among": among[6:], "order": "lowest" if match["low"] else "highest", "count": _count(match.groupdict()) if several else 5,
                    **({} if several else {"asked": "one"}), **({"year": last["year"]} if last.get("year") else {})}
    if forms["again_map"].match(value):
        return {"figure": last["figure"], "among": last.get("among") or "world", "chart": "map", **({"year": last["year"]} if last.get("year") else {})}
    if ranked and (match := forms["again"].match(value)) and (place := place_named(match["place"] or "")).startswith("group:") and not re.match(r"(?i)(?:and\s+)?(?:compare|versus|vs)", value):
        return ranked | {"among": place[6:]} | ({"year": last["year"]} if last.get("year") else {}) | _times(match.groupdict(), today)
    if (match := forms["again"].match(value)) and last.get("countries"):
        place = place_named(match["place"] or match["adjective"] or "")
        if not place:
            return None
        both = re.match(r"(?i)(?:and\s+)?(?:compare|versus|vs)", value)
        return {**keep, "countries": list(dict.fromkeys([*last["countries"], place]))[-6:] if both else [place], **({"asked": ""} if both else {}), **_times(match.groupdict(), today)}
    if match := forms["again_chart"].match(value):
        kind = _drawn_kind(match.groupdict())
        if last.get("among"):
            return {"figure": last["figure"], "among": last["among"], "order": last.get("order") or "highest", "count": last.get("count") or 10, "chart": kind or "bar"}
        return {"figure": last["figure"], "countries": last["countries"], "chart": kind or "line", **(_times(match.groupdict(), today) or {"since": last.get("since") or (1960 if len(last["countries"]) == 1 else 1990)})}
    return None


# ---------------------------------------------------------------------- how a figure reads
def _large(value: float) -> str:
    size = abs(value)
    for least, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if size >= least * .9995:
            shown = value / least
            digits = 2 if abs(shown) < 10 else 1 if abs(shown) < 1000 else 0
            return f"{shown:,.{digits}f}".rstrip("0").rstrip(".") + f" {word}" if digits else f"{shown:,.0f} {word}"
    return f"{value:,.0f}"


def said_value(form: str, value: float) -> str:
    """The figure with its unit: "1.46 billion people", "$3.91 trillion", "72.2 years"."""
    small = f"{value:,.1f}".removesuffix(".0")
    return {"people": lambda: f"{_large(value)} people", "usd": lambda: ("-$" if value < 0 else "$") + _large(abs(value)), "percent": lambda: f"{value:.1f}%" if abs(value) >= .1 or not value else f"{value:.2f}%", "years": lambda: f"{small} years",
            "km2": lambda: f"{_large(value)} km²" if value >= 100 else f"{value:g} km²", "density": lambda: f"{value:,.0f} people per km²" if value >= 10 else f"{value:.1f} people per km²", "children": lambda: f"{value:.2f} children per woman", "births": lambda: f"{small} births per 1,000 people a year",
            "deaths": lambda: f"{small} deaths per 1,000 people a year", "infants": lambda: f"{small} of 1,000 babies", "tonnes": lambda: f"{small} tonnes per person a year", "megatonnes": lambda: f"{_large(value * 1e6)} tonnes a year", "kwh": lambda: f"{value:,.0f} kilowatt hours per person a year",
            "gini": lambda: f"{small} on a scale from 0 (all equal) to 100", "murders": lambda: f"{value:.1f} per 100,000 people a year", "per_100000": lambda: f"{value:.1f} per 100,000 people a year", "per_1000": lambda: f"{value:.1f} per 1,000 people",
            "children_dying": lambda: f"{small} of 1,000 children", "mothers": lambda: f"{value:,.0f} deaths per 100,000 births", "litres": lambda: f"{small} litres of pure alcohol a year", "dust": lambda: f"{small} micrograms per cubic metre", "count": lambda: f"{_large(value) if value >= 1e6 else f'{value:,.0f}'}"}[form]()


_CHART_UNIT = {"usd": "$", "percent": "%", "years": "years", "km2": "km²"}


def _chart_values(form: str, value: float) -> float:
    return value * 1e6 if form == "megatonnes" else value


def _change(form: str, before: float, after: float) -> str:
    """ "+5.1%" for an amount, "1.2 points" for a share, "3.4 years" for a length of time."""
    if round(after - before, 2 if form == "children" else 1) == 0 and form in ("percent", "years", "children", "gini"):
        return ""
    if form == "percent":
        return f"{after - before:+.1f} percentage points".replace("+", "up ").replace("-", "down ")
    if form in ("years", "children", "gini"):
        return f"{after - before:+.2f}".replace("+", "up ").replace("-", "down ") if form == "children" else f"{after - before:+.1f}{' years' if form == 'years' else ''}".replace("+", "up ").replace("-", "down ")
    if before <= 0:
        return ""
    times = after / before
    return f"{times:.1f} times as much" if times >= 3 else f"up {100 * (times - 1):.1f}%" if times >= 1 else f"down {100 * (1 - times):.1f}%"


# ---------------------------------------------------------------------- reading the World Bank's figures
class CountryFigures:
    def __init__(self, fetcher: Callable[[], Any], today: Callable[[], date] | None = None, folder: Path | None = None) -> None:
        from app.town_people import TownPeople

        self.fetcher, self.today, self.folder = fetcher, today or (lambda: datetime.now().astimezone().date()), folder
        self.towns = TownPeople(fetcher)
        self._kept: dict[str, tuple[float, Any]] = {}
        #: Series that came from the copy on this computer because the World Bank didn't answer.
        self._older: set[str] = set()
        #: When the World Bank last didn't answer, and how: it isn't waited for again right away.
        self._silent: tuple[float, Exception | None] = (0.0, None)
        self._lock = threading.Lock()

    def _rows(self, places: str, code: str, query: str, patience: float | None = None) -> tuple[list[dict[str, Any]], str]:
        """The rows of one series for these places ("all", "KEN;IND") and years ("mrnev=1", the newest; "date=1990"; "date=1990:2026")."""
        series, updated = self._series(code, patience)
        wanted = series if places == "all" else {place: series.get(place) or {} for place in places.split(";")}
        if query == "mrnev=1":
            rows = [(place, max(years), years[max(years)]) for place, years in wanted.items() if years]
        else:
            first, _colon, last = query.removeprefix("date=").partition(":")
            rows = [(place, year, value) for place, years in wanted.items() for year, value in years.items() if int(first) <= year <= int(last or first)]
        return [{"countryiso3code": place, "date": str(year), "value": value} for place, year, value in rows], updated

    def _series(self, code: str, patience: float | None = None) -> tuple[dict[str, dict[int, float]], str]:
        """One series for every country and year, and the day the World Bank renewed it. Kept for a day, on this computer too.

        Always the whole series: it comes in 0.3 to 0.7 s from a copy near the reader, while the World Bank's own server let every
        question about a single country run into the time limit on 24 December 2026 (20 s for "and in 1990?"). Every country, year,
        ranking and map is then answered without asking again, and nobody learns which country was asked about."""
        with self._lock:
            kept = self._kept.get(code)
        if kept is None and (stored := self._stored(code)):
            kept = stored
        if kept and time.time() - kept[0] < _KEEP:
            return self._remember(code, kept)
        try:
            since, problem = self._silent
            if problem is not None and time.time() - since < _WAIT:
                raise problem
            url = f"{_API}all/indicator/{code}?format=json&per_page=20000&date=1960:{self.today().year}"
            answer = json.loads(self.fetcher().fetch(url, 30_000_000, timeout=patience or 12.0).content)
            if not isinstance(answer, list) or len(answer) < 2:
                raise NotKnown("The World Bank's service gave no figures just now. Try again in a minute.")
        except Exception as problem:
            if not isinstance(problem, NotKnown) and problem is not self._silent[1]:
                self._silent = (time.time(), problem)
            if not kept:
                raise
            log_swallowed(_log, "reading a series of the World Bank: the copy on this computer is used")
            self._older.add(code)
            return self._remember(code, (time.time() - _KEEP + _WAIT, kept[1]))        # asked again in five minutes
        found: dict[str, dict[int, float]] = {}
        for row in answer[1] or []:
            if row.get("value") is not None and row.get("countryiso3code"):
                found.setdefault(row["countryiso3code"], {})[int(row["date"])] = float(row["value"])
        self._older.discard(code)
        kept = (time.time(), (found, str(answer[0].get("lastupdated") or "")))
        self._store(code, kept)
        return self._remember(code, kept)

    def _remember(self, code: str, kept: tuple[float, Any]) -> tuple[dict[str, dict[int, float]], str]:
        with self._lock:
            self._kept.pop(code, None)
            self._kept[code] = kept
            while len(self._kept) > 30:                                # about a megabyte each
                self._kept.pop(next(iter(self._kept)))
        return kept[1]

    def _stored(self, code: str) -> tuple[float, Any] | None:
        """The copy of a series on this computer, however old."""
        if self.folder is None or not (path := self.folder / f"{code}.json.gz").is_file():
            return None
        try:
            held = json.loads(gzip.decompress(path.read_bytes()))
            return float(held["at"]), ({place: {int(year): float(value) for year, value in years.items()} for place, years in held["series"].items()}, str(held["updated"]))
        except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError, zlib.error):
            log_swallowed(_log, "reading the copy of a World Bank series")
            return None

    def _store(self, code: str, kept: tuple[float, Any]) -> None:
        if self.folder is None:
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            fresh = self.folder / f"{code}.json.gz.new"
            fresh.write_bytes(gzip.compress(json.dumps({"at": kept[0], "updated": kept[1][1], "series": kept[1][0]}).encode(), 5))
            fresh.replace(self.folder / f"{code}.json.gz")
        except OSError:
            log_swallowed(_log, "keeping a copy of a World Bank series")

    # ---------------------------------------------------------------- the tool
    def look_up(self, figure: str, countries: Sequence[str] | None = None, among: str = "", year: int = 0, since: int = 0, until: int = 0, order: str = "highest", count: int = 10, chart: str = "", asked: str = "", town: str = "") -> dict[str, Any]:
        """A figure of one or more countries, over time or against each other, or the countries with the highest or lowest; or the people of a town."""
        if town:
            if figure != "population":
                raise NotKnown("For a town I have only how many people live there.")
            if (found := self.towns.look_up(town)) is None:
                raise NotKnown(f"I found no town called “{town}” with its number of people in GeoNames.")
            return found | {"figure": figure}
        if figure not in FIGURES:
            raise NotKnown(f"I don't know a figure called “{figure}”. I have: {', '.join(item.name for item in FIGURES.values())}.")
        places = list(dict.fromkeys(place for name in countries or [] if (place := name if name in _countries() or name.startswith("group:") else place_named(name))))
        if countries and len(places) < len(list(dict.fromkeys(countries))):
            unknown = [name for name in countries if not (name in _countries() or name.startswith("group:") or place_named(name))]
            if unknown:
                raise NotKnown(f"“{unknown[0]}” is no country in the World Bank's list." + (" The World Bank publishes nothing for Taiwan." if _key(unknown[0]) == "taiwan" else ""))
        if not places and not among:
            raise NotKnown("Say which country, or “world” for a ranking.")
        if figure == "area":                                           # it doesn't change from year to year
            year = since = until = 0
        if chart == "map" and (not places or places[0].startswith("group:")):
            found = self._map(FIGURES[figure], places[0][6:] if places else among or "world", year)
        else:
            chart = "bar" if chart == "map" else chart
            found = self._ranking(FIGURES[figure], among or "world", year, order, max(3, min(20, int(count or 10)))) if not places else self._of(FIGURES[figure], places[:6], year, since, until)
        source = f"World Bank, series {FIGURES[figure].code} (data.worldbank.org, CC BY 4.0)" if figure != "area" else "United Nations Demographic Yearbook (data.un.org); states below 10,000 km²: World Bank"
        found.update({"figure": figure, "name": FIGURES[figure].name, "form": FIGURES[figure].form, "asked": asked, "source": source})
        if FIGURES[figure].code in self._older:
            found["older_copy"] = True
        if figure == "area" and (0 < len(places) <= 2 or asked == "one"):
            self._add_people(found, places)
        if asked == "many" and figure in _COUNTABLE and len(places) == 1:
            self._add_count(found, places[0])
        if picture := self._drawn_map(found) if found.get("map") else self._picture(found, chart, bool(since)):
            found["picture"] = picture
        found.pop("every", None)
        return found

    def _add_people(self, found: dict[str, Any], places: list[str]) -> None:
        """"Bigger" can mean land or people: the answer about the area names the people too."""
        try:
            if places:
                newest = {row["code"]: row["value"] for row in self._latest(FIGURES["population"], patience=5.0)}
                counted = [(place, [newest[code] for code in (_members(place[6:]) if place.startswith("group:") else [place]) if code in newest]) for place in places]
                people = [{"name": said_place(place), "value": sum(values)} for place, values in counted if values and place != "group:world"]
            else:
                people = self._ranking(FIGURES["population"], found["among"], 0, found["order"], 3)["ranking"]
        except Exception:                                              # the area was asked for; it stands without it
            log_swallowed(_log, "reading the population beside the area")
            return
        found["people"] = [{"name": row["name"], "value": row["value"]} for row in people][: 2 if places else 1]

    def _add_count(self, found: dict[str, Any], place: str) -> None:
        """"How many immigrants are in Germany?": the share as a number of people, with the population of the same year."""
        at, share = _at(found["countries"][0]["years"], found.get("year"))
        if share is None:
            return
        try:
            people = _at(self._of(FIGURES["population"], [place], at, 0, 0)["countries"][0]["years"], at)[1]
        except Exception:                                              # the share stands without it
            log_swallowed(_log, "reading the population for a number of people")
            return
        if people:
            found["count"] = {"value": people * share / (1000 if found["form"] == "per_1000" else 100), "of": _COUNTABLE[found["figure"]]}

    def _of(self, figure: Figure, places: list[str], year: int, since: int, until: int) -> dict[str, Any]:
        singles = {place: (GROUPS[place[6:]][1] if place.startswith("group:") else place) for place in places}
        summed = {place: _members(place[6:]) for place, code in singles.items() if not code}
        if summed and not figure.adds:
            if len(places) == 1:                                       # there is no life expectancy of the G7; its members have one
                return self._ranking(figure, places[0][6:], year, "highest", 10) | {"no_total": GROUPS[places[0][6:]][0]}
            raise NotKnown(f"There is no single figure for {GROUPS[next(iter(summed))[6:]][0]}: {figure.name} can't be added up over countries.")
        # The rows of one place come as "code: {year: value}"; a sum over many countries in a second request.
        first = min([number for number in (since, year) if number] or [self.today().year - 11])
        span = f"date={max(1960, first)}:{self.today().year}"
        rows: list[dict[str, Any]] = []
        updated = ""
        if not figure.code:
            rows = _area_rows()
            summed |= {place: list(_countries()) for place in places if place == "group:world"} | {place: _members(place[6:]) for place in places if place == "group:eu"}
        elif codes := [code for code in singles.values() if code]:
            rows, updated = self._rows(";".join(codes), figure.code, span)
        out = []
        for place in places:
            if place in summed:
                part, updated = self._rows(";".join(summed[place]), figure.code, span) if figure.code else ([row for row in rows if row["countryiso3code"] in summed[place]], "")
                series, held = self._sum(part)
            else:
                series, held = {int(row["date"]): float(row["value"]) for row in rows if row.get("countryiso3code") == singles[place]}, 0
            if not series:                                             # the newest one, however old
                newest, updated = self._rows(singles[place], figure.code, "mrnev=1") if singles[place] and figure.code else ([], updated)
                series = {int(row["date"]): float(row["value"]) for row in newest}
            out.append({"place": place, "name": said_place(place), "years": {str(at): series[at] for at in sorted(series)}, **({"members": held} if held else {})})
        if not any(row["years"] for row in out):                       # North Korea's economy: the web is asked instead (as_question below)
            raise NotKnown(f"{'The United Nations have' if not figure.code else 'The World Bank has'} no figure on {figure.name} for {_listed([row['name'] for row in out])}.")
        value: dict[str, Any] = {"country_figures": True, "countries": out, "updated": updated, **({"year": year} if year else {}), **({"since": since} if since else {}), **({"until": until} if until else {})}
        if len(places) == 1 and not since and not places[0].startswith("group:"):
            value["rank"] = self._rank(figure, places[0], year)
        return value

    @staticmethod
    def _sum(rows: list[dict[str, Any]]) -> tuple[dict[int, float], int]:
        """The total of a group for each year in which hardly anyone is missing."""
        by_year: dict[int, dict[str, float]] = {}
        for row in rows:
            by_year.setdefault(int(row["date"]), {})[row["countryiso3code"]] = float(row["value"])
        if not by_year:
            return {}, 0
        full = max(by_year.values(), key=len)
        weight = sum(full.values()) or 1
        kept = {year: sum(parts.values()) for year, parts in by_year.items() if sum(value for code, value in full.items() if code not in parts) <= .01 * weight}
        return kept, len(full)

    def _rank(self, figure: Figure, place: str, year: int) -> dict[str, int] | None:
        order = sorted((row for row in self._latest(figure, year) if row["code"] not in _TERRITORIES), key=lambda row: -row["value"])
        return next(({"place": number, "of": len(order)} for number, row in enumerate(order, 1) if row["code"] == place), None)

    def _latest(self, figure: Figure, year: int = 0, patience: float | None = None) -> list[dict[str, Any]]:
        """The newest figure of every country, without those that are much older than the others."""
        rows, self._updated = self._rows("all", figure.code, f"date={year}" if year else "mrnev=1", patience) if figure.code else (_area_rows(), "")
        by_code: dict[str, dict[str, Any]] = {}
        for row in rows:                                               # some series come with several years for a country
            code, at = row.get("countryiso3code"), int(row["date"])
            if code in _countries() and at > by_code.get(code, {"year": 0})["year"]:
                by_code[code] = {"code": code, "name": said_place(code), "year": at, "value": float(row["value"])}
        found = list(by_code.values())
        newest = max((row["year"] for row in found), default=0)
        return [row for row in found if row["year"] >= newest - 4]

    def _ranking(self, figure: Figure, among: str, year: int, order: str, count: int) -> dict[str, Any]:
        if among not in GROUPS:
            raise NotKnown(f"I don't know the group “{among}”. I have: {', '.join(GROUPS)}.")
        rows = self._latest(figure, year)
        if members := set(_members(among)):
            rows = [row for row in rows if row["code"] in members]
        elif among != "world":
            raise NotKnown(f"I can't rank the countries of {GROUPS[among][0]}: I have no list of them.")
        if not rows:
            raise NotKnown(f"The World Bank has no figures on {figure.name} for {year}.")
        rows.sort(key=lambda row: row["value"] if order == "lowest" else -row["value"])
        left_out = [row["name"] for row in rows[:count] if row["code"] in _TERRITORIES]
        rows = [row for row in rows if row["code"] not in _TERRITORIES]
        years = [row["year"] for row in rows[:count]]
        return {"country_figures": True, "ranking": rows[:count], "among": among, "order": order, "of": len(rows), "usual_year": max(set(years), key=years.count), "updated": self._updated, "left_out": left_out, **({"year": year} if year else {})}

    # ---------------------------------------------------------------- the picture
    def newest(self, figure: str, year: int = 0) -> list[dict[str, Any]]:
        """The newest figure of every country and territory: {"code", "name", "year", "value"}. For the colours of the 3D globe too."""
        return self._latest(FIGURES[figure], year)

    def _map(self, figure: Figure, among: str, year: int) -> dict[str, Any]:
        """Every country at once: the three at each end and the middle in words, the others in the picture."""
        ends = {order: self._ranking(figure, among, year, order, 3) for order in ("highest", "lowest")}
        members = set(_members(among))
        every = [row for row in self._latest(figure, year) if not members or row["code"] in members]
        states = sorted(row["value"] for row in every if row["code"] not in _TERRITORIES)
        years = [row["year"] for row in every]
        middle = states[len(states) // 2] if len(states) % 2 else (states[len(states) // 2 - 1] + states[len(states) // 2]) / 2
        return {**ends["highest"], "map": True, "lowest": ends["lowest"]["ranking"], "middle": middle, "every": every, "left_out": [], "usual_year": max(set(years), key=years.count)}

    def _drawn_map(self, found: dict[str, Any]) -> str:
        from app import figure_map

        form, among = found["form"], found["among"]
        words = unit_words(form)
        when = str(found["year"]) if found.get("year") else f"the newest figure of each country, mostly {found['usual_year']}"
        title = _start(found["name"]) + ("" if among == "world" else f": {GROUPS[among][0]}")
        return str(figure_map.picture(title, found["every"], form, among=among, members=_members(among), subtitle=f"{_start(words)}, {when}",
                                      source=("United Nations and World Bank" if form == "km2" else "World Bank") + " · outlines and de facto borders: Natural Earth, equal-area projection"))

    def _picture(self, found: dict[str, Any], kind: str, over_time: bool) -> str:
        from app import charts

        form = found["form"]
        unit, source = _CHART_UNIT.get(form, ""), "United Nations, World Bank" if form == "km2" else "World Bank"
        words = {"people": "people", "megatonnes": "tonnes of CO₂ a year", "usd": "US dollars", "percent": "percent", "years": "years", "km2": "square kilometres"}.get(form, said_value(form, 1).split(" ", 1)[-1])
        if rows := found.get("ranking"):
            if not kind and len(rows) < 6:
                return ""
            adjective = getattr(FIGURES[found["figure"]], "least" if found["order"] == "lowest" else "most")
            title = f"{_start(found['name'])}: the {len(rows)} {adjective}" + ("" if found["among"] == "world" else f" in {GROUPS[found['among']][0]}")
            return str(charts.bar_chart(title, [(_start(row["name"]), _chart_values(form, row["value"])) for row in rows], subtitle=_start(words) + ("" if form == "km2" else f", {found['usual_year']}"), unit=unit, source=source, smallest_first=found["order"] == "lowest"))
        lines = [(row["name"], [(date(int(year), 1, 1), _chart_values(form, value)) for year, value in row["years"].items() if (not found.get("since") or int(year) >= found["since"]) and (not found.get("until") or int(year) <= found["until"])]) for row in found["countries"]]
        lines = [(name, points) for name, points in lines if len(points) >= 2]
        if (kind == "bar" or kind and form == "km2") and len(found["countries"]) > 1:
            newest = [(_start(row["name"]), _chart_values(form, value)) for row in found["countries"] if (value := _at(row["years"], found.get("year"))[1]) is not None]
            return str(charts.bar_chart(f"{_start(found['name'])}: {_listed([row['name'] for row in found['countries']])}", newest, subtitle=_start(words), unit=unit, source=source)) if len(newest) > 1 else ""
        if not lines or not (kind or over_time or len(lines) > 1):
            return ""
        title = f"{_start(found['name'])}: {_listed([name for name, _points in lines[:4]])}"
        return str(charts.line_chart(title, [(_start(name), points) for name, points in lines[:4]], subtitle=_start(words), unit=unit, source=source, headline=len(lines) == 1))


def _area_rows() -> list[dict[str, Any]]:
    return [{"countryiso3code": code, "date": str(_AREA_YEAR), "value": row[4]} for code, row in _table().items() if row[4]]


def _at(years: dict[str, float], year: int | None) -> tuple[int, float | None]:
    """The figure of a year, or the newest."""
    if not years:
        return 0, None
    if year:
        return year, years.get(str(year))
    newest = max(years, key=int)
    return int(newest), years[newest]


def _listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


# ---------------------------------------------------------------------- the reply
#: Errors that are the answer themselves. After any other one the web may still know it.
_EXPLAINED = re.compile(r"There is no single figure|Say which country|I can't rank|I don't know (?:a figure|the group)")


def as_question(text: str, arguments: dict[str, Any]) -> str:
    """What is asked, in full, for a web search: "and China?" after India's GDP is "GDP of China"."""
    figure = FIGURES.get(str(arguments.get("figure") or ""))
    if figure is None or figures_request(text) is not None:
        return text
    names = [said_place(place) for place in arguments.get("countries") or [] if place in _countries() or place.startswith("group:")] or [town for town in [str(arguments.get("town") or "")] if town]
    among = str(arguments.get("among") or "world")
    when = f" in {arguments['year']}" if arguments.get("year") else f" since {arguments['since']}" if arguments.get("since") else ""
    return (f"{figure.name} of {_listed(names)}" if names else f"countries with the {arguments.get('order') or 'highest'} {figure.name}" + (f" in {GROUPS[among][0]}" if among in GROUPS else "")) + when


def web_may_know(error: str) -> bool:
    return not _EXPLAINED.search(error)


def report_lines(value: dict[str, Any]) -> str:
    if value.get("country_figures") is not True:
        return ""
    if value.get("town"):
        from app.town_people import town_lines

        return "\n".join(town_lines(value))
    lines = _map_lines(value) if value.get("map") else _ranking_lines(value) if value.get("ranking") else _place_lines(value)
    if value.get("picture"):
        lines.append(value["picture"])
    lines += _notes(value)
    updated = value.get("updated") or ""
    day = f", updated {int(updated[8:10])} {date.fromisoformat(updated):%B %Y}" if re.fullmatch(r"\d{4}-\d\d-\d\d", updated) else ""
    day += ". The World Bank doesn't answer just now, so this is from the copy on this computer" if value.get("older_copy") else ""
    lines.append(f"Source: {value['source']}{day}.")
    return "\n".join(line for line in lines if line)


def _place_lines(value: dict[str, Any]) -> list[str]:
    form, name, year = value["form"], value["name"], value.get("year")
    rows = [(row["name"], row["years"], *_at(row["years"], year)) for row in value["countries"]]
    known = [row for row in rows if row[3] is not None]
    dated = (lambda at: "") if form == "km2" else (lambda at: f" ({at})")
    owner = "The United Nations' table" if form == "km2" else "The World Bank"
    lines = [f"{owner} has no figure on {name} for {where}{f' in {year}' if year and years else ''}." + (f" It has the years {min(years, key=int)} to {max(years, key=int)}." if year and years else "") for where, years, _at_year, figure in rows if figure is None]
    if not known:
        return lines
    if value.get("since"):
        return _trend_lines(value, known) + lines
    if len(known) == 1:
        where, years, at, figure = known[0]
        lines.insert(0, _sentence(value["figure"], where, at, figure))
        if value["figure"] == "current_account" and value.get("asked") in ("surplus", "deficit"):
            lines[0] = f"{'Yes' if (figure >= 0) == (value['asked'] == 'surplus') else 'No'}: {lines[0][0].lower() if where.startswith('the ') else lines[0][0]}{lines[0][1:]}"
        if counted := value.get("count"):
            lines[0] += f" That is about {_large(float(format(counted['value'], '.3g')))} {counted['of']}."
        if (rank := value.get("rank")) and value["figure"] != "gdp_growth":
            lines.append(f"{_start(where)} is number {rank['place']} of {rank['of']} countries, counted from the {FIGURES[value['figure']].most}.")
        if value.get("people"):
            lines.append(f"It has {said_value('people', value['people'][0]['value'])}.")
        members = next((row.get("members") for row in value["countries"] if row["name"] == where), 0)
        if members:
            lines.append(f"The figures of {members} countries added up.")
        before = str(at - 10)
        if not year and before in years:
            changed = _change(form, years[before], figure)
            lines.append(f"Ten years before, in {before}, it was {said_value(form, years[before])}: {changed} since then." if changed else f"Ten years before, in {before}, it was much the same: {said_value(form, years[before])}.")
        return lines
    ordered = sorted(known, key=lambda row: -row[3])
    asked = value.get("asked") or ""
    if len(known) == 2 and asked:
        lines.insert(0, _verdict(value, known, asked))
    lines += [f"- {_start(where)}: {said_value(form, figure)}{dated(at)}" for where, _years, at, figure in ordered]
    low, high = ordered[-1], ordered[0]
    if len(known) == 2 and form not in ("percent", "years", "children", "gini") and low[3] > 0 and high[3] / low[3] >= 1.05:
        lines.append(f"{_start(high[0])} has {high[3] / low[3]:.1f} times as much." if high[3] / low[3] >= 1.95 else f"{_start(high[0])} has {100 * (high[3] / low[3] - 1):.0f}% more.")
    if len(value.get("people") or []) == 2:
        more, less = sorted(value["people"], key=lambda row: -row["value"])
        lines.append(f"By population {more['name']} is the larger one: {said_value('people', more['value'])} against {_large(less['value'])}.")
    return lines


def _verdict(value: dict[str, Any], known: list[tuple[str, dict[str, float], int, float]], asked: str) -> str:
    (first, _y1, _a1, one), (second, _y2, _a2, two) = known
    more = asked.endswith("more")
    if one == two:
        return f"They are equal: {said_value(value['form'], one)}."
    if asked.startswith("which"):
        return f"{_start(first if (one > two) == more else second)}."
    return f"{'Yes' if (one > two) == more else 'No'}: by {value['name']} {first} is {'ahead of' if one > two else 'behind'} {second}."


def _sentence(figure: str, where: str, at: int, value: float) -> str:
    form = FIGURES[figure].form
    said = said_value(form, value)
    owner = where + ("'" if where.endswith("s") else "'s")
    text = {"population": f"{where} had {said} in {at}", "area": f"{where} covers {said}", "gdp": f"{owner} economy (GDP) was {said} in {at}", "gdp_growth": f"{owner} economy {'grew' if value >= 0 else 'shrank'} by {abs(value):.1f}% in {at}, after taking out price rises", "inflation": f"consumer prices in {where} {'rose' if value >= 0 else 'fell'} by {abs(value):.1f}% in {at}, on average over the year",
            "unemployment": f"in {where} {said} of the people who want to work had no job in {at}", "life_expectancy": f"a child born in {where} in {at} can expect to live {said}", "infant_mortality": f"in {where} {said} died before their first birthday in {at}", "internet": f"{said} of the people in {where} used the internet in {at}", "literacy": f"{said} of the adults in {where} could read and write in {at}",
            "urban": f"{said} of the people in {where} lived in towns and cities in {at}", "poverty": f"{said} of the people in {where} lived on less than $3 a day in {at} (at 2021 prices)", "forest": f"forest covered {said} of the land in {where} in {at}", "women_in_parliament": f"women held {said} of the seats in the parliament of {where} in {at}",
            "over_65": f"{said} of the people in {where} were 65 or older in {at}", "under_15": f"{said} of the people in {where} were younger than 15 in {at}", "population_growth": f"the population of {where} {'grew' if value >= 0 else 'shrank'} by {abs(value):.2f}% in {at}", "co2": f"{where} put out {said} of CO₂ in {at}".replace(" a year of CO₂", " of CO₂"),
            "renewables": f"{said} of the energy used in {where} came from renewable sources in {at}", "military": f"{where} spent {said} on the military in {at}", "military_share": f"{where} spent {said} of its GDP on the military in {at}", "health": f"{where} spent {said} of its GDP on health in {at}", "education": f"the state in {where} spent {said} of GDP on education in {at}",
            "soldiers": f"{where} had {said} in its armed forces in {at}, paramilitary forces included", "smoking": f"{said} of the adults in {where} used tobacco in {at}", "overweight": f"{said} of the adults in {where} were overweight in {at}", "alcohol": f"people aged 15 and older in {where} drank {said} each in {at}",
            "doctors": f"{where} had {value:.1f} doctors for every 1,000 people in {at}", "hospital_beds": f"{where} had {value:.1f} hospital beds for every 1,000 people in {at}", "air": f"the air in {where} held {said} of fine dust (PM2.5) in {at}; the World Health Organization's guideline is 5", "water": f"{said} of the people in {where} had basic drinking water in {at}",
            "road_deaths": f"{value:.1f} of 100,000 people in {where} died in road traffic in {at}", "nuclear": f"{said} of the electricity in {where} came from nuclear power in {at}", "immigrants": f"{said} of the people in {where} came from another country in {at}", "women_working": f"{said} of the women in {where} aged 15 and older worked or looked for work in {at}",
            "research": f"{where} spent {said} of its GDP on research and development in {at}", "patents": f"people and firms in {where} applied for {said} patents in {at}", "foreign_investment": f"foreign investors put {said} into {where} in {at}", "reserves": f"{where} held {said} of gold and foreign currency in {at}",
            "current_account": f"{where} had a current account {'surplus' if value >= 0 else 'deficit'} of {abs(value):.1f}% of GDP in {at}", "manufacturing": f"factories made up {said} of the economy of {where} in {at}", "farming": f"farming, forestry and fishing made up {said} of the economy of {where} in {at}", "hiv": f"{said} of the people aged 15 to 49 in {where} lived with HIV in {at}",
            "life_expectancy_women": f"a girl born in {where} in {at} can expect to live {said}", "life_expectancy_men": f"a boy born in {where} in {at} can expect to live {said}", "child_mortality": f"in {where} {said} died before their fifth birthday in {at}", "maternal_mortality": f"in {where} {value:,.0f} of 100,000 births cost the mother's life in {at}"}.get(figure)
    return _start(text or f"{FIGURES[figure].name} in {where} was {said} in {at}") + "."


def _trend_lines(value: dict[str, Any], known: list[tuple[str, dict[str, float], int, float]]) -> list[str]:
    form, lines = value["form"], []
    for where, years, _at_year, _figure in known:
        span = {int(at): figure for at, figure in years.items() if int(at) >= value["since"] and (not value.get("until") or int(at) <= value["until"])}
        if len(span) < 2:
            lines.append(f"{_start(where)}: the World Bank has {'one figure' if span else 'no figures'} for these years.")
            continue
        first, last = min(span), max(span)
        changed = _change(form, span[first], span[last])
        text = f"{_start(value['name'])} {'of' if FIGURES[value['figure']].adds else 'in'} {where}: {said_value(form, span[first])} in {first}, {said_value(form, span[last])} in {last}{f' ({changed})' if changed else ''}."
        top, low = max(span, key=lambda at: span[at]), min(span, key=lambda at: span[at])
        if len(known) == 1:
            if (asked := value.get("asked")) and span[first] != span[last]:
                text = ("Yes. " if (span[last] > span[first]) == (asked == "more") else "No. ") + text
            extra = [f"highest in {top} ({said_value(form, span[top])})"] * (top not in (first, last)) + [f"lowest in {low} ({said_value(form, span[low])})"] * (low not in (first, last))
            text += f" It was {_listed(extra)}." if extra else ""
        lines.append(text if len(known) == 1 else "- " + text)
    return lines


def _ranking_lines(value: dict[str, Any]) -> list[str]:
    form, rows, among = value["form"], value["ranking"], value["among"]
    where = "" if among == "world" else f" in {GROUPS[among][0]}"
    figure = FIGURES[value["figure"]]
    adjective = figure.least if value["order"] == "lowest" else figure.most
    head = _first(value, rows[0]) if value.get("asked") == "one" else ""
    title = f"The {len(rows)} countries{where} with the {adjective} {value['name']} ({value['usual_year']}):"
    if value["figure"] == "area":
        title = f"The {len(rows)} {adjective} countries{where} by area" + (" on the World Bank's list:" if _vatican(value) else ":")
    elif _vatican(value):
        title = f"The {len(rows)} countries{where} with the smallest population on the World Bank's list ({value['usual_year']}):"
    lines = [head, f"There is no single figure for {value['no_total']}, because {value['name']} can't be added up over countries." if value.get("no_total") else "", title, ""]
    lines += [f"{number}. {_start(row['name'])}: {said_value(form, row['value'])}" + (f" ({row['year']})" if row["year"] != value["usual_year"] else "") for number, row in enumerate(rows, 1)]
    return [*lines[:2], "\n".join(lines[2:]) + "\n"]


def unit_words(form: str) -> str:
    """What the figures are counted in: "years", "children per woman", "US dollars"."""
    return {"usd": "US dollars", "percent": "percent", "km2": "square kilometres", "megatonnes": "tonnes of CO₂"}.get(form) or re.sub(r"^[-$\d.,]+\s*(?:(?:thousand|million|billion|trillion)\s+)?", "", said_value(form, 2.0))


def _bare(form: str, value: float) -> str:
    """The figure without its unit: "6.1" of "6.1 children per woman"."""
    said = said_value(form, value)
    return match[0] if (match := re.match(r"-?\$?[\d.,]+(?:\s(?:trillion|billion|million))?%?", said)) else said


def _map_lines(value: dict[str, Any]) -> list[str]:
    form, among, figure = value["form"], value["among"], FIGURES[value["figure"]]
    where = "" if among == "world" else f" in {GROUPS[among][0]}"
    when = f"in {value['year']}" if value.get("year") else f"the newest figure of each country, mostly {value['usual_year']}"

    def end(word: str, rows: list[dict[str, Any]]) -> str:
        first, others = rows[0], rows[1:]
        return f"{_start(word)}: {_start(first['name'])} with {said_value(form, first['value'])}" + (", then " + _listed([f"{row['name']} ({_bare(form, row['value'])})" for row in others]) if others else "") + "."

    lines = [f"{_start(value['name'])}{where} on a map: {when}.", "", end(figure.most, value["ranking"]), end(figure.least, value["lowest"])]
    if value["of"] >= 8:
        lines.append(f"Half of the {value['of']} countries have more than {said_value(form, value['middle'])}.")
    if value.get("asked") == "globe":
        lines.append("On the 3D globe: Global intelligence → Map options → Globe → Countries by a World Bank figure.")
    return ["\n".join(lines)]


def _vatican(value: dict[str, Any]) -> bool:
    """The smallest state of all is not on the World Bank's list."""
    return value["figure"] in ("area", "population") and value.get("order") == "lowest" and value.get("among") in ("world", "europe")


def _first(value: dict[str, Any], row: dict[str, Any]) -> str:
    form = value["form"]
    if _vatican(value):
        return "Vatican City: less than half a square kilometre, with 882 residents at the end of 2024 by its own count."
    head = f"{_start(row['name'])}, with {said_value(form, row['value'])}" + (" of land and inland water." if form == "km2" else f" in {row['year']}.")
    if form == "percent" and value["figure"] in _SHARES:                # "the most nuclear power" can mean the amount; this is the share
        head = f"By share it is {row['name']}, with {said_value(form, row['value'])} in {row['year']}."
    people = (value.get("people") or [{}])[0]
    if not people:
        return head
    if people["name"] == row["name"]:
        return head + f" It also has the {'fewest' if value['order'] == 'lowest' else 'most'} people: {_large(people['value'])}."
    return head + f" By population it is {people['name']}, with {said_value('people', people['value'])}."


#: Shares for which "the most" can also mean the amount: the answer says that it is the share.
_SHARES = {"nuclear", "immigrants", "forest", "smoking", "overweight", "research", "renewables", "military_share", "health", "education", "farming", "manufacturing", "women_in_parliament", "over_65", "under_15", "urban", "internet", "hiv", "women_working"}


def _notes(value: dict[str, Any]) -> list[str]:
    """What has to be known to read the figure rightly."""
    notes, today = [], datetime.now().astimezone().year
    places = [row["place"] for row in value.get("countries") or []]
    if "GEO" in places:
        notes.append("This is Georgia the country, not the US state.")
    if value["figure"] in ("inflation", "unemployment") and value.get("countries") and not value.get("year") and not value.get("since"):
        notes.append(f"It is the figure for the whole year. For the newest monthly rate, ask me “what is the latest {value['name']} rate in {value['countries'][0]['name']}?” and I search the web.")
    if value["figure"] == "soldiers" and (value.get("ranking") or len(places) > 1):
        notes.append("Paramilitary forces, such as armed border guards, are counted too.")
    if value["figure"] == "air" and value.get("ranking"):
        notes.append("The World Health Organization's guideline is 5 micrograms at most.")
    if any(place[6:] in _DIVIDED for place in places) or value.get("among") in _DIVIDED:
        notes.append("Russia is counted in Europe and Turkey in Asia.")
    if value.get("ranking") and _vatican(value) and value.get("asked") != "one":
        notes.append("The smallest state of all, Vatican City with less than half a square kilometre and 882 residents, is not on that list.")
    if value.get("ranking") and value["order"] == "highest" and value["figure"] in ("gdp", "exports", "imports", "gdp_person") and value["among"] in ("world", "asia"):
        notes.append("The World Bank publishes nothing for Taiwan, so it is missing here.")
    if left_out := value.get("left_out"):
        notes.append(f"Territories are left out, here {_listed([*left_out[:3], *(['others'] if len(left_out) > 3 else [])])}.")
    newest = [max(map(int, row["years"])) for row in value.get("countries") or [] if row["years"]]
    if newest and not value.get("year") and max(newest) < today - _OLD:
        notes.append(f"The World Bank has nothing newer than {max(newest)}. A web search may find a later figure.")
    return notes


def register_country_figures_tools(registry: Any, figures: CountryFigures) -> None:
    year = {"type": "integer", "minimum": 0, "maximum": 2100}
    registry.register("country_figures", "Official figures about countries from the World Bank: population, GDP, income, growth, inflation, work, life expectancy, health, education, energy, CO₂, armed forces, trade and others (see figure). For one country or up to six (countries: names), for a group such as the EU, Africa or the world, in one year, "
                      "over time (since, until), or as a ranking (among with order and count). Draws a chart when asked, or every country on a map (among, chart=map). For how many people live in a town: figure population and town. Use this instead of remembered figures.",
                      {"type": "object", "properties": {"figure": {"enum": list(FIGURES)}, "countries": {"type": "array", "items": {"type": "string", "maxLength": 60}, "maxItems": 6}, "among": {"enum": ["", *GROUPS]}, "year": year, "since": year, "until": year, "order": {"enum": ["highest", "lowest"]},
                                                        "count": {"type": "integer", "minimum": 3, "maximum": 20}, "chart": {"enum": ["", "line", "bar", "map"]}, "town": {"type": "string", "maxLength": 80}, "asked": {"enum": ["", "one", "more", "less", "which more", "which less", "many", "surplus", "deficit", "globe"]}}, "required": ["figure"], "additionalProperties": False},
                      "low", "public_api_get", figures.look_up)
