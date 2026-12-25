# Is this link safe? Is this message a scam?

Added 22 December 2026. Code: [app/link_check.py](../app/link_check.py), [app/message_check.py](../app/message_check.py),
[app/known_names.py](../app/known_names.py); tools `link_check` and `message_check`.

## Asking for it

```text
Is paypa1.com safe?
Can I click on this? https://bit.ly/3abc
Who owns bbc.co.uk?   /   How old is example.com?
Is this a scam? Royal Mail: your parcel is waiting, pay £1.45 at royalmail-fee.top
```

The message can come before the question, in it, or after it: "is this a scam?" on its own is answered with a request for the
message, and what you paste next is checked. A message that is plainly one of the known tricks is checked even when you paste it
without a word. A screenshot or a photo works too: attach it and ask. After a link was checked, "look at the page" reads the page
itself, and "who owns …?" reads the site's front page to say whose it calls itself.

What is pasted is a stranger's text. It is recognised before anything else in HAYAT reads the sentence, so nothing in it can become
a request ("send $1,200", "install AnyDesk", "delete the files").

## What is looked at

| Part | How | What it can show |
|---|---|---|
| The address | Read on this computer | Whose name it is (`paypal.com.verify.top` belongs to verify.top), look-alike letters and digits, a borrowed name with another ending, a second address hidden inside it, a program dressed up as a document |
| Where it leads | A shortener's redirect header only; the target is not contacted | "This link leads to …" |
| Its age | The name's registry over RDAP; where a registry gives no date or stays closed, the first copy in the Internet Archive | False shops and bank pages are often days old |
| Protective name services | Cloudflare 1.1.1.2, CleanBrowsing and Control D, asked for the site's name | Whether they block it as malware or phishing |
| The page | Only when you ask for it: text and forms, without scripts and without what stands after the "?" | A page that calls itself a bank and asks for a password on another address |
| The message | About 40 marks that fraud offices and banks publish: a fee for a parcel, a code to pass on, "Hi mum, new number", gift cards, secrecy, a courier who brings money, … | Each mark is shown with the words it was seen in |
| Its sender | The address or number, when you give it or it stands in a "From:" line | A bank that writes from a free mailbox |
| A second reader | HAYAT's own brain reads the message as data and must quote it; a quote that does not stand in the message is thrown away | Tricks that no rule names |
| QR codes | Read from the picture on this computer | The link a code hides |

A message that uses a well-known name is compared with the addresses that are really theirs: 124 names with 248 addresses, each
opened once on 22 December 2026 ([scripts/check_known_names.py](../scripts/check_known_names.py)); 193 of them call themselves so on
their own page, and the rest refuse automated readers or have no front page. A name that is not on the list is never called false
because of that.

The brain can raise a doubt, and its "honest" can lower one topic (a gift card, a prize, a sum between friends). It can not overrule
a mark that names a trick by itself: it took "Hi mum, this is my new number" for a child.

## What leaves this computer

Only a site's name goes to the registry, the Internet Archive and the three name services. The rest of a link can carry a personal
code, so it stays here. The message itself goes nowhere: the rules and the brain run on this computer. Requests go through Tor when
HAYAT is masked, and they obey robots.txt: a registry or a service whose rules can't be read is not asked (the .uk registry,
Quad9, AdGuard and DNS4EU are left out for that reason).

Nothing is answered, clicked, opened or paid.

## What it can not do

"No warning signs" is not "safe". A new trap is on no list yet, a real company's address can be broken into, and a sender's name or
number can be forged. Every such reply says so.

## Where to report it

The reply names the offices of the country the message or this computer's time zone points to. They come from the authorities' own
pages, read on 22 December 2026:

- United Kingdom: text 7726, report@phishing.gov.uk, the bank on 159, [Report Fraud](https://www.reportfraud.police.uk/)
  ([GOV.UK](https://www.gov.uk/report-suspicious-emails-websites-phishing), [Stop Scams UK](https://stopscamsuk.org.uk/campaign/get-help-now/)).
- United States: 7726, reportphishing@apwg.org, ReportFraud.ftc.gov ([FTC](https://www.consumer.ftc.gov/phishing.html)).
- United Arab Emirates: Dubai Police eCrime, 901.
- India: 1930, cybercrime.gov.in, Chakshu on sancharsaathi.gov.in.

## How well it works

[app/evaluation/message_set.py](../app/evaluation/message_set.py) holds 134 messages written for this: false ones after the kinds
that fraud offices describe, and honest ones that share their words (a real code, a real parcel, a rent payment). 86 were used while
the rules were written; the other 48 were put aside and run once at the end.

| | False messages | called a scam | at least doubted | Honest messages | left alone | wrongly called a scam |
|---|---|---|---|---|---|---|
| Put aside, rules and brain | 24 | 23 | 23 | 24 | 24 | 0 |
| Put aside, rules alone (no model) | 24 | 17 | 21 | 24 | 24 | 0 |
| Working half, rules and brain | 42 | 42 | 42 | 44 | 44 | 0 |

The one that was missed sold concert tickets and wanted PayPal "friends and family": the rule had marked it and the brain's "honest"
had cancelled the mark. Since then a payment that can't be called back stays a doubt whatever the brain says. A check takes about two
and a half seconds with the brain, and the links another one to three.

Links were tried on real addresses: PayPal's own was recognised, a look-alike was called dangerous, the test pages of the name services
were reported as blocked. On 534 real addresses named in HAYAT's own code and documents, 9 got a caution (user pages on github.io and
amazonaws.com, an onion address, openaq.org for being one letter from openai.com).
