"""Opening things the way the owner says it: "open Steam", "open YouTube", "open bbc.com in Chrome", "open Bluetooth settings", "open the
Trade Center".

HAYAT could start seventeen programs it knew by name. Everything else "isn't on my approved application list", also when it stood in the
Start menu, and a site was only shown as a picture in the chat, never opened in the owner's own browser (2026-12-22).

What can be opened is fixed by where it comes from: programs from this computer's Start menu, pages of Windows' settings from the list below,
HAYAT's own windows from app/gui_places.py, and addresses the owner wrote, was just shown, or that stand in a list. A name has to stand in the
owner's own message, so neither a page nor a plan opens something nobody asked for. Command windows, the registry editor, Windows'
administration tools and uninstallers stay with the owner: what is typed there takes effect at once.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import logging
import os
import re
import subprocess
import threading
import time
from typing import Any
from urllib.parse import quote_plus, urlsplit

from app.logging import log_swallowed

_log = logging.getLogger(__name__)
TOOL_NAMES = ("open_by_name", "open_website")

#: Sites by the name people use, where the address isn't simply the name (the others come from app/known_names.py).
SITES: dict[str, str] = {
    "youtube": "https://www.youtube.com/", "youtube music": "https://music.youtube.com/", "youtube studio": "https://studio.youtube.com/",
    "google": "https://www.google.com/", "gmail": "https://mail.google.com/", "google mail": "https://mail.google.com/", "google maps": "https://www.google.com/maps",
    "google drive": "https://drive.google.com/", "google docs": "https://docs.google.com/document/", "google sheets": "https://docs.google.com/spreadsheets/",
    "google slides": "https://docs.google.com/presentation/", "google calendar": "https://calendar.google.com/", "google photos": "https://photos.google.com/",
    "google translate": "https://translate.google.com/", "google news": "https://news.google.com/", "google meet": "https://meet.google.com/", "google play": "https://play.google.com/",
    "google scholar": "https://scholar.google.com/", "openstreetmap": "https://www.openstreetmap.org/",
    "whatsapp web": "https://web.whatsapp.com/", "telegram web": "https://web.telegram.org/", "messenger": "https://www.messenger.com/", "facebook": "https://www.facebook.com/",
    "facebook marketplace": "https://www.facebook.com/marketplace/", "instagram": "https://www.instagram.com/", "twitter": "https://x.com/", "x": "https://x.com/", "linkedin": "https://www.linkedin.com/",
    "reddit": "https://www.reddit.com/", "tiktok": "https://www.tiktok.com/", "pinterest": "https://www.pinterest.com/", "threads": "https://www.threads.com/", "bluesky": "https://bsky.app/",
    "netflix": "https://www.netflix.com/", "prime video": "https://www.primevideo.com/", "amazon prime": "https://www.primevideo.com/", "disney plus": "https://www.disneyplus.com/", "disney+": "https://www.disneyplus.com/",
    "spotify web": "https://open.spotify.com/", "soundcloud": "https://soundcloud.com/", "twitch": "https://www.twitch.tv/", "imdb": "https://www.imdb.com/",
    "wikipedia": "https://www.wikipedia.org/", "github": "https://github.com/", "gitlab": "https://gitlab.com/", "stack overflow": "https://stackoverflow.com/", "stackoverflow": "https://stackoverflow.com/",
    "hacker news": "https://news.ycombinator.com/", "hugging face": "https://huggingface.co/", "huggingface": "https://huggingface.co/", "kaggle": "https://www.kaggle.com/",
    "chatgpt": "https://chatgpt.com/", "claude": "https://claude.ai/", "gemini": "https://gemini.google.com/", "perplexity": "https://www.perplexity.ai/",
    "hotmail": "https://outlook.live.com/", "outlook web": "https://outlook.live.com/", "outlook online": "https://outlook.live.com/", "icloud": "https://www.icloud.com/",
    "canva": "https://www.canva.com/", "figma": "https://www.figma.com/", "notion": "https://www.notion.com/", "trello": "https://trello.com/",
    "bbc": "https://www.bbc.com/", "bbc news": "https://www.bbc.com/news", "cnn": "https://www.cnn.com/", "guardian": "https://www.theguardian.com/", "new york times": "https://www.nytimes.com/",
    "al jazeera": "https://www.aljazeera.com/", "reuters": "https://www.reuters.com/", "sky news": "https://news.sky.com/", "espn": "https://www.espn.com/", "yahoo": "https://www.yahoo.com/", "yahoo mail": "https://mail.yahoo.com/",
    "bing": "https://www.bing.com/", "duckduckgo": "https://duckduckgo.com/", "indeed": "https://www.indeed.com/", "glassdoor": "https://www.glassdoor.com/", "upwork": "https://www.upwork.com/", "fiverr": "https://www.fiverr.com/",
    "duolingo": "https://www.duolingo.com/", "coursera": "https://www.coursera.org/", "udemy": "https://www.udemy.com/", "khan academy": "https://www.khanacademy.org/", "edx": "https://www.edx.org/",
    "quora": "https://www.quora.com/", "medium": "https://medium.com/", "tradingview": "https://www.tradingview.com/", "coinmarketcap": "https://coinmarketcap.com/", "coingecko": "https://www.coingecko.com/",
    "speedtest": "https://www.speedtest.net/", "internet archive": "https://archive.org/", "tripadvisor": "https://www.tripadvisor.com/", "skyscanner": "https://www.skyscanner.net/",
}
#: "Open YouTube and search for lofi": the site's own search page.
SEARCHES: dict[str, str] = {
    "youtube": "https://www.youtube.com/results?search_query={}", "google": "https://www.google.com/search?q={}", "google maps": "https://www.google.com/maps/search/{}",
    "amazon": "https://www.amazon.com/s?k={}", "ebay": "https://www.ebay.com/sch/i.html?_nkw={}", "github": "https://github.com/search?q={}", "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
    "bing": "https://www.bing.com/search?q={}", "duckduckgo": "https://duckduckgo.com/?q={}", "reddit": "https://www.reddit.com/search/?q={}", "google scholar": "https://scholar.google.com/scholar?q={}",
}

#: Pages of Windows' settings (https://learn.microsoft.com/windows/apps/develop/launch/launch-settings): address, what a reply calls it,
#: names clear by themselves, names that need the word "settings" beside them.
SETTINGS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("ms-settings:", "Windows Settings", ("settings", "windows settings", "pc settings", "computer settings", "system settings"), ()),
    ("ms-settings:bluetooth", "Bluetooth", ("bluetooth",), ("bluetooth and devices",)), ("ms-settings:network-wifi", "Wi-Fi", ("wi fi", "wifi"), ("wireless",)),
    ("ms-settings:network-status", "Network & internet", ("network and internet",), ("network", "internet")), ("ms-settings:network-airplanemode", "Airplane mode", ("airplane mode", "aeroplane mode", "flight mode"), ()),
    ("ms-settings:network-mobilehotspot", "Mobile hotspot", ("mobile hotspot", "hotspot"), ()), ("ms-settings:network-vpn", "VPN", (), ("vpn",)), ("ms-settings:network-proxy", "Proxy", (), ("proxy",)),
    ("ms-settings:network-ethernet", "Ethernet", (), ("ethernet",)), ("ms-settings:sound", "Sound", (), ("sound", "audio", "speaker", "volume")), ("ms-settings:apps-volume", "Volume mixer", ("volume mixer",), ()),
    ("ms-settings:display", "Display", (), ("display", "screen", "monitor", "resolution", "brightness")), ("ms-settings:nightlight", "Night light", ("night light",), ()),
    ("ms-settings:storagesense", "Storage", (), ("storage", "disk space")), ("ms-settings:powersleep", "Power & sleep", ("power and sleep",), ("power", "sleep")), ("ms-settings:batterysaver", "Battery", (), ("battery", "battery saver")),
    ("ms-settings:printers", "Printers & scanners", ("printers and scanners",), ("printer", "printers", "scanner")), ("ms-settings:defaultapps", "Default apps", ("default apps", "default programs"), ("default app", "default browser")),
    ("ms-settings:startupapps", "Startup apps", ("startup apps", "startup programs"), ("startup",)), ("ms-settings:appsfeatures", "Installed apps", ("installed apps", "installed programs", "apps and features"), ("apps", "app")),
    ("ms-settings:dateandtime", "Date & time", ("date and time",), ("date", "time", "clock", "time zone")), ("ms-settings:regionlanguage", "Language", ("language and region",), ("language", "languages", "keyboard language")),
    ("ms-settings:regionformatting", "Region", (), ("region",)), ("ms-settings:mousetouchpad", "Mouse", (), ("mouse",)), ("ms-settings:devices-touchpad", "Touchpad", (), ("touchpad", "trackpad")),
    ("ms-settings:typing", "Typing", (), ("typing", "keyboard")), ("ms-settings:notifications", "Notifications", (), ("notification", "notifications")), ("ms-settings:quiethours", "Focus", ("do not disturb",), ("focus", "focus assist")),
    ("ms-settings:personalization", "Personalization", ("personalization", "personalisation"), ()), ("ms-settings:personalization-background", "Background", (), ("background", "wallpaper", "desktop background")),
    ("ms-settings:personalization-colors", "Colors", (), ("color", "colors", "colour", "colours", "dark mode")), ("ms-settings:themes", "Themes", (), ("theme", "themes")), ("ms-settings:lockscreen", "Lock screen", (), ("lock screen",)),
    ("ms-settings:taskbar", "Taskbar", (), ("taskbar", "task bar")), ("ms-settings:personalization-start", "Start", (), ("start", "start menu")), ("ms-settings:fonts", "Fonts", (), ("font", "fonts")),
    ("ms-settings:about", "About this computer", (), ("about", "about this pc", "device")), ("ms-settings:yourinfo", "Your info", (), ("account", "your info")), ("ms-settings:signinoptions", "Sign-in options", ("sign in options",), ("sign in", "windows hello", "pin")),
    ("ms-settings:otherusers", "Other users", (), ("other users", "family")), ("ms-settings:clipboard", "Clipboard", (), ("clipboard",)), ("ms-settings:multitasking", "Multitasking", (), ("multitasking",)),
    ("ms-settings:easeofaccess-display", "Accessibility", (), ("accessibility", "text size")), ("ms-settings:gaming-gamemode", "Game mode", ("game mode",), ()), ("ms-settings:usb", "USB", (), ("usb",)),
    ("ms-settings:windowsupdate", "Windows Update", ("windows update", "windows updates"), ("update", "updates")), ("ms-settings:recovery", "Recovery", (), ("recovery", "reset")), ("ms-settings:troubleshoot", "Troubleshoot", (), ("troubleshoot",)),
    ("ms-settings:activation", "Activation", (), ("activation",)), ("ms-settings:deviceencryption", "Device encryption", ("device encryption",), ("encryption",)), ("ms-settings:remotedesktop", "Remote desktop", (), ("remote desktop",)),
    ("ms-settings:privacy-location", "Location", (), ("location",)), ("ms-settings:privacy-webcam", "Camera", (), ("camera", "webcam")), ("ms-settings:privacy-microphone", "Microphone", (), ("microphone", "mic")),
    ("windowsdefender:", "Windows Security", ("windows security", "windows defender", "defender"), ()), ("windowsdefender://network", "Firewall & network protection", ("windows firewall",), ("firewall",)),
)

#: What stays with the owner, by name and by what it starts.
_OWNERS_OWN = re.compile(r"(?i)\b(?:command\s+prompt|cmd|power\s*shell|terminal|registry\s+editor|regedit|git\s+(?:bash|cmd)|wsl|ubuntu|debian|bash|cygwin|msys2?|administrative\s+tools|windows\s+tools|task\s+scheduler|"
                         r"computer\s+management|disk\s+management|group\s+policy|security\s+policy|system\s+configuration|component\s+services|odbc|memory\s+diagnostic|recovery\s+drive|uninstall\w*|remove\s+\w+)\b|^(?:run|services|idle\b.*|python\s*\d.*)$")
_STARTS_COMMANDS = re.compile(r"(?i)\\(?:cmd|powershell|pwsh|wsl|bash|sh|mintty|regedit|mmc|python|pythonw|node|msiexec|unins\w*)\.exe$|\.msc$|\.(?:bat|cmd|ps1|vbs|js|reg)$|WindowsTerminal|^https?:")
#: Entries of the Start menu that come with a program and aren't the program.
_COMPANION = re.compile(r"(?i)\b(?:documentation|manuals?|read\s*me|release\s+notes|website|web\s+site|home\s*page|help|license|faqs?|reset\s+preferences|skinned|report\s+a\s+bug|support\s+center|what'?s\s+new)\b")

_BROWSERS = {"chrome": ("Chrome", "chrome.exe"), "edge": ("Edge", "msedge.exe"), "firefox": ("Firefox", "firefox.exe"), "brave": ("Brave", "brave.exe"), "opera": ("Opera", "opera.exe")}
_LEAD = r"^(?:(?:hey|hi|ok(?:ay)?)\s+)?(?:hayat[,!]?\s+)?(?:(?:please|now|and|then)[,\s]+)*(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?"
_OPEN = r"(?:open(?:\s+up)?|launch|bring\s+up|pull\s+up)"
_GO = r"(?:go\s+to|take\s+me\s+to|switch\s+to|jump\s+to|visit)"
_START = r"(?:start(?:\s+up)?|fire\s+up|run)"
_END = r"(?:[\s,]+(?:please|for\s+me|now|again|thanks|thank\s+you|in\s+windows|on\s+(?:this|my|the)\s+(?:computer|pc|laptop|machine)))*[\s.!?]*$"
_IN = r"\s+(?:in|with|using|on)\s+(?:(?:my|the|a|your)\s+)?(?:(?:own|web|internet|default|normal|usual|google|microsoft|mozilla)\s+)*(?P<browser>browser|chrome|edge|firefox|brave|opera)"
_ADDRESS = (r"(?P<url>(?:https?://)?(?:[^\s/@\"'<>]{1,80}@)?(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?!(?:txt|csv|tsv|json|pdf|docx?|xlsx?|pptx?|png|jpe?g|gif|log|ini|cfg|ya?ml|toml|py|md|wav|mp3|mp4|zip|exe|psd)\b)[a-z]{2,24}(?::\d{2,5})?(?:[/?#][^\s\"'<>]*)?)")
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1}


class NotOpened(LookupError):
    """Nothing was opened. The message says why, in a sentence for the owner."""

    for_owner = True


@dataclass(frozen=True, slots=True)
class Program:
    name: str
    start: str                                                                  # its address in the Start menu


def _plain(text: Any) -> str:
    return " ".join(re.findall(r"[^\W_]+|\+{1,2}|#", re.sub(r"['’]", "", str(text).casefold().replace("&", " and "))))


# ----------------------------------------------------------------- the owner's words
def setting_page(name: str) -> tuple[str, str] | None:
    """(address, what it is called) of a page of Windows' settings, or None."""
    plain = _plain(name)
    bare = re.sub(r"^(?:windows|system|pc|computer)\s+|\s+(?:settings?|options|preferences|page)$", "", plain)
    bare = re.sub(r"\s+(?:settings?|options|preferences)$", "", bare)
    told = bool(re.search(r"\b(?:settings?|options|preferences)\b", plain))
    for address, label, clear, others in SETTINGS:
        if plain in clear or told and (bare in clear or bare in others):
            return address, label
    return None


def site_address(name: str) -> str:
    """The true address of a site people call by its name, "" when it isn't one of the names HAYAT is sure of."""
    from app.known_names import KNOWN

    plain = re.sub(r"\s+(?:web\s*site|site|home\s*page|web\s*page|page|online)$", "", re.sub(r"^the\s+", "", " ".join(str(name).casefold().split())))
    if plain in SITES:
        return SITES[plain]
    squeezed = re.sub(r"[^a-z0-9]", "", plain)
    for known in KNOWN:
        if len(squeezed) > 2 and squeezed in {known.key, re.sub(r"[^a-z0-9]", "", known.name.lower())} and re.sub(r"[^a-z0-9]", "", known.key)[:6] in re.sub(r"[^a-z0-9]", "", known.own):
            return f"https://{known.own}/"
    return ""


def _with_scheme(address: str) -> str:
    address = address.rstrip(".,;:!?)")
    return address if re.match(r"(?i)https?://", address) else "https://" + address


def _shown_links(session: Any) -> list[str]:
    """The addresses HAYAT showed last, in their order."""
    from app.research.linked_pages import addresses

    shown = addresses(str(getattr(session, "last_response", "") or ""))
    return list(dict.fromkeys(shown))


def open_request(text: str, session: Any = None) -> dict[str, Any] | None:
    """What "open …" asks for, when it certainly means a site, a page of Windows' settings or one of HAYAT's own windows; else None."""
    said = " ".join(str(text or "").split())
    if not 5 <= len(said) <= 400:
        return None
    if again := _again(said, session):
        return again
    if (match := re.match(_LEAD + rf"run\s+(?:the\s+)?(?P<name>[\w+#. -]{{2,40}}?)(?:\s+(?:app|application|program))?{_END}", said, re.I)) and installed(match["name"]):
        return {"tool": "open_by_name", "arguments": {"name": match["name"]}}                             # "run the tests" names no program
    if match := re.match(_LEAD + rf"(?:{_OPEN}|{_GO})\s+(?:(?:the\s+)?(?:web\s*site|site|web\s*page|page|link)\s+)?{_ADDRESS}(?:{_IN})?{_END}", said, re.I):
        if not match["browser"] and (urlsplit(_with_scheme(match["url"])).hostname or "").endswith(".onion"):   # read here, through Tor (app/research/linked_pages.py)
            return None
        return {"tool": "open_website", "arguments": {"url": _with_scheme(match["url"]), **_named_browser(match["browser"])}}
    if match := re.match(_LEAD + rf"(?:{_OPEN}|go\s+to)\s+(?:the\s+)?(?P<site>[\w+ .-]{{1,30}}?)\s+and\s+(?:search|look)\s+(?:for\s+|up\s+)?(?P<words>.{{2,200}}?)(?:{_IN})?{_END}", said, re.I):
        if (site := SEARCHES.get(_site_key(match["site"]))):
            return {"tool": "open_website", "arguments": {"url": site.format(quote_plus(match["words"].strip("\"'“” "))), **_named_browser(match["browser"])}}
    # Without the word browser a named video plays in the chat (app/video_workflow.py).
    if match := re.match(_LEAD + rf"(?:play|put\s+on)\s+(?P<words>.{{2,120}}?)\s+on\s+youtube{_IN}{_END}", said, re.I):
        return {"tool": "open_website", "arguments": {"url": SEARCHES["youtube"].format(quote_plus(match["words"].strip("\"'“” "))), **_named_browser(match["browser"])}}
    if place := place_on_map(said):
        return {"tool": "open_by_name", "arguments": {"name": "Global intelligence", "place": place}}
    if match := re.match(_LEAD + rf"(?:{_OPEN}|{_GO})\s+(?:the\s+|my\s+)?(?P<site>[\w+&' .-]{{1,40}}?)(?P<kind>\s+(?:web\s*site|site|home\s*page|web\s*page))?(?:{_IN})?{_END}", said, re.I):
        if (match["kind"] or match["browser"]) and (address := site_address(match["site"])):
            return {"tool": "open_website", "arguments": {"url": address, **_named_browser(match["browser"])}}
    return _place_request(said)


#: HAYAT's own globe or map, not Google Maps or a picture of a map.
_MAP = r"(?:the|a|your|my|hayat['’]?s)\s+(?:own\s+)?(?:(?:3d|world|interactive)\s+)*(?:map|globe|atlas)"
_TO_A_PLACE = re.compile(
    _LEAD + rf"(?:(?:show(?:\s+me)?|let\s+me\s+see|find|locate|display|{_GO}|fly(?:\s+me)?\s+to|turn\s+to|zoom(?:\s+in)?\s+(?:to|on)|(?:show\s+me\s+)?where(?:['’]?s|\s+(?:is|are))?)\s+(?:me\s+)?"
    rf"(?P<place>[^?!,;:\"“”]{{2,60}}?(?:,\s*[^?!,;:\"“”]{{2,40}}?)?)(?:\s+(?:is|are))?\s+(?:on|in)\s+{_MAP}"
    rf"|(?:{_OPEN}|show(?:\s+me)?|turn|move|point|zoom|center|centre)\s+{_MAP}\s+(?:at|to|over|in\s+on|on|around)\s+(?P<place2>[^?!;:\"“”]{{2,60}}?)){_END}", re.I)
#: What stands on a map and is no place: HAYAT's layers, the owner's own things, figures of countries.
_NO_PLACE = re.compile(r"(?i)^(?:my|our|your|his|her|their|all|every|any|some|which|what|where|how|this|that|these|those|it|them|here|there|me|us|everything|nearby|near\b.*|"
                       r".*\b(?:earthquakes?|quakes?|flights?|planes?|aircraft|ships?|vessels?|boats?|cameras?|webcams?|satellites?|storms?|hurricanes?|cyclones?|fires?|wildfires?|volcano(?:es)?|floods?|weather|forecast|clouds?|rain|wind|temperatures?|traffic|"
                       r"roads?|routes?|trains?|borders?|countries|cities|towns|places|hospitals?|schools?|restaurants?|hotels?|shops?|airports|ports|news|events?|wars?|conflicts?|population|gdp|people|rates?|index|expectancy|aurora|iss|space\s+station|"
                       r"moon|sun|stars?|time\s*zones?|layers?|trip|journey|photos?|pictures?))$")


def place_on_map(text: str) -> str:
    """The place of "show me Nairobi on the map", "where is Peru on the globe?" or "open the map at Lisbon"; "" for anything else.

    A name written like one, or a country or town HAYAT knows: "hotels in Rome" and "the treasure" are neither."""
    from app.country_figures import place_named
    from app.intelligence.gazetteer import CITIES

    match = _TO_A_PLACE.match(" ".join(str(text or "").split()))
    place = re.sub(r"(?i)^where(?:['’]?s|\s+(?:is|are))?\s+", "", (match["place"] or match["place2"]).strip(" '’.")) if match else ""
    place = re.sub(r"(?i)^(?:the\s+)?(?:(?:country|city|town|village|island|state)\s+(?:of\s+)?)", "", place)
    if len(place) < 2 or re.search(r"\d", place) or _NO_PLACE.match(place) or re.search(r"(?i)\s(?:and|or|vs|versus|to|from|with|by|per)\s", place) or (known := place_named(place)).startswith("group:"):
        return ""
    return place if known or re.sub(r"(?i)^the\s+", "", place)[0].isupper() or place.casefold().split(",")[0].strip() in CITIES else ""


def _site_key(name: str) -> str:
    return re.sub(r"^the\s+|\s+(?:web\s*site|site|page)$", "", " ".join(name.casefold().split()))


def _named_browser(name: str | None) -> dict[str, str]:
    return {"browser": name.lower()} if name and name.lower() != "browser" else {}


#: "Show me ..." asks for a thing far more often than for a window: only a window named as one, and names nothing else has.
_SHOWN_WINDOW = r"show(?:\s+me)?(?=.*\b(?:window|studio)\b|\s+(?:(?:your|hayat['’]?s)\s+brain(?:\s+(?:in\s+)?[35]d)?|(?:the\s+|your\s+)?(?:[35]d\s+brain|brain\s+(?:in\s+)?[35]d)"\
                r"|(?:the\s+|your\s+)?(?:3d\s+(?:globe|earth)|trade\s+cent(?:er|re)|world\s+atlas|learning\s+atlas|knowledge\s+library|command\s+cent(?:er|re)))\s*(?:please\s*)?[.!?]*$)"


def _place_request(said: str) -> dict[str, Any] | None:
    from app import gui_places

    match = re.match(_LEAD + rf"(?:{_OPEN}|{_GO}|{_SHOWN_WINDOW})\s+(?:up\s+)?(?:(?:the|my|your|hayat['’]?s)\s+)*(?P<name>.{{2,60}}?){_END}", said, re.I)
    if match is None:
        return None
    name = match["name"].strip("\"'“” ")
    yours = bool(re.search(r"(?i)\b(?:your|hayat['’]?s?)\s+(?:own\s+)?settings\b", said))                # HAYAT's own settings, not Windows'
    if yours or gui_places.named(name) or setting_page(name):
        return {"tool": "open_by_name", "arguments": {"name": "HAYAT settings" if yours else name}}
    from app.intent.router import IntentRouter

    if site_address(name) and not IntentRouter.application_in(said) and re.match(_LEAD + _OPEN, said, re.I):
        return {"tool": "open_by_name", "arguments": {"name": name}, "site": True}
    return None


#: "Open it in my browser", "open the second link", "open that page in Chrome".
_SHOWN = re.compile(_LEAD + rf"(?:{_OPEN}|show(?:\s+me)?|load)\s+(?:(?P<it>it|this|that)|(?:the|that|this)\s+(?:(?P<which>first|second|third|fourth|fifth|last)\s+)?(?P<what>page|link|site|web\s*site|article|result|source)(?:\s+(?P<number>[1-9]))?|"
                    r"(?:page|link|site|article|result|source)\s+(?:number\s+|no\.?\s*|#\s*)?(?P<number2>[1-9]))"
                    rf"(?P<in>{_IN})?{_END}", re.I)


def nothing_shown(text: str) -> str:
    """What to say to "open the second link" when no link was shown, or "" for any other message. Asked after every other reading."""
    match = _SHOWN.match(" ".join(str(text or "").split()))
    if match is None or not (match["in"] or match["which"] or match["number"] or match["number2"] or (match["what"] or "").lower() in {"link", "result", "source"}):
        return ""
    return "Which page? I haven't shown you a link in this conversation yet. Name the site, for example “open bbc.com in my browser”, or ask me to look something up first."


def _again(said: str, session: Any) -> dict[str, Any] | None:
    """"Open it anyway", "the second one", "open it in my browser", "open the second link in Chrome": about what was just said or shown."""
    pending = getattr(session, "pending_open", None) or {}
    fresh = pending and time.time() - float(pending.get("at") or 0) < 600
    if fresh and pending.get("url") and re.match(_LEAD + r"(?:(?:yes|yeah)[,\s]+)?(?:open\s+(?:it|that|the\s+(?:link|page|site))(?:\s+anyway)?|open\s+anyway|anyway)" + _END, said, re.I):
        return {"tool": "open_website", "arguments": {"url": pending["url"], "anyway": True}}
    if fresh and (names := pending.get("choices")):
        if match := re.match(_LEAD + r"(?:open\s+)?(?:the\s+)?(?P<which>first|second|third|fourth|fifth|last|[1-9])(?:\s+one)?" + _END, said, re.I):
            number = _ORDINALS.get(match["which"].lower()) or int(match["which"])
            if number <= len(names):
                return {"tool": "open_by_name", "arguments": {"name": names[number - 1 if number > 0 else -1], "exact": True}}
        if chosen := next((name for name in names if _plain(name) == _plain(re.sub(r"(?i)^(?:open|the|please)\s+", "", said))), ""):
            return {"tool": "open_by_name", "arguments": {"name": chosen, "exact": True}}
    match = _SHOWN.match(said)
    if match is None or match["it"] and not match["in"]:                                                  # "open it" can be a file as well
        return None
    links = _shown_links(session)
    page = str((getattr(session, "last_page", None) or {}).get("url") or "")
    number = _ORDINALS.get((match["which"] or "").lower()) or int(match["number"] or match["number2"] or 0)
    if number and abs(number) <= len(links):
        url = links[number - 1 if number > 0 else -1]
    else:
        url = page or str((getattr(session, "last_link", None) or {}).get("link") or "") or (links[0] if links else "")
    return {"tool": "open_website", "arguments": {"url": _with_scheme(url), **_named_browser(match["browser"])}} if url else None


def program_request(text: str) -> dict[str, Any] | None:
    """"Open Steam", "start Blender", "open VLC and play the film": a program by name. The last reading, after every other route."""
    said = " ".join(str(text or "").split())
    match = re.match(_LEAD + rf"(?:{_OPEN}|{_START})\s+(?:(?:the|my)\s+)?(?P<name>.+?)(?:\s+(?:app|application|program))?(?:\s*(?:,|;|\s(?:and|then)\b)\s*(?:then\s+)?(?P<then>.+?))?{_END}", said, re.I)
    if match is None:
        return None
    name = match["name"].strip("\"'“” ")
    if not name or len(name.split()) > 5 or re.match(r"(?i)(?:an?|it|that|this|them|one|some|source|up|with|to|for|by|from|new|another|first|second|third|fourth|fifth|last)\b", name) \
            or re.search(r"(?i)\b(?:links?|results?|pages?|articles?|tabs?|files?|folders?|documents?|doors?|windows?|account)$", name):
        return None
    return {"tool": "open_by_name", "arguments": {"name": name, **({"then": match["then"]} if match["then"] else {})}}


# ------------------------------------------------------------------ the Start menu
_PROGRAMS: tuple[float, list[Program]] = (0.0, [])


def start_menu() -> list[Program]:
    """The programs in this computer's Start menu, read again after five minutes so that a new one is found."""
    global _PROGRAMS
    if os.name != "nt":
        return []
    if _PROGRAMS[1] and time.monotonic() - _PROGRAMS[0] < 300:
        return _PROGRAMS[1]
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        items = win32com.client.Dispatch("Shell.Application").NameSpace("shell:AppsFolder").Items()
        found = [Program(str(item.Name).strip(), str(item.Path)) for item in items]
    except Exception:
        log_swallowed(_log, "reading the Start menu")
        found = []
    finally:
        pythoncom.CoUninitialize()
    _PROGRAMS = (time.monotonic(), found)
    return found


def fitting(name: str, programs: Iterable[Program]) -> list[Program]:
    """The programs a name means: the one of exactly that name, else those whose name holds its words, those that begin with it first."""
    from app.windows.programs import matches

    wanted, listed = _plain(name), [program for program in programs if program.name and not re.match(r"(?i)https?:", program.start)]
    tight = wanted.replace(" ", "")
    exact = [program for program in listed if _plain(program.name).replace(" ", "") == tight]
    if exact:
        return exact[:1]
    found = [program for program in listed if matches(program.name, name) and not _COMPANION.search(program.name)]
    first = [program for program in found if _plain(program.name).startswith(wanted)]
    unique = {_plain(program.name): program for program in sorted(first or found, key=lambda program: (len(program.name), program.name.casefold()))}
    return list(unique.values())


def installed(name: str) -> bool:
    """Whether the Start menu has a program of exactly this name."""
    tight = _plain(name).replace(" ", "")
    return any(_plain(program.name).replace(" ", "") == tight for program in start_menu())


def owners_own(program: Program) -> bool:
    return bool(_OWNERS_OWN.search(program.name) or _STARTS_COMMANDS.search(program.start))


def _start_program(where: str) -> None:
    """A program of the Start menu, as a click there starts it."""
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{where}"], close_fds=True)


def _open_settings(where: str) -> None:
    os.startfile(where)                                                        # noqa: S606 - a page of Windows from the list above, never the owner's text


def _start_browser(program: str, address: str) -> None:
    subprocess.Popen([program, address], close_fds=True)


class Opener:
    def __init__(self, *, said: Callable[[], str], session: Callable[[], Any] = lambda: None, gui: Callable[[], Any] = lambda: None, through_tor: Callable[[], Any] | None = None, masked: Callable[[str], Any] | None = None,
                 programs: Callable[[], list[Program]] = start_menu, start: Callable[[str], Any] | None = None, address: Callable[[str], Any] | None = None,
                 browse: Callable[[str, str], Any] | None = None, windows: Callable[[], list[tuple[int, str, int]]] | None = None, wait: float = 8.0) -> None:
        from app.windows.top_windows import top_level_windows

        self.said, self.session, self.gui, self.through_tor, self.masked = said, session, gui, through_tor or (lambda: None), masked
        self.programs, self.windows, self.wait = programs, windows or top_level_windows, wait
        self.start = start or (lambda where: _start_program(where))
        self.address = address or (lambda where: _open_settings(where))
        self.browse = browse or self._browse
        #: Where a town, an island or a landmark lies: name -> {"name", "region", "country", "latitude", "longitude"} or None.
        self.find_place: Callable[[str], dict[str, Any] | None] = lambda _name: None

    # ---------------------------------------------------------------- by name
    def open(self, name: str, then: str = "", exact: bool = False, place: str = "") -> dict[str, Any]:
        """Open one of HAYAT's windows, a page of Windows' settings, a program or a site by its name; with ``place``, HAYAT's globe there."""
        from app import gui_places

        if place.strip():
            return self._globe_at(" ".join(place.split())[:80].strip("\"'“” "))
        wanted = " ".join(str(name or "").split())[:80].strip("\"'“” ")
        rest = {"then": " ".join(then.split())[:200]} if then.strip() else {}
        if not self._named(wanted):
            raise NotOpened(f"You didn't ask for “{wanted}”, so I haven't opened it.")
        if not exact:
            if own := gui_places.named(wanted):
                return {**self._own_window(*own), **rest}
            if page := setting_page(wanted):
                self.address(page[0])
                return {"opened": True, "kind": "settings", "name": page[1], **rest}
        site = "" if exact else site_address(wanted)
        found = [program for program in fitting(wanted, self.programs()) if not site or _plain(program.name) == _plain(wanted)]   # "Google" is the site, not Google Chrome
        allowed = [program for program in found if not owners_own(program)]
        if found and not allowed or not found and _OWNERS_OWN.search(wanted):
            raise NotOpened(f"I leave {found[0].name if found else wanted} to you: what is typed there takes effect at once and can change Windows itself. You find it in the Start menu.")
        if len(allowed) > 1:
            offered = allowed[:6]
            raise NotOpened(f"{len(allowed)} programs fit “{wanted}”: " + "; ".join(f"{position}. {program.name}" for position, program in enumerate(offered, 1)))
        if allowed:
            return {**self._start(allowed[0]), **rest}
        if site:
            return {**self.website(site), "name": wanted, **rest}
        raise NotOpened(f"I find no program called “{wanted}” on this computer." + self._suggestion(wanted))

    def _named(self, name: str) -> bool:
        """Whether the owner's last message names it, or it is one of the choices just offered."""
        pending = getattr(self.session(), "pending_open", None) or {}
        if name in (pending.get("choices") or ()) or name == "HAYAT settings":
            return True
        said = _plain(self.said()).replace(" ", "")
        return any(word in said for word in _plain(name).split() if len(word) > 1 or len(_plain(name)) == 1)

    def _suggestion(self, name: str) -> str:
        import difflib

        names = {_plain(program.name): program.name for program in self.programs() if not owners_own(program)}
        close = difflib.get_close_matches(_plain(name), names, n=2, cutoff=.72)
        return f" Did you mean {' or '.join(names[key] for key in close)}?" if close else f" If it is a program you want, “install {name}” looks it up and asks before anything is installed."

    def _globe_at(self, wanted: str) -> dict[str, Any]:
        """HAYAT's globe turned to a country or a town the owner named."""
        from app import gui_places
        from app.country_figures import place_named, said_place

        if not self._named(wanted):
            raise NotOpened(f"You didn't ask for “{wanted}”, so I haven't opened it.")
        code = place_named(wanted)
        found: dict[str, Any] | None = {"code": code, "name": said_place(code)} if code and not code.startswith("group:") else None
        if found is None or not gui_places.on_the_globe(code):               # Malta and Singapore are too small for an outline: a pin
            try:
                spot = self.find_place(wanted)
            except Exception as exc:
                log_swallowed(_log, "looking up a place for the globe")
                raise NotOpened(f"I couldn't look up where {wanted} is: the place search didn't answer.") from exc
            if not spot or spot.get("latitude") is None or spot.get("longitude") is None:
                raise NotOpened(f"I find no country or town called “{wanted}”.")
            region = str(spot.get("region") or "") if spot.get("region") != spot.get("name") else ""
            found = {"name": found["name"] if found else str(spot["name"]), "region": "" if found else region, "country": "" if found or spot.get("country") == spot.get("name") else str(spot.get("country") or ""),
                     "latitude": float(spot["latitude"]), "longitude": float(spot["longitude"])}
        shown = {"kind": "window", "name": "Studios → Global intelligence", "page": "", "place": ", ".join(str(found[key]) for key in ("name", "country") if found.get(key))}
        gui = self.gui()
        if gui is None or getattr(gui, "_closed", False):
            return {"opened": False, **shown}
        return {**self._on_the_window(gui, gui_places.open_globe_at, found), **shown}

    def _own_window(self, method: str, page: str, label: str) -> dict[str, Any]:
        from app import gui_places

        gui = self.gui()
        shown = {"kind": "window", "name": label, "page": page}
        if gui is None or getattr(gui, "_closed", False):
            return {"opened": False, **shown}
        return {**self._on_the_window(gui, gui_places.open_own, method, page), **shown}

    def _on_the_window(self, gui: Any, work: Callable[..., Any], *arguments: Any) -> dict[str, Any]:
        """Do it on the window's own thread and wait for it: "Opened Studios → Business" was said of a window that failed to open (2026-12-24)."""
        done, wrong = threading.Event(), []

        def act() -> None:
            try:
                work(gui, *arguments)
            except Exception as exc:
                wrong.append(" ".join(str(exc).split())[:160] or type(exc).__name__)
                raise                                                           # the window records it, as it does any failure of its own
            finally:
                done.set()

        act.__name__ = work.__name__
        gui._post(act)
        if not done.wait(self.wait):
            return {"opened": True, "drawing": True}
        return {"opened": False, "failed": wrong[0]} if wrong else {"opened": True}

    def _start(self, program: Program) -> dict[str, Any]:
        """Start it and wait for its window, so that "opened" is only said of something that is there."""
        before = {handle for handle, _title, _process in self.windows()}
        self.start(program.start)
        deadline, seen = time.monotonic() + self.wait, False
        words = [word for word in _plain(program.name).split() if len(word) > 2] or _plain(program.name).split()
        while not seen and time.monotonic() < deadline:
            time.sleep(min(.25, self.wait / 4 or .01))
            seen = any(handle not in before and (any(word in _plain(title) for word in words) or self._belongs(process, program)) for handle, title, process in self.windows())
        already = not seen and any(all(word in _plain(title) for word in words) for _handle, title, _process in self.windows()[:1])
        return {"opened": True, "kind": "program", "name": program.name, "window_seen": seen, "was_open": already}

    @staticmethod
    def _belongs(process: int, program: Program) -> bool:
        """Whether a window whose title says nothing of the program ("report.pdf") is the program's, by the name of its process."""
        import psutil

        try:
            stem = re.sub(r"(?i)\.exe$", "", psutil.Process(process).name()).casefold()
        except (psutil.Error, ValueError, OSError):
            return False
        return len(stem) > 2 and (re.search(rf"(?i)[\\]{re.escape(stem)}\.exe\b", program.start) is not None or stem in _plain(program.name).replace(" ", ""))

    # -------------------------------------------------------------- a web address
    def website(self, url: str, browser: str = "", anyway: bool = False) -> dict[str, Any]:
        """Open an address in the owner's own browser."""
        from app.link_check import read_address

        address = _with_scheme(" ".join(str(url or "").split()))
        seen = read_address(address)
        if not self._address_named(address, seen["host"]):
            raise NotOpened(f"You didn't ask for {seen['host']}, so I haven't opened it.")
        grave = [sign["text"] for sign in seen["signs"] if sign["weight"] >= 2]
        if grave and not anyway:
            raise NotOpened(f"I haven't opened {address} yet. {' '.join(grave)} Say “open it anyway” if you still want it.")
        wanted = str(browser or "").strip().lower()
        onion = str(seen["host"]).endswith(".onion")                                   # an ordinary browser would only tell the internet provider its name
        if (onion or self.through_tor() is not None) and self.masked is not None:
            shown = self.masked(address)
            if isinstance(shown, dict) and shown.get("opened") is False:
                raise NotOpened(f"I haven't opened {address}: {shown.get('reason') or 'the browser that goes through Tor did not start.'}")
            return {"opened": True, "kind": "site", "url": address, "browser": "a browser window that goes through Tor"}
        if onion:
            raise NotOpened("I haven't opened it: an onion address opens only through Tor, and your usual browser would only tell your internet provider its name. Say “read” and the address: I read it here, through Tor.")
        return {"opened": True, "kind": "site", "url": address, "browser": self.browse(address, wanted) or "your browser"}

    def _address_named(self, address: str, host: str) -> bool:
        from app.known_names import KNOWN

        session = self.session()
        told = " ".join(str(part or "") for part in (self.said(), getattr(session, "last_response", ""), (getattr(session, "last_page", None) or {}).get("url"), (getattr(session, "last_link", None) or {}).get("link"),
                                                     (getattr(session, "pending_open", None) or {}).get("url"))).casefold()
        fixed = {urlsplit(site).hostname for site in (*SITES.values(), *SEARCHES.values())} | {known.own for known in KNOWN}
        return host.removeprefix("www.") in told or host in fixed and (address in SITES.values() or not urlsplit(address).query or any(address.startswith(form.split("{}")[0]) for form in SEARCHES.values()))

    @staticmethod
    def _browse(address: str, browser: str) -> str:
        if browser in _BROWSERS:
            from app.location_privacy import _registered_program

            label, program = _BROWSERS[browser]
            if not (path := _registered_program(program)):
                raise NotOpened(f"{label} isn't installed on this computer. Without its name I use your usual browser.")
            _start_browser(path, address)
            return label
        import webbrowser

        if not webbrowser.open(address):
            raise NotOpened("Windows couldn't start your usual browser.")
        return "your browser"


# ----------------------------------------------------------------------- what is said
def _last(history: Iterable[dict[str, Any]] | None) -> dict[str, Any] | None:
    return next((event for event in reversed(list(history or [])) if event.get("tool") in TOOL_NAMES), None)


def offered(event: dict[str, Any]) -> dict[str, Any]:
    """What the next message may answer: the programs offered, or the address that was held back."""
    error = str((event.get("result") or {}).get("error") or "")
    if match := re.search(r"\d+ programs fit “.+?”: (.+)$", error):
        return {"choices": [re.sub(r"^\d+\. ", "", part) for part in re.split(r"; (?=\d+\. )", match[1])], "at": time.time()}
    if match := re.search(r"I haven't opened (\S+) yet\.", error):
        return {"url": match[1], "at": time.time()}
    return {}


def report(history: Iterable[dict[str, Any]] | None) -> str:
    """What was opened, or why not; "" for anything else."""
    event = _last(history)
    if event is None:
        return _not_installed(history)
    result = event.get("result") or {}
    value = result.get("output") if isinstance(result.get("output"), dict) else {}
    if not result.get("success"):
        error = re.sub(r"^\w+: ", "", str(result.get("error") or ""))
        if (event.get("arguments") or {}).get("place") and error.startswith("I find no country"):
            return error + " Is it spelled the way it stands on a map? A country beside it helps too: “show me Tripoli, Lebanon on the map”."
        if match := re.search(r"(\d+) programs fit “(.+?)”: (.+)$", error):
            return f"{match[1]} programs fit “{match[2]}”:\n\n" + "\n".join(re.split(r"; (?=\d+\. )", match[3])) + "\n\nWhich one? Say its name or “the second one”."
        return error if re.match(r"(?:I |You didn't|Windows |\w+ isn't installed)", error) else ""
    name = value.get("name") or ""
    if value.get("kind") == "window":
        where = f"{name}{' → ' + value['page'] if value.get('page') else ''}"
        if value.get("failed"):
            return f"{where} didn't open: it failed while it was being built ({value['failed']}). That is a fault of mine and not of yours; the details are in my log."
        said = f"Opening {where}; it is still being drawn." if value.get("drawing") else f"Opened {where}." if value.get("opened") else f"That is one of my own windows, and they aren't open at the moment. Start HAYAT's window, then it is at {where}."
        if value.get("place") and value.get("opened"):
            said = f"Here is {value['place']} on the globe ({where}). Drag to turn it, use the wheel to go nearer, and press G for the flat map."
    elif value.get("kind") == "settings":
        said = f"Opened {name}." if name.startswith("Windows") else f"Opened Windows' settings at {name}."
    elif value.get("kind") == "site":
        said = f"Opened {value['url']} in {value['browser']}."
    elif value.get("window_seen"):
        said = f"Opened {name}."
    elif value.get("was_open"):
        said = f"{name} was open already; it is in front now."
    else:
        said = f"I started {name}. I haven't seen its window yet; some programs take a while."
    if then := value.get("then"):
        said += f" I only opened it: “{then}” isn't done."
        if message := re.match(r"(?i)(?:send|message|text|write\s+to|tell|dm)\s+(?!me\b|it\b|them\b|that\b|this\b|the\b|an?\b|my\b)(?P<who>[\w'-]+)", then):
            said += f" I can write to someone through WhatsApp, Telegram or e-mail, for example “send {message['who']} a message on WhatsApp”."
        else:
            said += f" Tell me what to press there, for example “click Play in {name or 'it'}”."
    return said


def _not_installed(history: Iterable[dict[str, Any]] | None) -> str:
    """One of the programs HAYAT controls closely that isn't on this computer."""
    for event in reversed(list(history or [])):
        if event.get("tool") == "launch_application" and (match := re.search(r"not installed or discoverable: ([\w ]+)$", str((event.get("result") or {}).get("error") or ""))):
            name = match[1].replace("_", " ")
            shown = {"vscode": "VS Code", "whatsapp": "WhatsApp", "onenote": "OneNote", "powerpoint": "PowerPoint"}.get(name.lower(), name.title())
            return f"{shown} isn't installed on this computer." + (f" “Open {shown} in my browser” opens its site." if site_address(name) else f" “Install {shown}” looks it up and asks before anything is installed.")
    return ""


def direct_plan(intent: Any, names: Any) -> list[dict[str, Any]] | None:
    asked = (getattr(intent, "entities", None) or {}).get("open_named")
    if not asked or asked["tool"] not in set(names):
        return None
    return [{"description": "Open what the owner named.", "tool": asked["tool"], "arguments": asked["arguments"], "expected": {"type": "tool_success"}, "max_retries": 0}]


def register_open_by_name_tools(registry: Any, opener: Opener) -> Opener:
    registry.register("open_by_name", "Open something on this computer by the name the owner gave: a program from the Start menu (Steam, VLC, Paint), a page of Windows' settings (Bluetooth settings, Windows Update), one of HAYAT's own windows "
                      "(Trade Center, Jobs, Mind) or a well-known site (YouTube, Gmail). Only names from the owner's own message. Reports whether the window appeared; when several programs fit, it says which. "
                      "With 'place' it opens HAYAT's globe turned to that country or town.",
                      {"type": "object", "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 80}, "then": {"type": "string", "maxLength": 200}, "exact": {"type": "boolean"}, "place": {"type": "string", "maxLength": 80}},
                       "required": ["name"], "additionalProperties": False},
                      "low", "application_launch", opener.open)
    registry.register("open_website", "Open a web address in the owner's own browser (or in Chrome, Edge, Firefox, Brave or Opera when named), for the owner to use. Only an address the owner wrote or was just shown. A look-alike or otherwise "
                      "suspicious address is held back and the reason is said. To read a page instead, use page_read.",
                      {"type": "object", "properties": {"url": {"type": "string", "minLength": 4, "maxLength": 2000}, "browser": {"type": "string", "enum": ["", *_BROWSERS]}, "anyway": {"type": "boolean"}}, "required": ["url"], "additionalProperties": False},
                      "low", "application_launch", opener.website)
    return opener
