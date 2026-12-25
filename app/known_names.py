"""Names that false links and messages borrow most, with the web addresses that are really theirs.

Used by the link and message checks (app/link_check.py, app/message_check.py): "paypa1.com" and "paypal.com.verify.top" are told
apart from paypal.com here. scripts/check_known_names.py opens each of them (2026-12-22: 248 addresses, 193 called themselves so on
their own page; the others refuse automated readers or have no front page). A name that is not in the list is never called false
because of that. Some names share an address (HMRC, the DVLA and GOV.UK): use ``owner_of`` for "whose is it" and ``belongs`` for "is it theirs".
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Known:
    name: str                                    # as people say it
    domains: tuple[str, ...]                     # the registrable names that are theirs, the main one first
    words: tuple[str, ...] = ()                  # what a message calls it, besides the name
    everywhere: bool = False                     # the same word under every country's ending is theirs too (google.ae, amazon.in)
    label: str = ""                              # what stands in a web address, when it is not the name without its spaces

    @property
    def own(self) -> str:
        """Its main address, as people type it."""
        return self.domains[0]

    @property
    def key(self) -> str:
        return self.label or "".join(char for char in self.name.lower() if char.isalnum())


def _k(name: str, domains: str, words: str = "", everywhere: bool = False, label: str = "") -> Known:
    return Known(name, tuple(domains.split()), tuple(part.strip() for part in words.split(",") if part.strip()), everywhere, label)


KNOWN: tuple[Known, ...] = (
    # money
    _k("PayPal", "paypal.com paypal.me paypalobjects.com paypal-community.com paypal.co.uk"), _k("Visa", "visa.com visa.co.uk visaeurope.com"), _k("Mastercard", "mastercard.com mastercard.co.uk mastercard.us"),
    _k("American Express", "americanexpress.com", "amex", label="americanexpress"), _k("Revolut", "revolut.com revolut.me"), _k("Monzo", "monzo.com monzo.me"),
    _k("Wise", "wise.com transferwise.com"), _k("Klarna", "klarna.com"), _k("Stripe", "stripe.com"), _k("Western Union", "westernunion.com"), _k("MoneyGram", "moneygram.com"),
    _k("Barclays", "barclays.co.uk barclays.com barclaycard.co.uk barclays"), _k("HSBC", "hsbc.co.uk hsbc.com hsbc.ae hsbc.co.in"), _k("Lloyds Bank", "lloydsbank.com lloydsbank.co.uk lloydsbankinggroup.com", "lloyds", label="lloydsbank"),
    _k("NatWest", "natwest.com natwestgroup.com"), _k("Santander", "santander.co.uk santander.com santander.es"), _k("Halifax", "halifax.co.uk halifax-online.co.uk"),
    _k("Nationwide", "nationwide.co.uk nationwide.com"), _k("TSB", "tsb.co.uk"), _k("Starling Bank", "starlingbank.com", "starling", label="starlingbank"),
    _k("Chase", "chase.com chase.co.uk jpmorganchase.com"), _k("Bank of America", "bankofamerica.com bofa.com"), _k("Wells Fargo", "wellsfargo.com"), _k("Citibank", "citi.com citibank.com citibank.ae", "citi", label="citibank"),
    _k("Capital One", "capitalone.com capitalone.co.uk"), _k("Emirates NBD", "emiratesnbd.com"), _k("ADCB", "adcb.com"), _k("Dubai Islamic Bank", "dib.ae", "dib"),
    _k("State Bank of India", "sbi.co.in onlinesbi.sbi sbi.bank.in sbi", "sbi", label="onlinesbi"), _k("HDFC Bank", "hdfcbank.com hdfc.bank.in", "hdfc", label="hdfcbank"),
    _k("ICICI Bank", "icicibank.com icici.bank.in", "icici", label="icicibank"), _k("Paytm", "paytm.com"), _k("PhonePe", "phonepe.com"),
    _k("Coinbase", "coinbase.com"), _k("Binance", "binance.com binance.us"), _k("Kraken", "kraken.com"), _k("MetaMask", "metamask.com metamask.io"), _k("Ledger", "ledger.com"), _k("Trezor", "trezor.io"),
    _k("Trust Wallet", "trustwallet.com"), _k("Crypto.com", "crypto.com", label="crypto.com"),
    # parcels
    _k("Royal Mail", "royalmail.com"), _k("Evri", "evri.com", "hermes"), _k("DPD", "dpd.co.uk dpd.com dpd.de"), _k("DHL", "dhl.com dhl.co.uk dhl.de dhlparcel.nl dhlparcel.co.uk"), _k("UPS", "ups.com"),
    _k("FedEx", "fedex.com"), _k("USPS", "usps.com", "postal service"), _k("Yodel", "yodel.co.uk"), _k("Emirates Post", "emiratespost.ae"), _k("Aramex", "aramex.com"),
    _k("India Post", "indiapost.gov.in"), _k("Australia Post", "auspost.com.au", label="auspost"), _k("Canada Post", "canadapost-postescanada.ca canadapost.ca"), _k("Post Office", "postoffice.co.uk"),
    # accounts people have
    _k("Amazon", "amazon.com amazon.co.uk amzn.to amzn.eu a.co amazon.jobs amazonaws.com media-amazon.com aboutamazon.com", "amazon prime", True), _k("Apple", "apple.com icloud.com apple.news mzstatic.com", "icloud, apple id, itunes"),
    _k("iCloud", "icloud.com apple.com"), _k("Microsoft", "microsoft.com live.com office.com outlook.com microsoftonline.com office365.com sharepoint.com aka.ms microsoft365.com windows.com bing.com azure.com msn.com xbox.com visualstudio.com microsoft.design onenote.com", "office 365, outlook, onedrive"),
    _k("Google", "google.com gmail.com youtube.com goo.gl withgoogle.com googleapis.com g.co google.dev googleblog.com googleusercontent.com gstatic.com android.com chrome.com blog.google", "gmail", True), _k("YouTube", "youtube.com youtu.be"), _k("Facebook", "facebook.com fb.com fb.me facebookmail.com meta.com messenger.com"),
    _k("Instagram", "instagram.com"), _k("WhatsApp", "whatsapp.com wa.me whatsapp.net"), _k("Telegram", "telegram.org t.me telegram.me"), _k("TikTok", "tiktok.com"), _k("Snapchat", "snapchat.com"),
    _k("LinkedIn", "linkedin.com lnkd.in"), _k("Twitter", "twitter.com x.com t.co"), _k("Reddit", "reddit.com redd.it"), _k("Discord", "discord.com discord.gg discordapp.com"), _k("Netflix", "netflix.com netflixtechblog.com"),
    _k("Spotify", "spotify.com"), _k("Disney+", "disneyplus.com disney.com", "disney plus", label="disneyplus"), _k("Steam", "steampowered.com steamcommunity.com", label="steampowered"), _k("Steam Community", "steamcommunity.com"),
    _k("Roblox", "roblox.com"), _k("PlayStation", "playstation.com"), _k("Epic Games", "epicgames.com"), _k("Dropbox", "dropbox.com"), _k("DocuSign", "docusign.com docusign.net"), _k("Adobe", "adobe.com"),
    _k("Zoom", "zoom.us zoom.com"), _k("GitHub", "github.com github.io githubusercontent.com github.blog"), _k("Yahoo", "yahoo.com"), _k("eBay", "ebay.com ebay.co.uk", "", True), _k("Etsy", "etsy.com"),
    _k("AliExpress", "aliexpress.com"), _k("Temu", "temu.com"), _k("Shein", "shein.com shein.co.uk"), _k("Vinted", "vinted.co.uk vinted.com vinted.fr"), _k("Gumtree", "gumtree.com"), _k("Flipkart", "flipkart.com"),
    _k("Walmart", "walmart.com"), _k("Costco", "costco.com costco.co.uk"), _k("Tesco", "tesco.com tescobank.com"), _k("Argos", "argos.co.uk"), _k("IKEA", "ikea.com"),
    _k("Airbnb", "airbnb.com airbnb.co.uk", "", True), _k("Booking.com", "booking.com", label="booking"), _k("Uber", "uber.com"), _k("OpenAI", "openai.com chatgpt.com", "chatgpt"), _k("ChatGPT", "chatgpt.com openai.com"),
    # phones, power, officials
    _k("Vodafone", "vodafone.co.uk vodafone.com vodafone.de"), _k("EE", "ee.co.uk"), _k("O2", "o2.co.uk"), _k("BT", "bt.com"), _k("Virgin Media", "virginmedia.com"), _k("Etisalat", "etisalat.ae eand.com", "e&"),
    _k("British Gas", "britishgas.co.uk"), _k("Octopus Energy", "octopus.energy octopusenergy.com"), _k("TV Licensing", "tvlicensing.co.uk", "tv licence"),
    _k("HMRC", "gov.uk", "hm revenue, inland revenue"), _k("DVLA", "gov.uk"), _k("GOV.UK", "gov.uk", label="govuk"), _k("NHS", "nhs.uk", "national health service"), _k("National Insurance", "gov.uk"),
    _k("IRS", "irs.gov", "internal revenue service"), _k("Medicare", "medicare.gov"), _k("Social Security", "ssa.gov"), _k("E-ZPass", "e-zpassny.com e-zpassiag.com ezpassnj.com", "ezpass", label="ezpass"),
    _k("Dubai Police", "dubaipolice.gov.ae"), _k("Salik", "salik.ae"), _k("DEWA", "dewa.gov.ae"),
)

#: Endings only checked bodies get. (An ending like .org or .co.uk is open to anyone.)
RESERVED: tuple[tuple[str, str], ...] = (
    ("nhs.uk", "the NHS"), ("police.uk", "UK police forces"), ("gov.uk", "UK public bodies"), ("ac.uk", "UK universities and research bodies"), ("gov.ae", "UAE public bodies"),
    ("gov.in", "Indian public bodies"), ("nic.in", "Indian public bodies"), ("bank.in", "banks licensed in India"), ("gov.pk", "Pakistani public bodies"), ("gov.au", "Australian public bodies"),
    ("gc.ca", "Canadian federal bodies"), ("gouv.fr", "French public bodies"), ("gob.es", "Spanish public bodies"), ("gov", "public bodies in the United States"), ("mil", "the US armed forces"),
    ("edu", "accredited US colleges"), ("bank", "checked banks"), ("int", "organisations made by treaties"),
)

#: Services that hide where a link goes.
SHORTENERS = frozenset("""bit.ly tinyurl.com t.co goo.gl is.gd v.gd ow.ly buff.ly rebrand.ly cutt.ly shorturl.at rb.gy t.ly tiny.cc bl.ink lnkd.in s.id shorte.st adf.ly qr.ae
bitly.com trib.al dlvr.it soo.gd clck.ru u.to urlz.fr x.gd surl.li short.gy tinyurl.is amzn.to amzn.eu a.co fb.me redd.it forms.gle 1drv.ms""".split())

#: Places where anyone can put up a page, a form or a file. The place is honest; what stands there is its users'.
OPEN_HOSTS = frozenset("""github.io gist.github.com githubusercontent.com gitlab.io pages.dev workers.dev web.app firebaseapp.com netlify.app vercel.app herokuapp.com onrender.com glitch.me weebly.com
wixsite.com wordpress.com blogspot.com sites.google.com docs.google.com drive.google.com script.google.com storage.googleapis.com firebasestorage.googleapis.com forms.gle forms.office.com sharepoint.com
1drv.ms onedrive.live.com dropbox.com cdn.discordapp.com myshopify.com webflow.io framer.app framer.website square.site godaddysites.com zendesk.com typeform.com jotform.com azurewebsites.net
windows.net amazonaws.com cloudfront.net ngrok.io ngrok-free.app trycloudflare.com notion.site carrd.co linktr.ee duckdns.org ddns.net hopto.org 000webhostapp.com replit.app surge.sh r2.dev
translate.goog""".split())
