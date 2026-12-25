"""Exchange rates and the prices of gold, oil and other raw materials, from open sources that need no key.

"Convert 100 usd to inr" reached the bare model, which can only remember a rate from its training, and "oil price" looked for a coin
called OIL (2026-12-22). Currencies come from Frankfurter (the reference rates of 133 central banks, back to 1948), metals from
gold-api.com (the spot price, renewed every 30 seconds), oil from the daily list of the U.S. Energy Information Administration, natural
gas and farm goods from the St. Louis Fed's public series. Every reply names its source and its day.
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)
TOOL_NAMES = ("currency_convert", "commodity_price", "stock_index")
FRANKFURTER = "https://api.frankfurter.dev/v2/"
OPEN_RATES = "https://open.er-api.com/v6/latest/"
GOLD_API = "https://api.gold-api.com/price/"
EIA_PRICES = "https://www.eia.gov/todayinenergy/prices.php"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={start}"


class NoRate(ValueError):
    """Why there is no rate or price, in a sentence for the owner."""

    for_owner = True


#: code | name | plural | what else it is called (a word that several currencies share stands with the most used one).
_TABLE = """\
AED|UAE dirham|UAE dirhams|dirham,dirhams,dhs,emirati dirham,emirati dirhams,united arab emirates dirham
AFN|Afghan afghani|Afghan afghanis|afghani,afghanis
ALL|Albanian lek|Albanian lek|lek
AMD|Armenian dram|Armenian drams|dram
ANG|Netherlands Antillean guilder|Netherlands Antillean guilders|
AOA|Angolan kwanza|Angolan kwanzas|kwanza
ARS|Argentine peso|Argentine pesos|argentinian peso,argentinian pesos
AUD|Australian dollar|Australian dollars|aussie dollar,aussie dollars
AWG|Aruban florin|Aruban florins|
AZN|Azerbaijani manat|Azerbaijani manats|manat
BAM|Bosnian mark|Bosnian marks|convertible mark,convertible marks
BBD|Barbadian dollar|Barbadian dollars|
BDT|Bangladeshi taka|Bangladeshi taka|taka,takas
BHD|Bahraini dinar|Bahraini dinars|
BIF|Burundian franc|Burundian francs|
BMD|Bermudian dollar|Bermudian dollars|
BND|Brunei dollar|Brunei dollars|
BOB|Bolivian boliviano|Bolivian bolivianos|boliviano,bolivianos
BRL|Brazilian real|Brazilian reais|real,reals,reais,brazilian reals
BSD|Bahamian dollar|Bahamian dollars|
BTN|Bhutanese ngultrum|Bhutanese ngultrums|ngultrum
BWP|Botswana pula|Botswana pula|pula
BYN|Belarusian ruble|Belarusian rubles|belarusian rouble,belarusian roubles
BZD|Belize dollar|Belize dollars|
CAD|Canadian dollar|Canadian dollars|loonie,loonies
CDF|Congolese franc|Congolese francs|
CHF|Swiss franc|Swiss francs|franc,francs,franken,schweizer franken
CLP|Chilean peso|Chilean pesos|
CNY|Chinese yuan|Chinese yuan|yuan,renminbi,rmb,chinese renminbi
COP|Colombian peso|Colombian pesos|
CRC|Costa Rican colón|Costa Rican colones|colones,costa rican colon
CUP|Cuban peso|Cuban pesos|
CVE|Cape Verdean escudo|Cape Verdean escudos|
CZK|Czech koruna|Czech korunas|koruna,korunas,czech crown,czech crowns
DJF|Djiboutian franc|Djiboutian francs|
DKK|Danish krone|Danish kroner|danish crown,danish crowns
DOP|Dominican peso|Dominican pesos|
DZD|Algerian dinar|Algerian dinars|
EGP|Egyptian pound|Egyptian pounds|
ERN|Eritrean nakfa|Eritrean nakfas|nakfa
ETB|Ethiopian birr|Ethiopian birr|birr
EUR|euro|euros|
FJD|Fijian dollar|Fijian dollars|
FKP|Falkland pound|Falkland pounds|
GBP|British pound|British pounds|pound,pounds,pound sterling,pounds sterling,sterling,quid,uk pound,uk pounds
GEL|Georgian lari|Georgian lari|lari
GHS|Ghanaian cedi|Ghanaian cedis|cedi,cedis
GIP|Gibraltar pound|Gibraltar pounds|
GMD|Gambian dalasi|Gambian dalasis|dalasi
GNF|Guinean franc|Guinean francs|
GTQ|Guatemalan quetzal|Guatemalan quetzales|quetzal,quetzales
GYD|Guyanese dollar|Guyanese dollars|
HKD|Hong Kong dollar|Hong Kong dollars|
HNL|Honduran lempira|Honduran lempiras|lempira
HTG|Haitian gourde|Haitian gourdes|gourde
HUF|Hungarian forint|Hungarian forints|forint,forints
IDR|Indonesian rupiah|Indonesian rupiah|rupiah,rupiahs
ILS|Israeli shekel|Israeli shekels|shekel,shekels,new shekel,new shekels
INR|Indian rupee|Indian rupees|rupee,rupees,rs
IQD|Iraqi dinar|Iraqi dinars|
IRR|Iranian rial|Iranian rials|
ISK|Icelandic króna|Icelandic krónur|icelandic krona,icelandic kronur
JMD|Jamaican dollar|Jamaican dollars|
JOD|Jordanian dinar|Jordanian dinars|
JPY|Japanese yen|Japanese yen|yen
KES|Kenyan shilling|Kenyan shillings|shilling,shillings
KGS|Kyrgyz som|Kyrgyz som|
KHR|Cambodian riel|Cambodian riels|riel,riels
KMF|Comorian franc|Comorian francs|
KRW|South Korean won|South Korean won|won,korean won
KWD|Kuwaiti dinar|Kuwaiti dinars|dinar,dinars
KYD|Cayman Islands dollar|Cayman Islands dollars|
KZT|Kazakhstani tenge|Kazakhstani tenge|tenge
LAK|Lao kip|Lao kip|kip
LBP|Lebanese pound|Lebanese pounds|lebanese lira
LKR|Sri Lankan rupee|Sri Lankan rupees|
LRD|Liberian dollar|Liberian dollars|
LSL|Lesotho loti|Lesotho maloti|
LYD|Libyan dinar|Libyan dinars|
MAD|Moroccan dirham|Moroccan dirhams|
MDL|Moldovan leu|Moldovan lei|
MGA|Malagasy ariary|Malagasy ariary|ariary
MKD|Macedonian denar|Macedonian denars|denar,denars
MMK|Myanmar kyat|Myanmar kyats|kyat,kyats,burmese kyat
MNT|Mongolian tögrög|Mongolian tögrög|tugrik,mongolian tugrik
MOP|Macanese pataca|Macanese patacas|pataca,patacas
MRU|Mauritanian ouguiya|Mauritanian ouguiyas|ouguiya
MUR|Mauritian rupee|Mauritian rupees|
MVR|Maldivian rufiyaa|Maldivian rufiyaa|rufiyaa
MWK|Malawian kwacha|Malawian kwachas|
MXN|Mexican peso|Mexican pesos|peso,pesos
MYR|Malaysian ringgit|Malaysian ringgit|ringgit,ringgits
MZN|Mozambican metical|Mozambican meticais|metical
NAD|Namibian dollar|Namibian dollars|
NGN|Nigerian naira|Nigerian naira|naira,nairas
NIO|Nicaraguan córdoba|Nicaraguan córdobas|cordoba,cordobas
NOK|Norwegian krone|Norwegian kroner|krone,kroner,norwegian crown,norwegian crowns
NPR|Nepalese rupee|Nepalese rupees|nepali rupee,nepali rupees
NZD|New Zealand dollar|New Zealand dollars|kiwi dollar,kiwi dollars
OMR|Omani rial|Omani rials|omani riyal,omani riyals
PAB|Panamanian balboa|Panamanian balboas|balboa
PEN|Peruvian sol|Peruvian soles|soles
PGK|Papua New Guinean kina|Papua New Guinean kina|kina
PHP|Philippine peso|Philippine pesos|filipino peso,filipino pesos
PKR|Pakistani rupee|Pakistani rupees|pakistan rupee,pakistan rupees
PLN|Polish złoty|Polish złoty|zloty,zlotys,złoty,polish zloty,polish zlotys
PYG|Paraguayan guaraní|Paraguayan guaraníes|guarani,guaranies
QAR|Qatari riyal|Qatari riyals|qatari rial
RON|Romanian leu|Romanian lei|lei,leu
RSD|Serbian dinar|Serbian dinars|
RUB|Russian ruble|Russian rubles|ruble,rubles,rouble,roubles,russian rouble,russian roubles
RWF|Rwandan franc|Rwandan francs|
SAR|Saudi riyal|Saudi riyals|riyal,riyals
SBD|Solomon Islands dollar|Solomon Islands dollars|
SCR|Seychellois rupee|Seychellois rupees|seychelles rupee,seychelles rupees
SDG|Sudanese pound|Sudanese pounds|
SEK|Swedish krona|Swedish kronor|krona,kronor,swedish crown,swedish crowns
SGD|Singapore dollar|Singapore dollars|sing dollar,sing dollars
SLE|Sierra Leonean leone|Sierra Leonean leones|leones
SOS|Somali shilling|Somali shillings|
SRD|Surinamese dollar|Surinamese dollars|
SSP|South Sudanese pound|South Sudanese pounds|
STN|São Tomé dobra|São Tomé dobras|dobra
SYP|Syrian pound|Syrian pounds|syrian lira
SZL|Swazi lilangeni|Swazi emalangeni|
THB|Thai baht|Thai baht|baht,bahts
TJS|Tajikistani somoni|Tajikistani somoni|somoni
TMT|Turkmen manat|Turkmen manats|
TND|Tunisian dinar|Tunisian dinars|
TOP|Tongan paʻanga|Tongan paʻanga|paanga
TRY|Turkish lira|Turkish lira|lira,liras,turkish liras
TTD|Trinidad and Tobago dollar|Trinidad and Tobago dollars|
TWD|New Taiwan dollar|New Taiwan dollars|taiwan dollar,taiwan dollars,taiwanese dollar,taiwanese dollars
TZS|Tanzanian shilling|Tanzanian shillings|
UAH|Ukrainian hryvnia|Ukrainian hryvnias|hryvnia,hryvnias
UGX|Ugandan shilling|Ugandan shillings|
USD|US dollar|US dollars|dollar,dollars,buck,bucks,american dollar,american dollars,united states dollar,united states dollars,u.s. dollar,u.s. dollars
UYU|Uruguayan peso|Uruguayan pesos|
UZS|Uzbek som|Uzbek som|
VES|Venezuelan bolívar|Venezuelan bolívares|bolivar,bolivares
VND|Vietnamese dong|Vietnamese dong|dong
VUV|Vanuatu vatu|Vanuatu vatu|vatu
WST|Samoan tala|Samoan tala|tala
XAF|Central African CFA franc|Central African CFA francs|
XCD|East Caribbean dollar|East Caribbean dollars|
XOF|West African CFA franc|West African CFA francs|cfa franc,cfa francs,cfa
XPF|CFP franc|CFP francs|
YER|Yemeni rial|Yemeni rials|
ZAR|South African rand|South African rand|rand,rands
ZMW|Zambian kwacha|Zambian kwachas|kwacha,kwachas
ZWG|Zimbabwean ZiG|Zimbabwean ZiG|
"""
CURRENCIES: dict[str, tuple[str, str]] = {}
_CODES: dict[str, str] = {}
for _line in _TABLE.splitlines():
    _code, _name, _plural, _others = _line.split("|")
    CURRENCIES[_code] = (_name, _plural)
    for _word_ in (_code, _name, _plural, *filter(None, _others.split(","))):
        _CODES.setdefault(_word_.casefold(), _code)
#: Words that several currencies go by and that leave the reader unsure which one was meant: the reply says which was taken.
_SHARED = {"peso": "Philippine pesos", "pesos": "Philippine pesos", "dinar": "Jordanian dinars", "dinars": "Jordanian dinars", "krone": "Danish kroner", "kroner": "Danish kroner", "krona": "Icelandic krónur", "kronor": "Icelandic krónur",
           "shilling": "Ugandan shillings", "shillings": "Ugandan shillings", "riyal": "Qatari riyals", "riyals": "Qatari riyals", "kwacha": "Malawian kwachas", "kwachas": "Malawian kwachas"}
_SIGNS = {"us$": "USD", "a$": "AUD", "au$": "AUD", "c$": "CAD", "ca$": "CAD", "hk$": "HKD", "s$": "SGD", "nz$": "NZD", "r$": "BRL", "$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR", "₩": "KRW", "₺": "TRY", "₽": "RUB",
          "₪": "ILS", "₫": "VND", "฿": "THB", "₦": "NGN", "₱": "PHP", "₴": "UAH", "₨": "PKR", "₸": "KZT", "₵": "GHS"}
_SHOWN = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥"}
#: Codes that are everyday words as well: these count in capitals only.
_WORDY = {"all", "top", "try", "cup", "mad", "sos", "bob", "lak", "gel", "pen", "ron", "bam", "mop", "nad", "mga", "stn", "ssp"}
#: Currencies without small coins in use.
_WHOLE = {"JPY", "KRW", "VND", "IDR", "CLP", "PYG", "ISK", "HUF", "UGX", "TZS", "RWF", "XAF", "XOF", "XPF", "GNF", "KMF", "BIF", "DJF", "VUV", "LAK", "KHR", "MMK", "IRR", "IQD", "LBP", "SYP", "UZS", "MNT", "COP", "MGA"}
MAIN = ("USD", "EUR", "GBP", "INR", "JPY", "CNY", "AED")

_COUNTRIES = {
    "AED": "dubai|abu dhabi|sharjah|uae|emirates|united arab emirates", "INR": "india|mumbai|delhi|new delhi|kerala|kochi|chennai|bangalore|bengaluru|hyderabad|kolkata|pune|ahmedabad|jaipur|lucknow",
    "PKR": "pakistan|karachi|lahore|islamabad", "BDT": "bangladesh|dhaka", "LKR": "sri lanka|colombo", "NPR": "nepal|kathmandu", "SAR": "saudi arabia|saudi|riyadh|jeddah|ksa", "QAR": "qatar|doha", "KWD": "kuwait",
    "OMR": "oman|muscat", "BHD": "bahrain|manama", "GBP": "uk|england|scotland|wales|britain|great britain|london|united kingdom|manchester", "USD": "usa|us|america|united states|new york",
    "EUR": "europe|eurozone|germany|berlin|france|paris|italy|rome|spain|madrid|ireland|dublin|netherlands|amsterdam|belgium|austria|vienna|portugal|lisbon|greece|finland|croatia|malta|cyprus|luxembourg|bulgaria|slovakia|slovenia",
    "CHF": "switzerland|zurich|geneva", "TRY": "turkey|istanbul|ankara|türkiye", "CNY": "china|beijing|shanghai", "JPY": "japan|tokyo", "SGD": "singapore", "MYR": "malaysia|kuala lumpur", "CAD": "canada|toronto",
    "AUD": "australia|sydney|melbourne", "EGP": "egypt|cairo", "NGN": "nigeria|lagos", "ZAR": "south africa|johannesburg|cape town", "KES": "kenya|nairobi", "VND": "vietnam|hanoi", "THB": "thailand|bangkok",
    "HKD": "hong kong", "IDR": "indonesia|jakarta", "PHP": "philippines|manila", "BRL": "brazil", "MXN": "mexico", "RUB": "russia|moscow", "PLN": "poland|warsaw", "SEK": "sweden|stockholm", "NOK": "norway|oslo",
    "DKK": "denmark|copenhagen", "KRW": "south korea|korea|seoul", "NZD": "new zealand", "MAD": "morocco", "JOD": "jordan|amman"}
_PLACES = {place: code for code, places in _COUNTRIES.items() for place in places.split("|")}

GRAM = 31.1034768                                   # grams in a troy ounce
POUND = 453.59237
_WEIGHTS = {"gram": 1.0, "grams": 1.0, "gramme": 1.0, "grammes": 1.0, "gm": 1.0, "gms": 1.0, "g": 1.0, "kilo": 1000.0, "kilos": 1000.0, "kilogram": 1000.0, "kilograms": 1000.0, "kg": 1000.0, "ounce": GRAM, "ounces": GRAM,
            "troy ounce": GRAM, "troy ounces": GRAM, "oz": GRAM, "tola": 11.6638038, "tolas": 11.6638038, "sovereign": 7.98805, "sovereigns": 7.98805, "pavan": 8.0, "tonne": 1e6, "tonnes": 1e6, "ton": 1e6, "tons": 1e6,
            "pound": POUND, "pounds": POUND, "lb": POUND}
_METALS = {"gold": "XAU", "silver": "XAG", "platinum": "XPT", "palladium": "XPD", "copper": "HG"}
#: name: (series of the St. Louis Fed, what it measures, unit of the price, dollars per unit of the series)
_SERIES = {
    "natural gas": ("DHHNGSP", "natural gas at Henry Hub, the US reference point", "million BTU", 1.0), "wheat": ("PWHEAMTUSDM", "wheat on the world market", "tonne", 1.0),
    "corn": ("PMAIZMTUSDM", "maize on the world market", "tonne", 1.0), "soybeans": ("PSOYBUSDM", "soybeans on the world market", "tonne", 1.0), "rice": ("PRICENPQUSDM", "rice on the world market", "tonne", 1.0),
    "coffee": ("PCOFFOTMUSDM", "raw Arabica coffee on the world market", "pound", .01), "cocoa": ("PCOCOUSDM", "cocoa beans on the world market", "tonne", 1.0),
    "sugar": ("PSUGAISAUSDM", "raw sugar on the world market", "pound", .01), "cotton": ("PCOTTINDUSDM", "cotton on the world market", "pound", .01), "palm oil": ("PPOILUSDM", "palm oil on the world market", "tonne", 1.0),
    "olive oil": ("POLVOILUSDM", "olive oil on the world market", "tonne", 1.0), "rubber": ("PRUBBUSDM", "rubber on the world market", "pound", .01), "aluminium": ("PALUMUSDM", "aluminium on the world market", "tonne", 1.0),
    "nickel": ("PNICKUSDM", "nickel on the world market", "tonne", 1.0), "zinc": ("PZINCUSDM", "zinc on the world market", "tonne", 1.0), "tin": ("PTINUSDM", "tin on the world market", "tonne", 1.0),
    "lead": ("PLEADUSDM", "lead on the world market", "tonne", 1.0), "iron ore": ("PIORECRUSDM", "iron ore on the world market", "tonne", 1.0), "coal": ("PCOALAUUSDM", "Australian coal on the world market", "tonne", 1.0),
    "uranium": ("PURANUSDM", "uranium on the world market", "pound", 1.0), "european gas": ("PNGASEUUSDM", "natural gas in Europe", "million BTU", 1.0)}
#: name: (series of the St. Louis Fed with each day's closing level, what it measures, what else it is called)
_INDEXES = {
    "S&P 500": ("SP500", "500 of the biggest US companies", "s&p 500|s&p500|s & p 500|s&p|s and p 500|sp500|sp 500|standard & poor's 500|standard and poor's 500"),
    "Dow Jones": ("DJIA", "30 big US companies", "dow jones industrial average|dow jones|dow|djia"), "Nasdaq": ("NASDAQCOM", "all shares on the Nasdaq exchange, many of them technology", "nasdaq composite|nasdaq"),
    "Nasdaq 100": ("NASDAQ100", "the 100 biggest companies on the Nasdaq", "nasdaq 100|nasdaq-100|nasdaq100|ndx"), "Nikkei 225": ("NIKKEI225", "225 big Japanese companies", "nikkei 225|nikkei|nikkei225|japanese stock market|tokyo stock market"),
    "VIX": ("VIXCLS", "how large a swing traders expect in the next 30 days; about 15 is calm, above 30 is fear", "vix|cboe volatility index|volatility index|fear index")}
_INDEX_NAMES = {name: index for index, (_series_, _what, names) in _INDEXES.items() for name in names.split("|")}
#: "The market" without a name: the three US indexes.
_US_MARKET = ("S&P 500", "Dow Jones", "Nasdaq")
_FOOD = {"wheat", "corn", "soybeans", "rice", "coffee", "cocoa", "sugar", "palm oil", "olive oil"}
_OIL = {"oil": "", "crude oil": "", "crude": "", "brent": "Brent", "brent oil": "Brent", "brent crude": "Brent", "brent crude oil": "Brent", "wti": "WTI", "wti oil": "WTI", "wti crude": "WTI", "wti crude oil": "WTI",
        "us oil": "WTI", "american oil": "WTI"}
_OTHER = {"maize": "corn", "soy": "soybeans", "soya": "soybeans", "soybean": "soybeans", "soya beans": "soybeans", "aluminum": "aluminium", "natgas": "natural gas", "nat gas": "natural gas", "us natural gas": "natural gas",
          "henry hub": "natural gas", "european natural gas": "european gas", "arabica": "coffee", "cacao": "cocoa", "xau": "gold", "xag": "silver"}
COMMODITIES = (*_METALS, *_OIL, *_SERIES, *_OTHER)
_COINS = ("bitcoin", "btc", "ethereum", "ether", "eth", "solana", "sol", "xrp", "ripple", "dogecoin", "doge", "litecoin", "ltc", "cardano", "ada", "usdt", "tether", "bnb")


def currency(word: str) -> str:
    """The code of a currency by code, name, nickname or sign; "" when it is none."""
    said = " ".join(str(word or "").strip().split())
    low = re.sub(r"^the\s+", "", said.casefold()).rstrip(".")
    if low in _SIGNS:
        return _SIGNS[low]
    code = _CODES.get(low, "")
    return "" if low in _WORDY and not said.isupper() else code


def commodity(word: str) -> str:
    low = re.sub(r"^(?:the|raw)\s+|\s+(?:prices?|rates?)$", "", " ".join(str(word or "").casefold().split()))
    low = _OTHER.get(low, low)
    return low if low in _METALS or low in _OIL or low in _SERIES else ""


def _coin(word: str) -> str:
    """The ticker of a coin people pay and count in; "sol" is Solana only in capitals (it is Peru's money as well)."""
    from app.markets import COIN_ALIASES

    low = str(word or "").strip().casefold()
    return COIN_ALIASES.get(low, low.upper()) if low in _COINS and (low != "sol" or str(word).strip().isupper()) else ""


def spelled(code: str, amount: float = 1.0) -> str:
    one, many = CURRENCIES.get(code, (code, code))
    return one if amount == 1 else many


def figure(value: float, code: str = "") -> str:
    """An amount as people write it: two decimals, none for currencies without small coins, more digits for tiny ones."""
    size = abs(value)
    if code in _WHOLE and size >= 100:
        return f"{value:,.0f}"
    if not size or size >= 1:
        return f"{value:,.2f}"
    return f"{value:.4f}" if size >= .01 else f"{value:.8f}".rstrip("0").rstrip(".") if size < 1e-4 else f"{value:.3g}"


def rate_figure(value: float) -> str:
    size = abs(value)
    if size >= 20:
        return f"{value:,.2f}"
    if size < .1:
        return f"{value:.4g}" if size >= 1e-4 else f"{value:.10f}".rstrip("0")
    text = f"{value:,.4f}"
    return text[:-2] if text.endswith("00") else text.rstrip("0")


# ---------------------------------------------------------------------- how people ask
_LEAD = (r"^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:(?:ok(?:ay)?|so|and|now|then|please|hey|hi)[\s,]+)*(?:(?:can|could|would)\s+you\s+(?:please\s+)?(?:(?:tell|show|give|get)\s+me\s+|check\s+)?|(?:do\s+you\s+know|tell\s+me|check|show\s+me|give\s+me|"
         r"i\s+want\s+to\s+know)\s+)?")
_END = r"\s*[?.!]*$"
_NAMES = "|".join(sorted((re.escape(name) for name in _CODES), key=len, reverse=True))
_SIGN = r"(?:us\$|au?\$|ca?\$|hk\$|s\$|nz\$|r\$|[$€£¥₹₩₺₽₪₫฿₦₱₴₨₸₵])"


def _cur(name: str, *, the: bool = True) -> str:
    return (r"(?:the\s+)?" if the else "") + rf"(?P<{name}>{_NAMES}|{_SIGN}|{'|'.join(_COINS)})(?![\w$])"


_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_SCALE = r"(?:\s*(?:k|thousand|grand|lakhs?|lacs?|crores?|millions?|mn|mio|m|billions?|bn)(?!\w))"
_SPOKEN = r"a\s+hundred|one\s+hundred|a\s+thousand|one\s+thousand|a\s+million|one\s+million|an?|one|two|three|four|five|ten|twenty|fifty"
_AMOUNT = rf"(?:(?P<sign>{_SIGN})\s*)?(?P<amount>{_NUMBER}|(?:{_SPOKEN})(?=\s))(?P<scale>{_SCALE})?"
_WHAT = rf"(?:{_AMOUNT}(?:\s*{_cur('base', the=False)})?|{_cur('base1', the=False)}\s*(?P<amount1>{_NUMBER})(?P<scale1>{_SCALE})?)"
_NOW = r"(?:\s+(?:right\s+)?(?:now|today|currently|at\s+the\s+moment|please|live))*"
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_WHEN = (r"(?:\s+(?P<when>yesterday|(?:an?|one|two|three|four|five|six|ten|\d{1,3})\s+(?:days?|weeks?|months?|years?)\s+ago|last\s+(?:week|month|year)|(?:back\s+)?in\s+(?:" + _MONTH + r"\s+)?(?:19|20)\d\d|"
         r"on\s+(?:\d{4}-\d\d-\d\d|\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH + r"(?:,?\s+(?:19|20)\d\d)?|" + _MONTH + r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+(?:19|20)\d\d)?)))?")
_TO = r"\s*(?:\b(?:to|into|in|for|as)\b|=|[-–—]?>|→)\s*"
_IS = r"(?:how\s+much\s+(?:is|are|was|were|would|will|does)|what(?:['’]s|\s+is|\s+are|\s+was|\s+were|\s+would|\s+does|\s+do))\s+"
_LIVE = r"(?:the\s+)?(?:(?:current|live|latest|today['’]?s?)\s+)*"
_VS = r"\s*(?:\b(?:to|vs|versus|against|and|in)\b\.?|/|[-–—]|\s)\s*"


def _ask(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(_LEAD + pattern + _END, re.I) for pattern in patterns)


_CONVERT = _ask(
    r"(?:(?:convert|change|exchange|turn|calculate|work\s+out)\s+)?" + _WHAT + _TO + _cur("target") + _WHEN + _NOW,
    _IS + _WHAT + r"(?:\s+(?:be|worth|make|come\s+to|get\s+me|equal))*(?:" + _TO + r"|\s+)" + _cur("target") + _WHEN + _NOW,
    r"(?:what(?:['’]s|\s+is|\s+was)\s+)?(?:the\s+)?(?:current\s+)?(?:value|worth|equivalent)\s+of\s+" + _WHAT + _TO + _cur("target") + _WHEN + _NOW,
    r"how\s+(?:many|much)\s+" + _cur("target") + r"\s+(?:is|are|was|were|(?:do|can|could|would|will|did)\s+(?:i|you|we)\s+(?:get|have|receive)(?:\s+(?:for|from|with|in))?|for|to|makes?|(?:are\s+)?(?:there\s+)?in)\s+(?:exchange\s+for\s+)?"
    + _WHAT + _WHEN + _NOW,
)
_PAIR = _ask(
    r"(?:(?:convert|change|exchange)\s+|what(?:['’]s|\s+is|\s+was)\s+)?" + _LIVE + _cur("base") + _VS + _cur("target") + r"(?:\s+(?:exchange\s+|conversion\s+)?(?:rate|price|course))?" + _WHEN + _NOW,
    r"(?:what(?:['’]s|\s+is|\s+was)\s+)?" + _LIVE + r"(?:exchange|conversion|currency)\s+rate\s+(?:of\s+|for\s+|from\s+|between\s+|on\s+)?" + _cur("base") + _VS + _cur("target") + _WHEN + _NOW,
    _IS + _cur("base") + r"\s+(?:worth\s+)?(?:in|against|to|versus|vs\.?)\s+" + _cur("target") + _WHEN + _NOW,
)
_ONE = _ask(
    r"(?:what(?:['’]s|\s+is|\s+was)\s+)?" + _LIVE + r"(?:exchange|currency)\s+rates?\s+(?:of|for)\s+" + _cur("base") + _WHEN + _NOW,
    r"(?:what(?:['’]s|\s+is|\s+was)\s+)?" + _LIVE + _cur("base") + r"\s+exchange\s+rates?" + _WHEN + _NOW,
    _IS + r"(?:the|an?|one|1)\s+" + _cur("base", the=False) + r"\s+(?:worth|at|trading\s+at)" + _WHEN + _NOW,
    r"how\s+much\s+(?:is|was)\s+the\s+(?!(?:won|real)\b)" + _cur("base", the=False) + _WHEN + _NOW,
    r"how\s+(?:strong|weak)\s+is\s+the\s+" + _cur("base", the=False) + _NOW,
)
#: "Show me the euro rate", "dollar rate in Pakistan today", "how much is one euro?": the names people say; "all", "top" and "try" are codes of currencies too.
_SAID_CUR = (r"(?:the\s+)?(?P<base>(?:(?:us|american|canadian|australian|new\s+zealand|hong\s+kong|singapore|british|swiss|indian|pakistani|sri\s+lankan|nepalese|turkish|saudi|qatari|omani|uae|japanese|chinese|russian|mexican|egyptian)\s+)?"
             r"(?:euro|dollar|pound|yen|rupee|dirham|yuan|lira|franc|rouble|ruble|riyal|rial|peso|zloty|shekel|ringgit|baht)s?|usd|eur|gbp|jpy|chf|inr|aed|sar|cad|aud|nzd|cny|pkr|bdt|sgd|hkd|sek|nok|dkk|pln|qar|kwd|omr|bhd|myr|idr|php|thb|zar|mxn|brl|egp|ngn|kes)")
_SPAN = (r"(?:\s+(?P<span>today|(?:right\s+)?now|at\s+the\s+moment|currently|since\s+yesterday|this\s+(?:morning|week|month|year)|(?:(?:over|in|during|for|since)\s+)?(?:the\s+)?(?:last|past)\s+(?:day|24\s+hours|week|7\s+days|month|"
         r"30\s+days|year|12\s+months)|lately|recently))?")
_UPDOWN = (r"(?P<way>up|down|rising|falling|gaining|losing(?:\s+value)?|climbing|dropping|higher|lower|stronger|weaker|cheaper|more\s+expensive|getting\s+(?:stronger|weaker|cheaper|more\s+expensive))"
           r"(?:\s+or\s+(?:up|down|rising|falling|higher|lower|stronger|weaker))?")
_GONE = r"(?:go|gone|went|rise|risen|fall|fallen|drop(?:ped)?|climb(?:ed)?|gain(?:ed)?|los[et]|crash(?:ed)?|move[ds]?|weaken(?:ed)?|strengthen(?:ed)?)"


def moves(thing: str, against: str = "") -> tuple[re.Pattern[str], ...]:
    """The ways to ask whether something went up or down: "is gold up today?", "how did the euro do this week?"."""
    return tuple(re.compile(_LEAD + pattern + against + _SPAN + _NOW + _END, re.I) for pattern in (
        r"(?:is|are|was)\s+" + thing + r"\s+(?:still\s+|currently\s+|going\s+)?" + _UPDOWN,
        r"how(?:\s+(?:is|are)|['’]s)\s+" + thing + r"\s+(?:doing|performing|trading|looking|moving)",
        r"how\s+(?:did|has|have|does)\s+" + thing + r"\s+(?:do|done|perform(?:ed)?|move[ds]?|gone|go|changed?|developed?|been\s+doing)",
        r"(?:did|has|have)\s+" + thing + r"\s+" + _GONE + r"(?:\s+(?P<way>up|down))?(?:\s+or\s+(?:up|down|rise|fall|risen|fallen))?",
        r"how\s+much\s+(?:is|are|did|has|have)\s+" + thing + r"\s+(?:(?:go|gone|been)\s+)?(?P<way>up|down|rise|risen|fall|fallen|drop(?:ped)?|gain(?:ed)?|los[et])",
    ))


_KIND = "|".join(sorted((re.escape(name) for name in COMMODITIES), key=len, reverse=True))
_CURRENCY_MOVES = moves(r"the\s+" + _cur("base", the=False), rf"(?:\s+(?:against|versus|vs\.?|to)\s+{_cur('target')})?")
_COMMODITY_MOVES = moves(rf"(?:the\s+)?(?:price\s+of\s+(?:the\s+)?)?(?P<kind>{_KIND})(?:\s+(?:prices?|rates?))?")
_INDEX = "|".join(sorted((re.escape(name) for name in _INDEX_NAMES), key=len, reverse=True))
_MARKET = r"(?:(?:us|u\.s\.|american)\s+)?(?:(?:stock|share)\s+)?markets?|wall\s+street"
_INDEX_MOVES = moves(rf"(?:the\s+)?(?P<index>{_INDEX}|{_MARKET})(?:\s+index)?")
_POINTS = r"(?:\s+(?:index|level|value|price|close|points|standing|trading|now|at))*"
_INDEX_LEVEL = _ask(
    rf"(?:(?:show(?:\s+me)?|check|get|tell\s+me)\s+)?(?:the\s+)?(?:(?:current|live|latest|today['’]?s)\s+)?(?P<index>{_INDEX})" + _POINTS + _SPAN + _NOW,
    rf"(?:what(?:['’]s|\s+is|\s+was)|where(?:['’]s|\s+is)|how\s+(?:high|low)\s+is)\s+(?:the\s+)?(?:(?:current|live|latest|today['’]?s)\s+)?(?:(?:level|value|price|close)\s+of\s+(?:the\s+)?)?(?P<index>{_INDEX})(?:\s+(?:index|level|value|price|close|points|standing|trading|at))+" + _SPAN + _NOW,
    rf"(?:what(?:['’]s|\s+is)|where(?:['’]s|\s+is)|how\s+(?:high|low)\s+is)\s+(?:the\s+)?(?:level|value|price|close)\s+of\s+(?:the\s+)?(?P<index>{_INDEX})(?:\s+index)?" + _SPAN + _NOW,
    # "Where is the market?" may be the one with the vegetables: only an index has a level to be at.
    rf"(?:where(?:['’]s|\s+is)|how\s+(?:high|low)\s+is)\s+(?:the\s+)?(?P<index>{_INDEX})(?:\s+index)?" + _SPAN + _NOW,
    rf"what(?:['’]s|\s+is)\s+happening\s+(?:on|in|with|to)\s+(?:the\s+)?(?P<index>{_INDEX}|{_MARKET})(?:\s+index)?" + _SPAN + _NOW,
    r"(?:(?:show(?:\s+me)?|check|get|give\s+me|how(?:['’]s|\s+is)|how\s+(?:about|are))\s+)?(?:the\s+)?(?P<index>(?:(?:us|u\.s\.|american)\s+)?(?:stock|share)\s+markets?|wall\s+street)\s+(?:today|now|right\s+now|this\s+(?:morning|week|month|year)|update|report|summary)" + _NOW,
)
#: "Show me the gold chart for the year", "graph of the dollar against the rupee".
_DRAW = r"(?:(?:show|draw|plot|give|open|display|make|pull\s+up|get|see)(?:\s+me)?\s+|i(?:['’]d|\s+would)?\s+(?:want|like|need)\s+(?:to\s+see\s+)?)?(?:an?\s+|the\s+)?"
_CHARTED = r"(?:(?:price\s+|exchange\s+rate\s+|rate\s+)?(?:chart|graph)|(?:price|rate|exchange\s+rate)\s+(?:history|trend))"
_LONG = (r"(?:\s+(?:(?:for|over|in|of|from|during|since)\s+)?(?:the\s+)?(?P<span>(?:(?:this|last|past|whole|full|one|1)\s+)?(?:day|week|month|year|quarter|decade)|(?:(?:this|last|past)\s+)?(?:24\s+hours|7\s+days|30\s+days|(?:3|three)\s+months|"
         r"90\s+days|(?:6|six)\s+months|12\s+months|(?:5|five)\s+years|(?:10|ten)\s+years)|today))?")


def charts_of(thing: str) -> tuple[re.Pattern[str], ...]:
    """The ways to ask for a chart of something."""
    return _ask(_DRAW + _CHARTED + r"\s+(?:of|for)\s+" + thing + _LONG + _NOW, _DRAW + thing + r"(?:['’]s)?\s+" + _CHARTED + _LONG + _NOW, r"(?:chart|plot|graph)\s+" + thing + _LONG + _NOW)


def chart_span(words: str | None, otherwise: str = "year") -> str:
    low = " ".join(str(words or "").casefold().split())
    for pattern, span in ((r"decade|(?:10|ten) years", "10 years"), (r"(?:5|five) years", "5 years"), (r"(?:6|six) months", "6 months"), (r"(?:3|three) months|90 days|quarter", "3 months"), (r"year|12 months", "year"), (r"month|30 days", "month"),
                          (r"week|7 days", "week"), (r"day|24 hours", "day")):
        if re.search(pattern, low):
            return span
    return otherwise


_CURRENCY_CHARTS = charts_of(r"(?:the\s+)?" + _cur("base", the=False) + rf"(?:(?:\s*(?:to|/|against|versus|vs\.?|in|and)\s*|\s+)(?:the\s+)?{_cur('target')})?")
_INDEX_CHARTS = charts_of(rf"(?:the\s+)?(?P<index>{_INDEX}|{_MARKET})(?:\s+index)?")
_UNIT = r"(?:troy\s+ounces?|ounces?|oz|grams?|grammes?|gms?|g|kilos?|kilograms?|kg|tolas?|sovereigns?|pavan|tonnes?|tons?|barrels?|pounds?|lb)"
_CARAT = r"(?:(?P<carat>24|22|21|18|14|10|9)\s*-?\s*(?:kt?|ct|carats?|karats?)\s+)?"
_COUNT = r"\d+(?:\.\d+)?"


def _per(number: str) -> str:
    return rf"(?:\s*(?:\b(?:per|an?|for(?:\s+(?:an?|one))?)\b|/)\s*(?P<number{number}>{_COUNT})?\s*(?P<unit{number}>{_UNIT})(?!\w))?"


_IN = rf"(?:\s+(?:in|at)\s+(?:the\s+)?(?P<place>{'|'.join(sorted((re.escape(name) for name in _PLACES), key=len, reverse=True))}|{_NAMES})(?!\w))?"
_ONE_RATE = _ask(r"(?:what(?:['’]s|\s+is|\s+was)\s+)?" + _LIVE + _SAID_CUR + r"\s+(?:exchange\s+)?rates?" + _NOW + _IN + _WHEN + _NOW, r"how\s+much\s+is\s+(?:an?|one|1)\s+" + _SAID_CUR + _NOW)
_CHARTED_KIND = r"(?:the\s+)?(?:price\s+of\s+(?:the\s+)?)?" + _CARAT + rf"(?P<kind>{_KIND})(?:\s+(?:prices?|rates?))?"
#: "Show me the gold chart", "chart of the gold price in rupees per gram for the last year".
_COMMODITY_CHARTS = _ask(_DRAW + _CHARTED + r"\s+(?:of|for)\s+" + _CHARTED_KIND + _per("") + _IN + _per("2") + _LONG + _NOW, _DRAW + _CHARTED_KIND + r"\s+" + _CHARTED + _per("") + _IN + _per("2") + _LONG + _NOW,
                         r"(?:chart|plot|graph)\s+" + _CHARTED_KIND + _per("") + _IN + _per("2") + _LONG + _NOW)
_WORLD = r"(?:the\s+)?(?:(?:current|live|latest|today['’]?s?|spot|world|market)\s+)*"
_PRICE = _ask(
    r"(?:what(?:['’]s|\s+is|\s+are)\s+)?" + _WORLD + _CARAT + rf"(?P<kind>{_KIND})\s+(?:spot\s+|market\s+)?(?:prices?|rates?)" + _NOW + _per("") + _IN + _per("2") + _NOW,
    r"(?:what(?:['’]s|\s+is)\s+|how\s+high\s+is\s+)?" + _WORLD + rf"(?:price|rate|value|cost)\s+(?:of|for)\s+(?:(?:(?P<number>{_COUNT}|an?|one)\s*)?(?P<unit>{_UNIT})\s+(?:of\s+)?)?" + _CARAT + rf"(?P<kind>{_KIND})" + _NOW + _per("2") + _IN + _NOW,
    r"(?:how\s+much\s+(?:is|are|does|do|would|will|for)|what\s+(?:does|do|is)|what['’]s)\s+(?:the\s+)?" + rf"(?:(?:(?P<number>{_COUNT}|an?|one)\s*)?(?P<unit>{_UNIT})\s+(?:of\s+)?)?" + _CARAT
    + r"(?P<kind>gold|silver|platinum|palladium|copper|(?:(?:brent|wti)\s+)?(?:crude\s+)?oil|brent|natural\s+gas)(?:\s+(?:cost|worth|be|trading|at|going\s+for|selling\s+for))+" + _NOW + _per("2") + _IN + _NOW,
    r"how\s+much\s+(?:is|are|for)\s+" + rf"(?:(?:(?P<number>{_COUNT}|an?|one)\s*)?(?P<unit>{_UNIT})\s+(?:of\s+)?)?" + _CARAT + r"(?P<kind>gold|silver|platinum|palladium|copper|(?:(?:brent|wti)\s+)?(?:crude\s+)?oil|brent|natural\s+gas)" + _NOW + _per("2") + _IN + _NOW,
    rf"(?P<number>{_COUNT}|an?|one)\s*(?P<unit>{_UNIT})\s+(?:of\s+)?" + _CARAT + r"(?P<kind>gold|silver|platinum|palladium)(?:\s+(?:prices?|rates?|cost|value))?" + _NOW + _IN + _NOW,
)
#: "22 carat gold in Dubai": with a place or a weight it is the price that is asked for; "what is 22 carat gold?" asks what it means.
_BY_CARAT = _ask(r"(?:(?:what(?:['’]s|\s+is)|how\s+(?:much|high)\s+is)\s+)?" + _WORLD + _CARAT.removesuffix("?") + r"(?P<kind>gold)" + _NOW + _per("") + _IN + _per("2") + _NOW)[0]
_LIST = _ask(r"(?:what\s+are\s+|list\s+|show\s+)?" + _WORLD + r"(?:commodity|commodities|raw\s+materials?|metals?|precious\s+metals?)\s+(?:prices?|markets?|rates?)" + _NOW)[0]
_FX_LIST = _ask(r"(?:what\s+are\s+|list\s+|show\s+)?(?:the\s+)?(?:(?:current|live|latest|today['’]?s?|main)\s+)*(?:exchange|currency|forex|fx)\s+rates?" + _NOW)[0]
_SMALL = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10, "twenty": 20, "fifty": 50, "a hundred": 100, "one hundred": 100, "a thousand": 1000, "one thousand": 1000, "a million": 1e6,
          "one million": 1e6}
_TIMES = (("k", 1e3), ("thousand", 1e3), ("grand", 1e3), ("lakh", 1e5), ("lac", 1e5), ("crore", 1e7), ("million", 1e6), ("mn", 1e6), ("mio", 1e6), ("billion", 1e9), ("bn", 1e9), ("m", 1e6))
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _number(text: str, scale: str = "") -> float:
    low = " ".join(str(text or "1").casefold().split())
    if low in _SMALL:
        value = float(_SMALL[low])
    elif re.fullmatch(r"\d+,\d{1,2}", low):                       # 12,50 as much of Europe writes it
        value = float(low.replace(",", "."))
    else:
        value = float(low.replace(",", ""))
    said = str(scale or "").strip().casefold()
    return value * (next((times for word, times in _TIMES if said.startswith(word)), 1.0) if said else 1.0)


def _real_day(year: int, month: int, day: int) -> date:
    """The day, or the last one of its month: 29 February of a common year is the 28th."""
    while day > 28:
        try:
            return date(year, month, day)
        except ValueError:
            day -= 1
    return date(year, month, max(day, 1))


def _day(words: str, today: date) -> dict[str, str]:
    """{"date": …} for one day, {"since": …, "until": …} for a whole month or year; {} when no time was named."""
    low = " ".join(str(words or "").casefold().split())
    if not low:
        return {}
    if low == "yesterday":
        return {"date": str(today - timedelta(days=1))}
    if match := re.fullmatch(r"(?:last|(an?|one|two|three|four|five|six|ten|\d+))\s+(day|week|month|year)s?(?:\s+ago)?", low):
        count = 1 if low.startswith("last") else int(_SMALL.get(match[1], 0) or match[1])
        if match[2] in ("day", "week"):
            return {"date": str(today - timedelta(days=count * (7 if match[2] == "week" else 1)))}
        year, month = divmod(today.year * 12 + today.month - 1 - count * (12 if match[2] == "year" else 1), 12)
        return {"date": str(_real_day(year, month + 1, today.day))}
    if match := re.search(r"(\d{4})-(\d\d)-(\d\d)", low):
        return {"date": str(_real_day(int(match[1]), min(int(match[2]), 12), int(match[3])))}
    month = next((index for index, name in enumerate(_MONTHS, 1) if re.search(rf"\b{name}", low)), 0)
    year = re.search(r"\b(?:19|20)\d\d\b", low)
    day = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\b", re.sub(r"\b(?:19|20)\d\d\b", "", low))
    if month and day:
        found = _real_day(int(year[0]) if year else today.year, month, int(day[1]))
        return {"date": str(found if year or found <= today else _real_day(today.year - 1, month, int(day[1])))}
    if year:
        first = date(int(year[0]), month or 1, 1)
        return {"since": str(first), "until": str(min(_real_day(first.year, month or 12, 31), today))}
    return {}


def span_of(words: str | None) -> str:
    low = str(words or "").casefold()
    return "year" if re.search(r"year|12\s+months", low) else "month" if re.search(r"month|30\s+days", low) else "week" if re.search(r"week|7\s+days|lately|recently", low) else "day"


def asked_way(match: re.Match[str], text: str) -> str:
    """"up" or "down" when that was asked, "move" for "how is it doing?" and "up or down?"."""
    if re.search(r"(?i)\bor\s+(?:up|down|ris|fall|high|low|strong|weak)", text) or re.search(r"(?i)\bhow\b", text):
        return "move"
    way = (match.groupdict().get("way") or "").casefold()
    if re.search(r"up|ris|gain|climb|higher|stronger|more", way) or re.search(r"(?i)\b(?:rise|risen|climb(?:ed)?|gain(?:ed)?|strengthen(?:ed)?)\b", text):
        return "up"
    return "down" if way or re.search(r"(?i)\b(?:fall|fallen|drop(?:ped)?|los[et]|crash(?:ed)?|weaken(?:ed)?)\b", text) else "move"


def _group(match: re.Match[str], *names: str) -> str:
    parts = match.groupdict()
    return next((" ".join(parts[name].split()) for name in names if parts.get(name)), "")


def rates_request(text: str, *, today: date | None = None) -> tuple[str, dict[str, Any]] | None:
    """(tool, arguments) for a question about an exchange rate or the price of a raw material, or None."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > 160:
        return None
    today = today or datetime.now().date()
    if _FX_LIST.match(value):
        return "currency_convert", {"base": "USD"}
    if _LIST.match(value):
        return "commodity_price", {"name": "all"}
    for pattern in (*_INDEX_MOVES, *_INDEX_LEVEL, *_INDEX_CHARTS):
        if match := pattern.match(value):
            named = " ".join(match["index"].casefold().split())
            index = {"name": _INDEX_NAMES.get(named, "market")}
            if pattern in _INDEX_CHARTS:
                return "stock_index", {**index, "asked": "chart", "span": chart_span(match["span"])}
            span = match.groupdict().get("span")
            return "stock_index", {**index, "asked": asked_way(match, value) if pattern in _INDEX_MOVES else "move", "span": span_of(span or value)}
    for pattern in _COMMODITY_CHARTS:
        if (match := pattern.match(value)) and (kind := commodity(match["kind"])):
            return "commodity_price", {**_priced(match, kind), "asked": "chart", "span": chart_span(match["span"])}
    for pattern in _CURRENCY_CHARTS:
        if (match := pattern.match(value)) and (base := currency(match["base"])) and (currency(match["target"] or "") not in ("", base) or not match["target"] and re.search(r"(?i)\b(?:euro|dollar|pound|yen|rupee|dirham|yuan|lira|franc|ruble|rouble)s?\b", match["base"])):
            return "currency_convert", {"base": match["base"], **({"target": match["target"]} if match["target"] else {}), "asked": "chart", "span": chart_span(match["span"])}
    for pattern in _CONVERT:
        if not (match := pattern.match(value)):
            continue
        base, target, when = _group(match, "base", "base1") or _group(match, "sign"), _group(match, "target"), _group(match, "when")
        if not base or not (currency(base) or _coin(base)) or not (currency(target) or _coin(target)):
            continue
        amount = _number(_group(match, "amount", "amount1"), _group(match, "scale", "scale1"))
        if (_coin(base) or _coin(target)) and (when or (amount == 1 and currency(target))):   # "1 btc to usd": the market's own answer
            return None
        return "currency_convert", {"amount": amount, "base": base, "target": target, **_day(when, today)}
    for pattern in _PAIR:
        if match := pattern.match(value):
            base, target = _group(match, "base"), _group(match, "target")
            if currency(base) and currency(target) and currency(base) != currency(target):
                return "currency_convert", {"base": base, "target": target, **_day(_group(match, "when"), today)}
    for pattern in _CURRENCY_MOVES:
        if (match := pattern.match(value)) and currency(_group(match, "base")) and (not match["target"] or currency(match["target"])):
            return "currency_convert", {"base": _group(match, "base"), **({"target": _group(match, "target")} if match["target"] else {}), "asked": asked_way(match, value), "span": span_of(match["span"])}
    for pattern in _ONE:
        if (match := pattern.match(value)) and currency(_group(match, "base")):
            return "currency_convert", {"base": _group(match, "base"), **_day(_group(match, "when"), today)}
    for pattern in _ONE_RATE:
        if (match := pattern.match(value)) and currency(match["base"]):
            place = " ".join((match.groupdict().get("place") or "").casefold().split())
            target = _PLACES.get(place) or currency(place) if place else ""
            return "currency_convert", {"base": match["base"], **({"target": target} if target and target != currency(match["base"]) else {}), **_day(_group(match, "when"), today)}
    for pattern in _COMMODITY_MOVES:
        if match := pattern.match(value):
            kind = commodity(match["kind"])
            if kind and (match["span"] or kind in _METALS or kind in _OIL or re.search(r"(?i)\bprices?\b", value)):
                return "commodity_price", {"name": kind, "asked": asked_way(match, value), "span": span_of(match["span"])}
    for pattern in _PRICE:
        if match := pattern.match(value):
            kind = commodity(match["kind"])
            return ("commodity_price", _priced(match, kind)) if kind else None
    if (match := _BY_CARAT.match(value)) and (match["place"] or match["unit"] or match["unit2"]):
        return "commodity_price", _priced(match, "gold")
    return None


# ---------------------------------------------------------------------- going on from the last rate or price
_THEN = r"^(?:(?:and|so|ok(?:ay)?|then|now|or|also|what\s+about|how\s+about)[\s,]+)*"
_IT = r"(?:(?:what(?:['’]s|\s+is)\s+(?:that|it)|how\s+much\s+is\s+(?:that|it)|(?:convert|show|give|tell)(?:\s+me)?\s+(?:that|it)|that|it|the\s+same)\s+)?"
_AGAIN_IN = re.compile(_THEN + _IT + r"(?:in|into|to|against|versus|vs\.?)\s+(?:the\s+)?(?P<place>" + "|".join(sorted((re.escape(name) for name in _PLACES), key=len, reverse=True)) + "|" + _NAMES + r")(?!\w)" + rf"(?:\s+(?:(?:per|an?|for|by)\s+(?:the\s+|an?\s+)?)(?:(?P<number>{_COUNT})\s*)?(?P<unit>{_UNIT})(?!\w))?" + _NOW + _END, re.I)
_AGAIN_THING = re.compile(r"^(?:(?:and|or|so|what\s+about|how\s+about|and\s+(?:what|how)\s+about)\s+)+(?P<the>the\s+)?(?:price\s+of\s+)?(?P<thing>[a-z&][\w&' .-]{1,30}?)(?:\s+(?:prices?|rates?))?" + _NOW + _END, re.I)
_AGAIN_AMOUNT = re.compile(r"^(?:(?:and|or|so|what\s+about|how\s+about|and\s+(?:what|how)\s+about)\s+)+(?:for\s+)?" + rf"(?:(?P<sign>{_SIGN})\s*)?(?P<amount>{_NUMBER})(?P<scale>{_SCALE})?(?:\s*{_cur('base', the=False)})?" + _END, re.I)
_AGAIN_DAY = re.compile(_THEN + r"(?:(?:what|how\s+much)\s+was\s+(?:it|that)|how\s+was\s+it)?" + _WHEN.removesuffix("?").replace(r"(?:\s+(?P<when>", r"(?:\s*(?P<when>", 1) + _END, re.I)
_AGAIN_SPAN = re.compile(_THEN + r"(?:(?:over|in|during|for|since)\s+)?(?P<span>(?:the\s+)?(?:this|last|past|the\s+last|the\s+past)\s+(?:week|month|year|7\s+days|30\s+days|12\s+months)|today)" + _END, re.I)
_AGAIN_CHART = re.compile(_THEN + r"(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:(?:chart|plot|graph|draw)(?:\s+(?:it|that|this))|(?:(?:show|give|draw|make|plot)(?:\s+me)?\s+)?(?:(?:it|that|this)\s+)?(?:(?:as|in|on|with)\s+)?(?:a\s+|the\s+)?(?:chart|graph))"
                          r"(?:\s+(?:of\s+(?:it|that|this)|please))*" + _LONG + _NOW + _END, re.I)
_AGAIN_MOVES = moves(r"(?:it|that)")
_AGAIN_UNIT = re.compile(_THEN + rf"(?:(?:per|an?|for|in|by)\s+(?:the\s+|an?\s+)?)(?:(?P<number>{_COUNT})\s*)?(?P<unit>{_UNIT})(?!\w)(?:\s+in\s+(?:the\s+)?(?P<place>{_NAMES}))?" + _END, re.I)
_AGAIN_CARAT = re.compile(_THEN + r"(?:(?:for|in|with)\s+)?" + r"(?P<carat>24|22|21|18|14|10|9)\s*-?\s*(?:kt?|ct|carats?|karats?)(?:\s+gold)?" + _END, re.I)
_ROUND = re.compile(_THEN + r"(?:the\s+other\s+way\s+(?:a)?round|the\s+reverse|vice\s+versa|in\s+reverse|the\s+opposite)" + _END, re.I)


def _things(word: str) -> tuple[str, str]:
    """(tool, name) of a currency, a raw material or an index named alone."""
    low = " ".join(word.casefold().split())
    if currency(word) and re.match(r"(?i)(?:the\s+)?" + _SAID_CUR + r"$", low):
        return "currency_convert", low
    if kind := commodity(low):
        return "commodity_price", kind
    return ("stock_index", _INDEX_NAMES[low]) if low in _INDEX_NAMES else ("", "")


def rates_again(text: str, last: dict[str, Any] | None, *, today: date | None = None) -> tuple[str, dict[str, Any]] | None:
    """(tool, arguments) for "and in rupees?", "and the pound?", "chart it for the last month", "is it up?" right after a rate or a price.

    "And in rupees?" after the euro's rate went to the brain, which remembered a wrong figure and wrote a tool call into its reply
    (2026-12-24)."""
    value = " ".join(str(text or "").split())
    if not last or not value or len(value) > 80:
        return None
    today, tool, before = today or datetime.now().date(), str(last.get("tool") or ""), dict(last.get("arguments") or {})
    is_rate = tool == "currency_convert"
    if match := _AGAIN_IN.match(value):
        code = _PLACES.get(" ".join(match["place"].casefold().split())) or currency(match["place"])
        if not code:
            return None
        if tool == "commodity_price":
            weighed = {"unit": match["unit"].casefold(), "amount": _number(match["number"] or "")} if match["unit"] and before.get("name") in _METALS else {}
            return tool, {**before, "currency": code, **weighed} if weighed or not match["unit"] else None
        if match["unit"]:
            return None
        if is_rate and code != currency(str(before.get("base") or "")):
            return tool, {**before, "target": code}
        return None
    if match := _AGAIN_CHART.match(value):
        kept = {key: before[key] for key in ("base", "target", "name", "currency", "unit", "amount", "carat") if key in before and not (is_rate and key == "amount")}
        return tool, {**kept, "asked": "chart", "span": chart_span(match["span"], "year")}
    for pattern in _AGAIN_MOVES:
        if match := pattern.match(value):
            kept = {key: before[key] for key in ("base", "target", "name", "currency", "unit", "carat") if key in before}
            return tool, {**kept, "asked": asked_way(match, value), "span": span_of(match["span"] or value)}
    if is_rate and before.get("target") and _ROUND.match(value):
        return tool, {**{key: before[key] for key in ("amount", "date") if key in before}, "base": before["target"], "target": before["base"]}
    if is_rate and (match := _AGAIN_DAY.match(value)) and match["when"]:
        return tool, {**{key: before[key] for key in ("base", "target", "amount") if key in before}, **_day(match["when"], today)}
    if not is_rate and (match := _AGAIN_SPAN.match(value)):
        return tool, {**before, "asked": before.get("asked") or "move", "span": span_of(match["span"]) if before.get("asked") != "chart" else chart_span(match["span"])}
    if tool == "commodity_price" and before.get("name") in _METALS:
        if (match := _AGAIN_UNIT.match(value)) and match["unit"].casefold() in _WEIGHTS:
            return tool, {**before, "unit": match["unit"].casefold(), "amount": _number(match["number"] or ""), **({"currency": currency(match["place"])} if match["place"] else {})}
        if before["name"] == "gold" and (match := _AGAIN_CARAT.match(value)) and match["carat"]:
            return tool, {**before, "carat": int(match["carat"])}
    if is_rate and (match := _AGAIN_AMOUNT.match(value)):
        if (base := _group(match, "base") or _group(match, "sign")) and not currency(base):
            return None
        return tool, {**{key: before[key] for key in ("target", "date") if key in before}, "base": base or before.get("base"), "amount": _number(_group(match, "amount"), _group(match, "scale"))}
    if match := _AGAIN_THING.match(value):
        other, name = _things(match["thing"])
        if not other:
            return None
        asked = {key: before[key] for key in ("asked", "span") if before.get(key)}
        if other != "currency_convert":
            return other, {"name": name, **({"currency": before["currency"]} if other == tool and before.get("currency") else {}), **asked}
        if is_rate and before.get("target") and (float(before.get("amount") or 1) != 1 or not match["the"]) and currency(name) != currency(str(before.get("base") or "")):
            return other, {**before, "target": name}
        target = before.get("target") if is_rate and currency(str(before.get("target") or "")) != currency(name) else ""
        return other, {"base": name, **({"target": target} if target else {}), **asked}
    return None


def _priced(match: re.Match[str], kind: str) -> dict[str, Any]:
    """The raw material with the currency, the weight and the purity that were said."""
    where, unit, many = _group(match, "place"), _group(match, "unit", "unit2").casefold(), _group(match, "number", "number2")
    arguments: dict[str, Any] = {"name": kind}
    if where and (code := _PLACES.get(where.casefold()) or currency(where)):
        arguments["currency"] = code
    if unit in _WEIGHTS and kind in _METALS:
        arguments |= {"unit": unit, "amount": _number(many)}
    if match["carat"] and kind == "gold":
        arguments["carat"] = int(match["carat"])
    return arguments


# ---------------------------------------------------------------------- price alerts on these
_TELL = r"(?:(?:alert|notify|tell|warn|ping)\s+me|let\s+me\s+know)\s+(?:when|if|once|as\s+soon\s+as)\s+"
_REACH = (r"\s+(?P<verb>goes|gets|rises|climbs|falls|drops|is(?:\s+worth)?|hits|reaches|crosses|costs|moves|trades)(?:\s+(?P<direction>above|over|past|below|under|(?:more|less|higher|lower|cheaper)\s+than|(?:up|down)\s+to|to|at))?\s+"
          rf"(?:(?P<sign>{_SIGN})\s*)?(?P<price>{_NUMBER})\s*(?P<k>k\b)?(?:\s*{_cur('money', the=False)})?")
_ALERT_KIND = _ask(_TELL + r"(?:the\s+)?(?:price\s+of\s+)?(?P<kind>gold|silver|platinum|palladium|copper|(?:(?:brent|wti)\s+)?(?:crude\s+)?oil|brent|wti)(?:\s+price)?" + _REACH + _per(""))[0]
_ALERT_PAIR = _ask(_TELL + r"(?:(?:the|an?|one|1)\s+)?" + _cur("base", the=False) + rf"(?:\s*(?:to|/|in|against|vs\.?)\s*{_cur('target')})?(?:\s+(?:exchange\s+)?(?:rate|price))?" + _REACH)[0]


def alert_key(symbol: str) -> str:
    """The name an alert on a metal, oil or a currency is kept under: "gold", "gold@AED/gram", "USD/INR"; "" for a coin or a share."""
    said = " ".join(str(symbol or "").split())
    if pair := re.fullmatch(r"([A-Za-z]{3})\s*/\s*([A-Za-z]{3})", said):
        codes = [part.upper() for part in pair.groups()]
        return "/".join(codes) if all(code in CURRENCIES for code in codes) and codes[0] != codes[1] else ""
    match = re.fullmatch(r"([A-Za-z ]+?)(?:@([A-Z]{3}))?(?:/([a-z ]+))?", said)
    kind = commodity(match[1]) if match else ""
    kind = (_OIL[kind] or "Brent").casefold() if kind in _OIL else kind
    if kind not in _METALS and kind not in ("brent", "wti"):
        return ""
    return kind + (f"@{match[2]}" if match[2] in CURRENCIES and match[2] != "USD" else "") + (f"/{match[3]}" if kind in _METALS and match[3] in _WEIGHTS else "")


def alert_words(key: str) -> tuple[str, Callable[[float], str]]:
    """What the alert is about, and how its price is written."""
    if "/" in key and "@" not in key and key.isupper():
        base, target = key.split("/")
        return f"1 {spelled(base, 1)}", lambda price: f"{rate_figure(price)} {spelled(target, 2)}"
    kind, _, rest = key.partition("@")
    kind, _, unit = (kind if not rest else f"{kind}/{rest.partition('/')[2]}").partition("/")
    code = rest.partition("/")[0] or "USD"
    per = unit or ("barrel" if kind in ("brent", "wti") else "pound" if kind == "copper" else "ounce")
    name = {"brent": "Brent oil", "wti": "WTI oil"}.get(kind, kind)
    return name, lambda price: f"{_SHOWN.get(code, code + ' ')}{figure(price, code)} {'an' if per[0] in 'aeiou' else 'a'} {per}"


def alert_request(text: str) -> tuple[str, dict[str, Any]] | None:
    """"Tell me when gold goes above 3,700", "let me know if the dollar drops below 90 rupees": the arguments for market_alerts."""
    value = " ".join(str(text or "").split())
    if len(value) > 160 or not (match := _ALERT_KIND.match(value) or _ALERT_PAIR.match(value)):
        return None
    parts = match.groupdict()
    price = _number(parts["price"], "k" if parts.get("k") else "")
    money = currency(parts.get("money") or parts.get("sign") or "")
    if (parts.get("money") or parts.get("sign")) and not money or price <= 0:
        return None
    if kind := parts.get("kind"):
        key = alert_key(kind + (f"@{money}" if money else "") + (f"/{' '.join(parts['unit'].casefold().split())}" if parts.get("unit") and not re.match(r"(?i)(?:troy\s+)?(?:ounce|oz|barrel)", parts["unit"]) else ""))
    else:
        base, target = currency(parts["base"]), currency(parts.get("target") or "") or money
        target = target or ("USD" if base not in ("", "USD") else "")
        key = alert_key(f"{base}/{target}") if base and target else ""
    if not key:
        return None
    said = f"{parts['verb']} {parts.get('direction') or ''}".casefold()
    way = "below" if re.search(r"below|under|less|lower|cheaper|down|falls|drops", said) else "above" if re.search(r"above|over|past|more|higher|up\s+to|rises|climbs", said) else ""
    return "market_alerts", {"action": "add", "symbol": key, "price": price, **({"direction": way} if way else {})}


# ---------------------------------------------------------------------- the figures
def _from_the_day(points: list[tuple[str, float]], latest: tuple[str, float] | None, days: int) -> list[tuple[str, float]]:
    """The figures from ``days`` before the newest one on; the one that stood on that day comes first, as the words count it."""
    if latest and points and latest[0] >= points[-1][0]:
        points = [*(one for one in points if one[0] != latest[0]), latest]
    if not points:
        return []
    start = str(date.fromisoformat(points[-1][0]) - timedelta(days=days))
    return points[max((number for number, one in enumerate(points) if one[0] <= start), default=0):]


#: Who computes each index.
_PUBLISHERS = {"S&P 500": "S&P Dow Jones Indices", "Dow Jones": "S&P Dow Jones Indices", "Nasdaq": "Nasdaq", "Nasdaq 100": "Nasdaq", "Nikkei 225": "Nikkei", "VIX": "Cboe"}
_REFERENCE = "reference rates of central banks, collected by Frankfurter (frankfurter.dev)"


class MoneyRates:
    def __init__(self, fetcher: Callable[[], Any], markets: Callable[[], Any] | None = None, *, today: Callable[[], date] = lambda: datetime.now(UTC).date()) -> None:
        self.fetcher, self.markets, self.today = fetcher, markets, today
        self._kept: dict[str, tuple[float, Any]] = {}

    def _read(self, url: str, seconds: float, kind: str = "json") -> Any:
        """A source's answer, kept for as long as it stays the same there."""
        kept = self._kept.get(url)
        if kept and time.monotonic() - kept[0] < seconds:
            return kept[1]
        content = bytes(self.fetcher().fetch(url, 3_000_000, accept=None, timeout=15).content)
        value = json.loads(content) if kind == "json" else content.decode("utf-8", "replace")
        if len(self._kept) > 200:
            self._kept.clear()
        self._kept[url] = (time.monotonic(), value)
        return value

    def rows(self, base: str, quotes: list[str], since: date | str, until: date | str = "", group: str = "") -> list[dict[str, Any]]:
        found = self._read(f"{FRANKFURTER}rates?base={base.lower()}&quotes={','.join(quotes).lower()}&from={since}" + (f"&to={until}" if until else "") + (f"&group={group}" if group else ""), 900)
        return sorted((row for row in found if isinstance(row, dict) and row.get("rate")), key=lambda row: row["date"])

    def _history(self, base: str, quotes: list[str]) -> dict[str, dict[str, Any]]:
        """For each quote the newest rate and those of a day, a week, a month and a year before."""
        today, result = self.today(), {}
        rows = self.rows(base, quotes, today - timedelta(days=375), today - timedelta(days=364)) + self.rows(base, quotes, today - timedelta(days=45))
        for quote in quotes:
            mine = [row for row in rows if row["quote"] == quote]
            if not mine or date.fromisoformat(mine[-1]["date"]) < today - timedelta(days=45):
                continue
            last, before = mine[-1], {}
            newest = date.fromisoformat(last["date"])
            for name, days in (("day", 1), ("week", 7), ("month", 30), ("year", 365)):
                if then := next((row for row in reversed(mine) if date.fromisoformat(row["date"]) <= newest - timedelta(days=days)), None):
                    before[name] = {"date": then["date"], "rate": then["rate"], "change_pct": round((last["rate"] - then["rate"]) / then["rate"] * 100, 4)}
            result[quote] = {"rate": float(last["rate"]), "date": last["date"], "before": before}
        return result

    def _plain_rates(self, base: str, quotes: list[str]) -> dict[str, dict[str, Any]]:
        """Today's rates from the second source, for when the first can't be reached."""
        value = self._read(f"{OPEN_RATES}{base}", 3600)
        day = datetime.fromtimestamp(int(value.get("time_last_update_unix") or time.time()), UTC).date()
        return {quote: {"rate": float(value["rates"][quote]), "date": str(day), "before": {}} for quote in quotes if value.get("rates", {}).get(quote)}

    def convert(self, base: str, target: str = "", amount: float = 1.0, date: str = "", since: str = "", until: str = "", asked: str = "", span: str = "day") -> dict[str, Any]:
        code, wanted = currency(base), currency(target)
        coin, wanted_coin = "" if code else _coin(base), "" if wanted else _coin(target)
        for said, found in ((base, code or coin), (target, wanted or wanted_coin or not target)):
            if not found:
                raise NoRate(f"I don't know a currency called “{said}”. Use its name or its three letters, for example “100 USD to INR”.")
        value: dict[str, Any] = {"money_rates": True, "currency_view": True, "amount": float(amount), "base": code or coin, "target": wanted or wanted_coin, "asked": asked, "span": span or "day",
                                 "assumed": [f"I took “{said}” as {CURRENCIES[found][1]}; say “{_SHARED[said.casefold()]}” if you meant those." for said, found in ((base, code), (target, wanted)) if said.casefold() in _SHARED]}
        if coin or wanted_coin:                                       # its live price on Kraken, then the reference rate
            return self._with_coin(value, coin, wanted_coin)
        quotes = [wanted] if wanted else [quote for quote in MAIN if quote != code][:6]
        if since:
            rows = self.rows(code, quotes, since, until, "month")
            averages = {quote: [float(row["rate"]) for row in rows if row["quote"] == quote] for quote in quotes}
            value["period"] = {"since": since, "until": until or since, "rates": {quote: sum(found) / len(found) for quote, found in averages.items() if found}}
        elif date:
            rows = self.rows(code, quotes, _earlier(date, 7), date)
            newest = {row["quote"]: {"rate": float(row["rate"]), "date": row["date"]} for row in rows}
            value["then"] = {quote: newest[quote] for quote in quotes if quote in newest}
        if since and not value["period"]["rates"] or date and not value["then"]:
            raise NoRate(f"There is no published rate between {spelled(code, 2)} and {' or '.join(spelled(quote, 2) for quote in quotes[:2])} for that time.")
        value["source"] = _REFERENCE
        try:
            value["rates"] = self._history(code, quotes)
        except Exception:                                             # the second source has today's rates, without the days before
            log_swallowed(_log, "reading exchange rates from Frankfurter")
            value["rates"] = {}
        if not value["rates"]:
            value["rates"], value["source"] = self._plain_rates(code, quotes), "Rates By Exchange Rate API (www.exchangerate-api.com)"
        if not value["rates"]:
            raise NoRate(f"No source gives a rate between {spelled(code, 2)} and {spelled(quotes[0], 2)} at the moment.")
        other = wanted or ("EUR" if code == "USD" else "USD")
        return self._drawn(value, lambda days: [(row["date"], float(row["rate"])) for row in self.rows(code, [other], self.today() - timedelta(days=days), "", "month" if days > 1000 else "")],
                           title=f"The {spelled(code, 1)} against the {spelled(other, 1)}", subtitle=f"{spelled(other, 2)[:1].upper()}{spelled(other, 2)[1:]} for 1 {spelled(code, 1)}", unit=_SHOWN.get(other, other))

    def _drawn(self, value: dict[str, Any], points: Callable[[int], list[tuple[str, float]]], *, title: str, subtitle: str, unit: str, source: str = "", latest: tuple[str, float] | None = None, **more: str) -> dict[str, Any]:
        """The same answer with a chart of the time that was asked about, when it was longer than a day.

        ``source`` is where the earlier figures stand, ``latest`` the price of the answer when that is newer than they are.
        """
        source = source or value["source"]
        asked, span = value.get("asked") or "", value.get("span") or "day"
        if asked != "chart" and (not asked or span == "day"):
            return value
        from app.charts import line_chart, with_unit

        days, over = _CHART_DAYS["week" if span == "day" else span]
        try:
            found = _from_the_day(points(days + _BEFORE), latest, days)
            if len(found) < 3:                                        # a monthly series over a week: show its year
                days, over = _CHART_DAYS["year"]
                found = _from_the_day(points(days + _BEFORE), latest, days)
            picture = line_chart(f"{title}, {over}", [(title, found)], subtitle=subtitle, unit=unit, source=f"{source[:1].upper()}{source[1:]}",
                                 headline=with_unit(rate_figure(found[-1][1]), unit) if value.get("currency_view") else True)
        except Exception as error:
            if asked == "chart":
                raise NoRate(f"I could not draw that chart: {error}") from error
            log_swallowed(_log, "drawing the chart beside an answer")
            return value
        high, low = max(found, key=lambda one: one[1]), min(found, key=lambda one: one[1])
        return {**value, "drawn": {**more, "picture": str(picture), "source": source, "title": title, "over": over, "first": found[0], "last": found[-1], "high": high, "low": low, "points": len(found),
                                   "change_pct": round((found[-1][1] - found[0][1]) / found[0][1] * 100, 4) if found[0][1] else None}}

    # ------------------------------------------------------------------ share indexes
    def index(self, name: str = "market", asked: str = "", span: str = "day") -> dict[str, Any]:
        """The closing level of a share index, and right now the fund that follows it; "market" gives the three US ones."""
        said = " ".join(str(name or "market").casefold().split())
        chosen = next((index for index in _INDEXES if index.casefold() == said), "") or _INDEX_NAMES.get(said, "")
        if not chosen and said not in ("market", "stock market", "the market", "us stock market", "wall street"):
            raise NoRate(f"I have no open source for the index “{name}”. I have {', '.join(_INDEXES)}.")
        rows = []
        for one in [chosen] if chosen else _US_MARKET:
            series, what, _names = _INDEXES[one]
            try:
                past = self._csv(series, 400, 1800)
            except Exception:
                log_swallowed(_log, f"reading the level of the {one}")
                continue
            if past:
                rows.append({"name": one, "what": what, "level": past[-1][1], "at": past[-1][0], "changes": self.changes_of(past)})
        if not rows:
            raise NoRate("The closing levels of the share indexes can't be read at the moment.")
        value: dict[str, Any] = {"money_rates": True, "index_view": True, "rows": rows, "asked": asked, "span": span or "day", "market": not chosen,
                                 "source": " and ".join(dict.fromkeys(_PUBLISHERS[row["name"]] for row in rows)) + ", published by the St. Louis Fed (fred.stlouisfed.org)"}
        fund = {"S&P 500": "SPY", "Nasdaq": "QQQ", "Nasdaq 100": "QQQ"}.get(rows[0]["name"])
        if fund and self.markets and value["span"] == "day" and asked != "chart":
            try:
                quote = self.markets().quote(fund, "USD", "stock")
                value["fund"] = {"symbol": fund, "follows": "S&P 500" if fund == "SPY" else "Nasdaq 100", "price": quote["price"], "change_pct": quote.get("change_today_pct")}
            except Exception:                                         # the closing level stands without it
                log_swallowed(_log, "reading the fund that follows a share index")
        first = rows[0]
        return self._drawn(value, lambda days: self._csv(_INDEXES[first["name"]][0], days, 1800), title=first["name"], subtitle=f"Closing level, {first['what'].split(';')[0]}", unit="",
                           source=f"{_PUBLISHERS[first['name']]}, published by the St. Louis Fed (fred.stlouisfed.org)")

    def _with_coin(self, value: dict[str, Any], coin: str, wanted_coin: str) -> dict[str, Any]:
        markets = self.markets() if self.markets else None
        if markets is None:
            raise NoRate("The crypto market data isn't available in this session.")
        price = lambda symbol: float(markets.quote(symbol, "USD", "crypto")["price"])
        dollars = price(coin) if coin else 1.0 if value["base"] == "USD" else 1 / self._usd_to(value["base"])
        value["target"] = value["target"] or "USD"
        rate = dollars / price(wanted_coin) if wanted_coin else dollars * (1.0 if value["target"] == "USD" else self._usd_to(value["target"]))
        plain = coin and wanted_coin or "USD" in (value["base"], value["target"])
        return {**value, "coin": True, "rates": {value["target"]: {"rate": rate, "date": str(self.today()), "before": {}}}, "source": "the last trade on Kraken" + ("" if plain else " and the central banks' reference rate for the dollar")}

    def _usd_to(self, code: str) -> float:
        """How many of ``code`` one US dollar buys."""
        try:
            return self._history("USD", [code])[code]["rate"]
        except Exception:                                             # the second source has today's rate
            log_swallowed(_log, "reading an exchange rate from Frankfurter")
            return self._plain_rates("USD", [code])[code]["rate"]

    def value_of(self, key: str) -> float:
        """The figure an alert under ``key`` waits for: dollars an ounce for "gold", rupees a dollar for "USD/INR"."""
        if "/" in key and "@" not in key and key.isupper():
            base, target = key.split("/")
            return self._history(base, [target])[target]["rate"]
        kind, _, rest = key.partition("@")
        code, _, unit = rest.partition("/")
        kind, _, plain_unit = kind.partition("/")
        unit = unit or plain_unit
        if kind in ("brent", "wti"):
            price = self._oil("Brent" if kind == "brent" else "WTI")["kinds"][0]["usd"]
        else:
            live = self._metal(kind)
            price = live["usd_per_gram"] * _WEIGHTS[unit] if unit else live["usd"]
        return price * (self._usd_to(code) if code else 1.0)

    # ------------------------------------------------------------------ raw materials
    def commodity(self, name: str = "all", currency_word: str = "USD", unit: str = "", amount: float = 1.0, carat: int = 0, asked: str = "", span: str = "day") -> dict[str, Any]:
        code = currency(currency_word) or _PLACES.get(str(currency_word).casefold()) or "USD"
        if str(name).casefold() == "all":
            return self.overview(code)
        kind = commodity(name)
        if not kind:
            raise NoRate(f"I have no price source for “{name}”. I have " + ", ".join((*_METALS, "oil", *_SERIES)) + ".")
        value: dict[str, Any] = {"money_rates": True, "commodity_view": True, "name": kind, "currency": code, "asked": asked, "span": span or "day", "exchange": 1.0 if code == "USD" else self._usd_to(code)}
        if kind in _METALS:
            value |= self._metal(kind) | ({"unit": unit, "amount": float(amount)} if unit in _WEIGHTS else {}) | ({"carat": int(carat)} if carat and kind == "gold" else {})
        else:
            value |= self._oil(_OIL[kind]) if kind in _OIL else self._series(kind)
        name, per = (f"{_OIL[kind] or 'Brent'} oil", "barrel") if kind in _OIL else (kind[:1].upper() + kind[1:], value["per"])
        shown, times, latest, source = "USD", 1.0, None, ""
        if kind in _METALS:                                           # the live price stands at the end of the reference prices
            if kind != "copper":
                shown, share = code, (value.get("carat") or 24) / 24
                times = share * (_WEIGHTS[value["unit"]] / GRAM if value.get("unit") else 1 / GRAM if value.get("carat") else 1.0)
                name, per = (f"{value['carat']}-carat gold" if value.get("carat") else name), value.get("unit") or ("gram" if value.get("carat") else per)
            latest = (str(self.today()), value["usd"] * times * (value["exchange"] if shown != "USD" else 1.0))
            source = ("the IMF's monthly average, published by the St. Louis Fed (fred.stlouisfed.org)" if kind == "copper" else _REFERENCE) + "; the newest point is the spot price at gold-api.com"
        elif kind in _OIL:
            latest, source = (value["at"], value["kinds"][0]["usd"]), "the U.S. Energy Information Administration (eia.gov and fred.stlouisfed.org)"
        return self._drawn(value, lambda days: [(day, price * times) for day, price in self._past(kind, days, shown)], title=name, subtitle=f"{spelled(shown, 2)[:1].upper()}{spelled(shown, 2)[1:]} a {per}".replace(" a ounce", " an ounce"),
                           unit=_SHOWN.get(shown, shown).strip(), source=source, latest=latest, currency=shown, per=per)

    def _past(self, kind: str, days: int, code: str = "USD") -> list[tuple[str, float]]:
        """Its earlier prices, oldest first: a metal's in ``code``, everything else in dollars."""
        if kind in _METALS and kind != "copper":
            return [(row["date"], float(row["rate"])) for row in self.rows(_METALS[kind], [code], self.today() - timedelta(days=days), "", "month" if days > 1000 else "")]
        if kind == "copper":                                          # the IMF's monthly averages: dollars a tonne, shown a pound
            return [(day, price / (1e6 / POUND)) for day, price in self._csv("PCOPPUSDM", days)]
        if kind in _OIL:
            return self._csv("DCOILWTICO" if _OIL[kind] == "WTI" else "DCOILBRENTEU", days)
        series, _what, _unit, times = _SERIES[kind]
        return [(day, price * times) for day, price in self._csv(series, days)]

    def _metal(self, kind: str) -> dict[str, Any]:
        live = self._read(GOLD_API + _METALS[kind], 30)
        price, changes = float(live["price"]), {}
        per_gram = price / (POUND if kind == "copper" else GRAM)
        try:
            if kind == "copper":                                      # no daily reference for it: the IMF's monthly averages stand in
                changes = {"year": _change(per_gram * 1e6, self._csv("PCOPPUSDM", 430), self.today(), 360)}
            else:
                rows = [(row["date"], float(row["rate"])) for row in self.rows(_METALS[kind], ["USD"], self.today() - timedelta(days=375))]
                changes = {name: _change(price, rows, self.today(), days) for name, days in (("day", 1), ("week", 7), ("month", 30), ("year", 365))}
        except Exception:                                             # the live price stands without what it was before
            log_swallowed(_log, "reading a metal's earlier prices")
        return {"metal": True, "usd": price, "per": "pound" if kind == "copper" else "troy ounce", "usd_per_gram": per_gram, "at": str(live.get("updatedAt") or ""), "changes": {name: found for name, found in changes.items() if found},
                "source": "the spot price at gold-api.com"}

    def _oil(self, wanted: str) -> dict[str, Any]:
        """The newest closing price: the EIA's list of the last working day, or its public series, which runs a week behind."""
        from bs4 import BeautifulSoup

        found: dict[str, tuple[float, float | None]] = {}
        closed, source = self.today(), "the daily price list of the U.S. Energy Information Administration (eia.gov)"
        try:
            text = " ".join(BeautifulSoup(self._read(EIA_PRICES, 1800, "text"), "html.parser").get_text(" ").split())
            if day := re.search(r"Wholesale Spot Petroleum Prices,\s*(\d{1,2})/(\d{1,2})/(\d\d)", text):
                closed = date(2000 + int(day[3]), int(day[1]), int(day[2]))
                found = {name: (float(match[1]), float(match[2])) for name in ("Brent", "WTI") if (match := re.search(rf"\b{name}\s+(\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)", text))}
        except Exception:
            log_swallowed(_log, "reading the daily oil prices")
        kinds = []
        for name in [wanted] if wanted else ["Brent", "WTI"]:
            try:
                past = self._csv("DCOILBRENTEU" if name == "Brent" else "DCOILWTICO", 400)
            except Exception:                                         # today's price stands without the earlier ones
                log_swallowed(_log, "reading earlier oil prices")
                past = []
            if name not in found and past:
                closed, source = date.fromisoformat(past[-1][0]), "the U.S. Energy Information Administration's daily series, published by the St. Louis Fed (fred.stlouisfed.org)"
                found[name] = (past[-1][1], None)
            if name in found:
                price, change = found[name]
                changes = {span: _change(price, past, closed, days) for span, days in (("day", 1), ("week", 7), ("month", 30), ("year", 365))}
                if change is not None:
                    changes["day"] = {"change_pct": change}
                kinds.append({"name": name, "usd": price, "changes": {span: move for span, move in changes.items() if move}})
        if not kinds:
            raise NoRate("The U.S. Energy Information Administration gives no oil price at the moment.")
        return {"oil": True, "per": "barrel", "kinds": kinds, "at": str(closed), "source": source}

    @staticmethod
    def changes_of(points: list[tuple[str, float]]) -> dict[str, dict[str, Any]]:
        """How far the newest figure of a daily series is from those of a day, a week, a month and a year before."""
        (day, level), found = points[-1], {}
        for name, days in (("day", 1), ("week", 7), ("month", 30), ("year", 365)):
            if change := _change(level, points, date.fromisoformat(day), days):
                found[name] = change
        return found

    def many(self, series: list[str], days: int, seconds: float = 3600 * 6) -> dict[str, list[tuple[str, float]]]:
        """Several public series in one request. Each needs its own first day: with one for all, the whole history came (743 KB)."""
        start = str(self.today() - timedelta(days=days))
        lines = self._read(FRED.format(series=",".join(series), start=",".join([start] * len(series))), seconds, "text").splitlines()
        found: dict[str, list[tuple[str, float]]] = {name: [] for name in series}
        names = [name.strip() for name in lines[0].split(",")[1:]] if lines else []
        for line in lines[1:]:
            day, *figures = line.split(",")
            for name, value in zip(names, figures):
                if name in found and re.fullmatch(r"-?\d+(?:\.\d+)?", value.strip()):
                    found[name].append((day, float(value)))
        return found

    def _csv(self, series: str, days: int, seconds: float = 3600 * 6) -> list[tuple[str, float]]:
        text = self._read(FRED.format(series=series, start=self.today() - timedelta(days=days)), seconds, "text")
        return [(parts[0], float(parts[1])) for line in text.splitlines()[1:] if len(parts := line.split(",")) == 2 and re.fullmatch(r"-?\d+(?:\.\d+)?", parts[1].strip())]

    def _series(self, kind: str, points: list[tuple[str, float]] | None = None) -> dict[str, Any]:
        series, what, unit, times = _SERIES[kind]
        rows = [(day, price * times) for day, price in (self._csv(series, 460) if points is None else points)]
        if not rows:
            raise NoRate(f"The public price series for {kind} has no recent figure.")
        (day, price), monthly = rows[-1], len(rows) < 30
        changes = {name: _change(price, rows, date.fromisoformat(day), days) for name, days in ([("month", 28), ("year", 360)] if monthly else [("day", 1), ("week", 7), ("month", 30), ("year", 365)])}
        return {"series": True, "what": what, "usd": price, "per": unit, "at": day, "monthly": monthly, "changes": {name: found for name, found in changes.items() if found},
                "source": ("the IMF's monthly average" if monthly else "the U.S. Energy Information Administration") + ", published by the St. Louis Fed (fred.stlouisfed.org)"}

    def overview(self, currency_word: str = "USD") -> dict[str, Any]:
        """Metals, oil and gas in one list."""
        code = currency(currency_word) or "USD"
        rate, rows, sources = 1.0 if code == "USD" else self._usd_to(code), [], []
        for kind in (*_METALS, "oil", "natural gas"):
            try:
                found = self._metal(kind) if kind in _METALS else self._oil("") if kind == "oil" else self._series(kind)
            except Exception:                                         # one source missing leaves the others
                log_swallowed(_log, f"reading the price of {kind}")
                continue
            sources.append(found["source"])
            for one in found.get("kinds") or [found]:
                percent = {span: (one["changes"].get(span) or {}).get("change_pct") for span in ("day", "week", "month", "year")}
                rows.append({"name": f"{one['name']} oil" if kind == "oil" else kind, "price": one["usd"] * rate, "per": found["per"], "change_pct": percent, "at": found["at"]})
        if not rows:
            raise NoRate("None of the price sources can be reached at the moment.")
        return {"money_rates": True, "commodity_list": True, "currency": code, "rows": rows, "source": "; ".join(dict.fromkeys(sources))}


def _earlier(day: str, days: int) -> str:
    return str(date.fromisoformat(day) - timedelta(days=days))


def _change(price: float, rows: list[tuple[str, float]], newest: date, days: int) -> dict[str, Any] | None:
    """How far ``price`` is from the last figure at least ``days`` days old; None when there is none near that day."""
    then = next(((day, old) for day, old in reversed(rows) if date.fromisoformat(day) <= newest - timedelta(days=days)), None)
    if not then or not then[1] or (newest - date.fromisoformat(then[0])).days > days + (35 if days >= 28 else 6):
        return None
    return {"date": then[0], "price": then[1], "change_pct": round((price - then[1]) / then[1] * 100, 4)}


#: Read before a chart's first day: a monthly average stands on the first of its month and comes weeks after that month's end. With 45
#: days, "the last 12 months" of wheat were 11, and up 10.3% beside a reply that said 11.3% (2026-12-23).
_BEFORE = 110
#: How many days a chart shows, and how that is said.
_CHART_DAYS = {"week": (7, "the last week"), "month": (30, "the last 30 days"), "3 months": (91, "the last 3 months"), "6 months": (182, "the last 6 months"), "year": (365, "the last 12 months"), "5 years": (1826, "the last 5 years"),
               "10 years": (3652, "the last 10 years")}
# ---------------------------------------------------------------------- replies
_AGO = {"day": "yesterday", "week": "a week ago", "month": "a month ago", "year": "a year ago"}
_OVER = {"day": "since yesterday", "week": "over the last 7 days", "month": "over the last 30 days", "year": "over the last 12 months"}


def moved(change: float) -> str:
    return "practically unchanged" if abs(change) < .05 else f"{'up' if change > 0 else 'down'} {abs(change):.1f}%"


def direct(asked: str, change: float, subject: str, when: str) -> str:
    """The answer to "is it up?" first: yes or no, then how far. ``when``: "since yesterday"."""
    said = f"{subject} is {moved(change)} {when}"
    if asked in ("up", "down") and abs(change) >= .05:
        return ("Yes: " if (change > 0) == (asked == "up") else "No: ") + said
    return said[:1].upper() + said[1:]


def _day_words(day: str) -> str:
    found = date.fromisoformat(day[:10])
    return f"{found.day} {found:%B %Y}"


def _since(span: str, change: dict[str, Any], newest: str) -> str:
    """"since yesterday", or the day itself when the last figure is older: after a weekend."""
    if span == "day" and change.get("date") and (date.fromisoformat(newest[:10]) - date.fromisoformat(change["date"])).days > 1:
        return f"since {_day_words(change['date'])}"
    return _OVER[span]


def _period_words(period: dict[str, Any]) -> str:
    since, until = date.fromisoformat(period["since"]), date.fromisoformat(period["until"])
    return f"in {since:%B %Y}" if (since.year, since.month) == (until.year, until.month) else f"in {since.year}"


def _name(code: str, amount: float = 2.0) -> str:
    return spelled(code, amount) if code in CURRENCIES else code


def _currency_lines(value: dict[str, Any]) -> list[str]:
    base, amount, rates, target, asked, span = value["base"], value["amount"], value["rates"], value.get("target") or "", value.get("asked") or "", value.get("span") or "day"
    one, then, period = _name(base, 1), value.get("then") or {}, value.get("period")
    day = next(iter(rates.values()))["date"]
    source = f"Source: {value['source']}" + ("." if value.get("coin") else f", {_day_words(day)}.") + (" An exchange adds its own fee." if value.get("coin") else " A bank, a card or an exchange office gives a little less.")
    lines: list[str] = []
    against = target or ("EUR" if base == "USD" else "USD")
    if asked and (move := ((rates.get(against) or {}).get("before") or {}).get(span)):
        lines.append(direct(asked, move["change_pct"], f"the {one}", _since(span, move, rates[against]["date"])) + f" against the {_name(against, 1)}.")
    old = {quote: found["rate"] for quote, found in then.items()} or (period or {}).get("rates") or {}
    when = f"On {_day_words(next(iter(then.values()))['date'])}" if then else f"On average {_period_words(period)}" if period else ""
    if not target:
        if old:
            shown = [quote for quote in old if quote in rates][:4]
            return [f"{when}, 1 {one} was " + ", ".join(f"{rate_figure(old[quote])} {_name(quote)}" for quote in shown) + ".", "Now it is " + ", ".join(f"{rate_figure(rates[quote]['rate'])} {_name(quote)}" for quote in shown) + ".", source]
        lines.append(f"1 {one} is worth:")
        for quote, row in rates.items():
            year = (row["before"].get("year") or {}).get("change_pct")
            lines.append(f"- {rate_figure(row['rate'])} {_name(quote)}" + ("" if year is None else f" ({moved(year)} in a year)"))
        return [*lines, source, *value.get("assumed", [])]
    row = rates[target]
    rate = row["rate"]
    count = "1" if amount == 1 else f"{amount:,.0f}" if float(amount).is_integer() else f"{amount:,.8f}".rstrip("0") if value.get("coin") else f"{amount:,.2f}"
    result = lambda at: rate_figure(at) if amount == 1 else figure(amount * at, target)
    if old:
        return [f"{when}, {count} {_name(base, amount)} {'was' if amount == 1 else 'were'} {result(old[target])} {_name(target)}.",
                f"Now it is {result(rate)}: the {one} is {moved((rate - old[target]) / old[target] * 100)} since then.", source, *value.get("assumed", [])]
    lines.append(f"{count} {_name(base, amount)} {'is' if amount == 1 or base not in CURRENCIES else 'are'} {result(rate)} {_name(target)}.")
    if amount != 1:
        lines.append(f"The rate: 1 {one} = {rate_figure(rate)} {_name(target)}.")
    told = [f"{moved(row['before'][key]['change_pct'])} from {_AGO[key]}" + (f" ({rate_figure(row['before'][key]['rate'])})" if key == "year" else "") for key in ("week", "year") if key in row["before"] and not (asked and key == span)]
    if told:
        lines.append(f"The {one} is " + " and ".join(told) + f" against the {_name(target, 1)}.")
    return [*lines, source, *value.get("assumed", [])]


def _index_lines(value: dict[str, Any]) -> list[str]:
    rows, asked, span, lines = value["rows"], value.get("asked") or "", value.get("span") or "day", []
    fund, first = value.get("fund") or {}, rows[0]
    if asked and span == "day" and fund.get("change_pct") is not None:
        lines.append(direct(asked, fund["change_pct"], f"the {first['name']}", "today") + f", going by the fund that follows the {fund['follows']} and trades around the clock (${fund['price']:,.2f} now, counted from 00:00 UTC).")
    elif asked and asked != "chart" and (move := first["changes"].get(span)):
        lines.append(direct(asked, move["change_pct"], f"the {first['name']}", "on the day of the last close" if span == "day" else _OVER[span]) + ".")
    for row in rows:
        day, told = (row["changes"].get("day") or {}).get("change_pct"), _before(row["changes"], ("week", "year"))
        said = f"{row['name']}: {row['level']:,.2f}" + ("" if day is None else f", {moved(day)} on the day") + (f"; {told}" if told else "") + "."
        lines.append(f"- {said}" if len(rows) > 1 else said)
    days = {row["at"] for row in rows}
    lines.append(f"{'Closing levels' if len(rows) > 1 else 'Closing level'} of {_day_words(max(days))}. Source: {value['source']}.")
    if len(rows) == 1:
        lines.insert(len(lines) - 1, f"It measures {first['what']}.")
    return lines


_SITE = re.compile(r"[a-z-]+(?:\.[a-z-]+)*\.(?:com|org|gov|dev)\b")


def _drawn_lines(value: dict[str, Any], lines: list[str]) -> list[str]:
    """The words about the drawn time and the picture, after the answer; for a chart alone they are the answer."""
    if not (drawn := value.get("drawn")):
        return lines
    own = value.get("target") or ("EUR" if value.get("base") == "USD" else "USD") if value.get("currency_view") else drawn.get("currency") or ""
    written = (lambda price: f"{rate_figure(price)} {_name(own)}") if value.get("currency_view") else (lambda price: f"{_SHOWN.get(own, own + ' ' if own else '')}{price:,.2f}")
    per = f" {'an' if drawn['per'][0] in 'aeiou' else 'a'} {drawn['per']}" if drawn.get("per") else ""
    # A month's average has the first of the month as its date.
    monthly = len([point for point in (drawn["first"], drawn["high"], drawn["low"]) if point[0].endswith("-01")]) == 3
    on = lambda point: f"in {date.fromisoformat(point[0]):%B %Y}" if monthly and point[0].endswith("-01") else f"on {_day_words(point[0])}"
    if value.get("asked") == "chart":
        change = drawn["change_pct"]
        lines = [f"{drawn['title']} over {drawn['over']}: " + (moved(change) if change is not None else "") + f", from {written(drawn['first'][1])} {on(drawn['first'])} to {written(drawn['last'][1])}{per} {on(drawn['last'])}.",
                 *(["The chart is in US dollars."] if value.get("commodity_view") and value["currency"] != own else []), f"Source: {drawn['source']}."]
    elif not set(_SITE.findall(drawn["source"])) & set(_SITE.findall(value["source"])) - {"gold-api.com"}:
        lines = [*lines[:-1], lines[-1].rstrip(".") + f"; the chart: {drawn['source']}."]
    return [*lines[:-1], f"The highest in {drawn['over']} was {written(drawn['high'][1])} {on(drawn['high'])}, the lowest {written(drawn['low'][1])} {on(drawn['low'])}.", drawn["picture"], lines[-1]]


def _price(value: dict[str, Any], dollars: float) -> str:
    code = value["currency"]
    return _SHOWN.get(code, code + " ") + figure(dollars * value.get("exchange", 1.0), code)


def _before(changes: dict[str, Any], spans: tuple[str, ...]) -> str:
    parts = [f"{moved(changes[key]['change_pct'])} from {_AGO[key]}" for key in spans if changes.get(key)]
    return ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if parts else ""


def _commodity_lines(value: dict[str, Any]) -> list[str]:
    name, span, asked, lines = value["name"], value.get("span") or "day", value.get("asked") or "", []
    exchange = "" if value["currency"] == "USD" else f" 1 US dollar = {rate_figure(value['exchange'])} {spelled(value['currency'], 2)}."
    if value.get("oil"):
        for number, kind in enumerate(value["kinds"]):
            changes = kind["changes"]
            if asked and not number and changes.get(span):
                lines.append(direct(asked, changes[span]["change_pct"], f"{kind['name']} oil", "on the day" if span == "day" else _OVER[span]) + ".")
            day, later = (changes.get("day") or {}).get("change_pct"), _before(changes, ("week", "year"))
            lines.append(f"{'- ' if len(value['kinds']) > 1 else ''}{kind['name']} crude oil: {_price(value, kind['usd'])} a barrel" + ("" if day is None else f", {moved(day)} on the day") + (f"; {later}" if later else "") + ".")
        return [*lines, f"Closing prices of {_day_words(value['at'])}. Source: {value['source']}.{exchange}"]
    changes = value["changes"]
    if value.get("series"):
        key = span if changes.get(span) else "month"
        if asked and changes.get(key):
            lines.append(direct(asked, changes[key]["change_pct"], name, _OVER[key]) + ".")
        when = f"{date.fromisoformat(value['at']):%B %Y}, the newest month published" if value["monthly"] else _day_words(value["at"])
        lines.append(f"{value['what'][:1].upper()}{value['what'][1:]}: {_price(value, value['usd'])} a {value['per']} ({when}).")
        told = _before(changes, ("month", "year"))
        return [*lines, *([f"It is {told}."] if told else []), *(["That is the trade price of the raw goods, not a shop price."] if name in _FOOD else []), f"Source: {value['source']}.{exchange}"]
    gram = value["usd_per_gram"]
    if asked and changes.get(span):
        lines.append(direct(asked, changes[span]["change_pct"], name, _since(span, changes[span], value["at"] or str(datetime.now(UTC).date()))) + ".")
    if value.get("unit"):
        unit, amount, share = value["unit"], value["amount"], (value.get("carat") or 24) / 24
        weight = 28.349523125 if name == "copper" and unit in ("ounce", "ounces", "oz") else _WEIGHTS[unit]
        what = f"{amount:g} {unit}" if amount != 1 else f"{'An' if unit[0] in 'aeiou' else 'A'} {unit}"
        lines.append(f"{what} of {str(value['carat']) + '-carat ' if value.get('carat') else ''}{name} {'is' if amount == 1 else 'are'} {_price(value, gram * weight * amount * share)} right now.")
    elif value.get("carat"):
        lines.append(f"{value['carat']}-carat gold is at {_price(value, gram * value['carat'] / 24)} a gram right now.")
    else:
        lines.append(f"{name[:1].upper()}{name[1:]} is at {_price(value, value['usd'])} a {value['per']} right now" + (f", {_price(value, gram * 1e6)} a tonne." if name == "copper" else f", {_price(value, gram)} a gram."))
    if name == "gold":
        lines.append("A gram by purity: " + ", ".join(f"{carat} carat {_price(value, gram * carat / 24)}" for carat in (24, 22, 21, 18)) + ".")
    told = _before(changes, tuple(key for key in ("day", "week", "year") if not (asked and key == span)))
    at = f", {value['at'][11:16]} UTC" if len(value["at"]) >= 16 else ""
    return [*lines, *([f"It is {told}."] if told else []), *(["That is the world price of the metal itself; a shop adds its making charge and tax."] if name in ("gold", "silver", "platinum") else []), f"Source: {value['source']}{at}.{exchange}"]


def report_lines(value: dict[str, Any]) -> str:
    if value.get("currency_view"):
        return "\n".join(_drawn_lines(value, _currency_lines(value)))
    if value.get("index_view"):
        return "\n".join(_drawn_lines(value, _index_lines(value)))
    if value.get("commodity_list"):
        lines = []
        for row in value["rows"]:
            day, year = row["change_pct"].get("day"), row["change_pct"].get("year")
            lines.append(f"- {row['name'][:1].upper()}{row['name'][1:]}: {_SHOWN.get(value['currency'], value['currency'] + ' ')}{figure(row['price'], value['currency'])} a {row['per']}" + ("" if day is None else f", {moved(day)} on the day")
                         + ("" if year is None else f", {moved(year)} in a year"))
        return "\n".join([*lines, f"Sources: {value['source']}."])
    return "\n".join(_drawn_lines(value, _commodity_lines(value)))


def register_money_rates_tools(registry: Any, rates: MoneyRates) -> None:
    short, day = {"type": "string", "minLength": 1, "maxLength": 60}, {"type": "string", "maxLength": 10}
    asked, span = {"enum": ["", "up", "down", "move", "chart"]}, {"enum": ["day", *_CHART_DAYS]}
    registry.register("currency_convert", "Exchange rates and conversions between all currencies (and coins such as bitcoin), today or on a past day, from central banks' reference rates. base and target: a name or code (“rupees”, “AED”); without "
                      "target, base against the main currencies. asked with span: whether it went up or down over that time, or a drawn chart.",
                      {"type": "object", "properties": {"base": short, "target": {"type": "string", "maxLength": 60}, "amount": {"type": "number", "minimum": 0}, "date": day, "since": day, "until": day, "asked": asked, "span": span},
                       "required": ["base"], "additionalProperties": False}, "low", "public_api_get", rates.convert)
    registry.register("commodity_price", "The price of gold, silver, platinum, palladium, copper, oil (Brent, WTI), natural gas, wheat, corn, rice, coffee, cocoa, sugar, cotton and other raw materials, in any currency; metals by gram, ounce, tola or "
                      "kilo, gold by carat. name “all” lists the main ones; asked “chart” with a span draws one.",
                      {"type": "object", "properties": {"name": short, "currency": {"type": "string", "maxLength": 60}, "unit": {"enum": ["", *_WEIGHTS]}, "amount": {"type": "number", "exclusiveMinimum": 0},
                                                        "carat": {"enum": [0, 9, 10, 14, 18, 21, 22, 24]}, "asked": asked, "span": span}, "additionalProperties": False}, "low", "public_api_get",
                      lambda name="all", currency="USD", **more: rates.commodity(name, currency, **more))
    registry.register("stock_index", "How the stock market is doing: the closing level of the S&P 500, Dow Jones, Nasdaq, Nasdaq 100, Nikkei 225 or the VIX, its change over a day, week, month and year, and a drawn chart (asked “chart”). name “market” "
                      "gives the three US indexes.", {"type": "object", "properties": {"name": {"enum": ["market", *_INDEXES]}, "asked": asked, "span": span}, "additionalProperties": False}, "low", "public_api_get", rates.index)
