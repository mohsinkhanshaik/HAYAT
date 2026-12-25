# Your own safety: this computer, your passwords, and after a scam

Added 22 December 2026. Code: [app/computer_safety.py](../app/computer_safety.py), [app/leak_check.py](../app/leak_check.py),
[app/after_a_scam.py](../app/after_a_scam.py), [app/gui_security_pages.py](../app/gui_security_pages.py); tools
`computer_safety_check` and `virus_scan_start`.

Everything here is defensive. HAYAT looks, explains and opens the right page; it does not switch protections on or off, and it does
not strike back at anyone.

## Asking for it

```text
Is my computer safe?      Is my firewall on?       Is my drive encrypted?
Is anyone watching me?    What is using my microphone?
Scan my computer for viruses.     Did the scan find anything?
Has my password been leaked?      Make me a strong password.
I gave my card details to a fake site.      My mother let someone onto her computer.
```

The same is in **Studios → Security**: *This computer*, *Links & messages*, *Passwords*, *After a scam*. The older pages (*Remote
defense*, *Machine scan*, *Poisoning & decoys*) are about HAYAT's own server and are described in [security.md](security.md).

## This computer

HAYAT asks Windows, and Windows answers. Nothing is changed. The check takes about three seconds.

| Part | Where it is read | "Needs you" | "Worth a look" |
|---|---|---|---|
| Antivirus | Windows Security's list of antivirus programs; Microsoft Defender's own status | None is running, or real-time protection is off | An old virus list; tamper protection off |
| What it found | Defender's record of the last 30 days | Something is still there | Files it has dealt with, with the newest one's name and date |
| Firewall | The firewall's three profiles, policies first; another company's firewall counts | Off on any kind of network | |
| Updates | The date of the last installed update | Older than 90 days | Older than 45 days |
| Drive | Windows' encryption state of the system drive | | Not encrypted, paused or not finished |
| The question before changes | Whether Windows asks before a program changes the system | Switched off | |
| Ways in | Remote Desktop, remote-control programs that are running, programs that accept connections from the network | | Any of them that HAYAT does not know |
| The way out | A proxy, and the hosts file | A site's name leads to another address than its own | Your traffic goes through a proxy |
| Watching | Programs using the camera or the microphone now, and programs with a spying program's name | | Such a program runs |

Every point that needs you names the page of Windows where you change it, and the name is a link. An intruder who hides from Windows
hides from this check too, and every full answer says so.

The virus scan is Windows' own quick scan. HAYAT starts it only when you ask, does nothing while another antivirus is in charge, and
tells you afterwards what was found.

## Passwords

A chat is saved, so passwords are not looked at there. Type one in **Studios → Security → Passwords**:

- **Is it known to thieves?** HAYAT makes a check value of the password on this computer and sends its first five characters to
  Have I Been Pwned's list of leaked passwords. The service answers with every leaked password whose value starts the same way (about
  a thousand), and the comparison happens here. Neither the password nor its check value leaves this computer, and the five
  characters are kept out of HAYAT's own transfer log.
- **Is it easy to guess?** Length, a well-known word (also written `p@ssw0rd`), a run of keys, a year: judged without the internet.
- **A new one.** Three groups of six from Windows' random numbers, about 2^70 possibilities. A language model must not make one up: it
  writes the same few again and again. *Copy* marks it private, so Windows leaves it out of the clipboard history and does not send
  it to your other devices, and after a minute it is off the clipboard again.
- **Was my address in a leak?** The site that knows ([haveibeenpwned.com](https://haveibeenpwned.com/)) lets people look, not
  programs, so HAYAT opens it for you.

HAYAT does not take a password, a PIN, a card number, a security code or a recovery phrase into its memory. "Remember that my bank PIN
is 4711" is answered with the reason and with what it can remember instead: *where* you keep it. Until this version it said "I'll
remember that" and kept a blank for a password and the PIN in plain words.

The same care applies to your clipboard. A password manager marks what it copies as private; HAYAT leaves that alone and says so. "Read
my clipboard anyway" reads it.

## After a scam

Say what happened, or tick it in the window: they were on the computer, money is gone, a card, a code, the SIM card, a password, an
account, a document, a threat, a leak, a click. It counts as well when it happened to somebody in your family. The steps come in the
order that counts (first cut the connection, then the bank, then the passwords), with where to report it in the UK, the US, the
Emirates and India, and your police elsewhere. The country is taken from this computer's time zone. HAYAT sends no report and calls
nobody.

Where the steps come from:

- [Recovering a hacked account](https://www.ncsc.gov.uk/guidance/recovering-a-hacked-account), [what to do about phishing](https://www.ncsc.gov.uk/collection/phishing-scams/what-to-do) and [data breaches](https://www.ncsc.gov.uk/guidance/data-breaches), National Cyber Security Centre (UK)
- [What to do if you were scammed](https://consumer.ftc.gov/articles/what-do-if-you-were-scammed) and [SIM swap scams](https://consumer.ftc.gov/consumer-alerts/2019/10/sim-swap-scams-how-protect-yourself), Federal Trade Commission (US)
- [Call 159](https://stopscamsuk.org.uk/campaign/get-help-now/), Stop Scams UK, and [refunds for payments under false pretences](https://www.psr.org.uk/information-for-consumers/app-fraud-reimbursement-protections/), Payment Systems Regulator (UK)
- [StopNCII.org](https://stopncii.org/) and [Take It Down](https://takeitdown.ncmec.org/) for pictures used as a threat

## What it can not do

- It is not an antivirus and not a forensic examination.
- "Not in the list" does not make a password good, only not known to be leaked.
- It gives no legal advice, and a bank decides about a refund, not HAYAT.
