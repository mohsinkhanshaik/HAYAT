# Finding your files, opening things, and pressing buttons by sight

Added 22 December 2026. Code: [app/windows/find_files.py](../app/windows/find_files.py),
[app/windows/open_by_name.py](../app/windows/open_by_name.py), [app/windows/download_watch.py](../app/windows/download_watch.py),
[app/perception/by_sight.py](../app/perception/by_sight.py); tools `find_my_files`, `open_my_file`, `open_by_name`, `open_website`,
`tell_when_downloaded`, `ui_click` and `ui_type`.

## Asking for it

```text
Where is my CV?                         Find files with 'invoice' in the name
What did I download today?              Which of my files mention solar panels?
Show me my latest screenshots           Open the second one      Show it in its folder
Summarise the first one                 Open D:/docs/report.pdf

Open Steam          Open YouTube        Open bbc.com in Chrome
Open Bluetooth settings                 Open the Trade Center
Tell me when the download is finished   Stop watching for downloads

Click Save in Paint                     Press the gear in Steam
Type hello in the search box
```

## Finding files

HAYAT asks the index that Windows keeps of your folders. It reads names, places, sizes and dates. It looks at the words inside files
only when your question is about them. A drive that is not in the index is walked for up to six seconds, and the reply says when the
time ran out before everything was seen.

The list stays usable: "open the second one", "show it in its folder" and "summarise the first one" go on from it.

`open_my_file` opens documents, pictures, videos and folders with their usual program. It never starts a program or a script, whatever
the file is called.

| On the developer's computer | Found | Time |
|---|---|---|
| A word in the name | 14 | 0.33 s |
| PDFs of one month | 11 | 0.17 s |
| The newest downloads | 20 | 0.59 s |
| A word that is in no file name | 0 | 0.64 s |
| A word inside files, on every drive | 22 | 6.2 s, and the reply says that not everything was searched |

## Opening things

What HAYAT may open is fixed by where it comes from:

- **Programs** from this computer's Start menu. If several fit, HAYAT lists them and you choose. "It is in front now" means that the
  window was seen; otherwise the reply says that the program was started and no window has appeared yet.
- **Pages of Windows' settings** from Microsoft's own list of addresses.
- **HAYAT's own windows**, such as the Trade Center, Jobs or Mind.
- **A place on HAYAT's globe:** "show me Nairobi on the map", "where is Peru on the globe?", "open the map at Oslo", also a landmark such
  as the Eiffel Tower. The globe turns there. Countries are outlined from the map on this computer. A town is looked up in GeoNames
  (Open-Meteo's place search), and only its name leaves the computer. Of several towns with one name the biggest is meant; "Tripoli,
  Lebanon" picks the other one.
- **Sites**: an address you wrote or were just shown, or a well-known name. The page opens in your own browser, for you to use. An
  address that imitates a known site is held back and the reason is said; "open it anyway" opens it. With Tor on, and always for an
  onion address, the page opens in a separate browser window that goes through Tor.

The name has to stand in your own message. A web page, a file or a plan cannot open something you did not ask for. Command windows,
the registry editor, Windows' administration tools and uninstallers stay with you, because what is typed there takes effect at once.

"Open Slack and send Ali hi" opens Slack and says that nothing was sent, and through which programs HAYAT can write to someone.

## When a download is finished

Say "tell me when the download is finished", or "remind me to unzip it when the download is done". From then on, for at most 12
hours, HAYAT looks at the names and sizes in your Downloads folder every few seconds. It says it in the chat, aloud and with a chime.
It never opens the file.

## Pressing buttons by sight

Most programs tell Windows the name of each button, and HAYAT presses it by that name. Some programs tell nothing: Tk and Java windows,
games, remote desktops, toolbars that a program draws itself. HAYAT then looks at the window's picture:

1. A button with words on it is found by Windows' own text recognition, which also knows where each word stands.
2. A button without words ("the gear", "the play button") is found by HAYAT's brain. The brain has to recognise it a second time from
   close up.
3. If two places fit, HAYAT names both and asks. It never chooses for you.

Before it presses, it brings that window to the front and checks that the point belongs to it. Afterwards a second picture tells whether
anything changed. Payment buttons, passwords and "delete" buttons keep the rules they had: you press them yourself or are asked first.

| Measured | Result |
|---|---|
| Buttons with words, 637 controls in 45 of HAYAT's own windows | 560 found alone and right, 35 offered as one of several, 39 not seen, 3 wrong; all three in one window that Windows had only partly drawn |
| Text boxes by the words beside them, 16 form windows | 96 of 96 |
| Pictures without words, first set | 11 of 12 found, 6 of 6 that were not there refused |
| Pictures without words, second set | 31 of 32 found, 16 of 16 that were not there refused, no wrong place |
| Time | about half a second for words, about six seconds for a picture without words |

## Limits

- Windows' text recognition here knows English only. A button in another script is looked for by the brain, which takes longer.
- Searching inside files on a drive that Windows does not index is slow and stops after six seconds.
- A program that is not in the Start menu cannot be opened by its name.
- The figures above come from one computer (Ryzen 9, 48 GB memory, RTX 5060 Laptop). Yours will differ.
