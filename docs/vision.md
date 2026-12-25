# Vision: pictures, your screen, your clipboard and the camera

## Beginner

Give HAYAT a picture and ask about it in your own words. These all work:

- `What is the total on D:\receipts\march.jpg?`
- `How many birds are in this picture?` after **Add file → Images** or after dragging the picture into the chat
- `What does the error on my screen say?`, `Where is the save button on my screen?`, `Translate the text on my screen`
- `What does the picture I copied show?`, `How much is the total in the picture I copied?`
- `How many fingers am I holding up in front of the camera?`

**Your screen.** You type into HAYAT's own window, so HAYAT is what is in front. A question about "my screen" is about what
lies behind it: HAYAT asks that window for its picture, looks at it by itself, and says which window it was. Nothing has to be
moved or closed. When you ask by voice while another program is in front, the whole screen is looked at.

**Things that are counted or looked for** are framed on a copy of the picture, which is shown in the chat, so you can check
each one. Your own file is never changed.

HAYAT can be wrong about a picture. It is told to say "I can't read that" instead of guessing, but for anything important
(an amount, a serial number, a medicine label) look at the picture yourself.

HAYAT does not say who a person is from their face. Face recognition of people **you** enrolled is a separate tool
([camera](camera.md)).

```text
/vision data\artifacts\example.png What does the button say?
/monitors status
/monitors capture 2
```

## Intermediate: how a picture is asked about

`app/perception/looking.py` chooses the way that suits the question:

| The question | What happens |
|---|---|
| a number, a word, a comparison, "which ..." | The brain first writes down what it needs (row by row, axis marks, left to right), then the answer in one sentence. Only the answer is shown. |
| "how many ..." | The brain gives the place of every single thing; HAYAT counts the places. Counting at a glance went wrong 11 times out of 12. |
| "where is ..." | The same, and the place is said in words ("near the top right corner"). |
| "read the text" | The text is copied line by line, tables with their columns. |
| "what is this?" | Two to four sentences, and the main words that stand in the picture. |
| something small in a big photograph | The part that holds the answer is found first and shown again at its full size. |

A picture up to about 2.2 million pixels (a full HD screen) is shown as it is. A bigger one is made smaller first, except when
something has to be read in it: the model server passes on at most about 4 million pixels, and takes 14 seconds for them.

### Measured

Thirteen kinds of pictures with known answers, drawn by a program from a number, so that new ones can be made at any time
(`app/evaluation/vision_set.py`): receipts, tables, bar and line charts, things to count, where things stand, dialog boxes,
clocks, serial numbers, ticked forms, screens full of small text, transport maps, and telephone numbers in a 12-megapixel photograph.

| | Read rightly | Half of the answers within |
|---|---|---|
| asked the way version 1.5.2 asked (pictures of number 404) | 42 of 52 | 5.5 s |
| asked as now, the same pictures | 50 of 52 | 4.6 s |
| asked as now, pictures nobody had seen (number 505) | **51 of 52** | 5.0 s |

Measured on 22 December 2026 with HAYAT's own brain on a laptop with an 8 GB graphics card. The longest answers, the telephone
numbers in the big photograph, took about 14 seconds. The one miss was a green circle counted among ten blue ones; HAYAT now also
checks the colour of each thing it counted.

Drawn pictures are cleaner than photographs, so expect more mistakes on a dark or blurred photo. A clock's hands are read a few minutes
wrong now and then, and "left of" is sometimes said of the wrong one of two neighbours. Run it yourself with

```powershell
$env:HAYAT_LIVE = "1"; $env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"; .venv\Scripts\python.exe -m pytest -s tests\test_live_vision.py
```

## The clipboard

| You say | What happens |
|---|---|
| `Copy 'see you at 5' to the clipboard` | The text is copied and read back. |
| `Copy your answer` · `Copy the code to my clipboard` · `Copy the link` | HAYAT's last reply, or only its code, link, e-mail address or number. |
| `What is on my clipboard?` | The text, the names of copied files, or what a copied picture shows. |
| `Translate what I copied` · `Explain what I copied` · `Is what I copied a scam?` | The copied text is worked on. |
| `Is there anything on my clipboard?` | Only the kind of thing and its length; the content is not read. |
| `Clear my clipboard` | It is empty afterwards. |

What is on the clipboard is used for that one reply. It is not written to memory, to the history or to the logs.

## Advanced

- `app/perception/vision.py` gives a picture to the configured model and checks first that the file lies in a folder HAYAT may read.
- `app/perception/looking.py` is the only place where questions about pictures are worded. The image tools, the screen, the clipboard,
  dropped files, the camera, public cameras and the frames of a video all use it.
- `app/perception/screen_question.py` decides whether a message asks about the screen, `app/perception/camera/asking.py` whether it asks
  about what the camera sees ("is the camera on?" does not).
- `app/windows/top_windows.py` finds the window behind HAYAT's own (`behind_ours`) and asks it to draw itself (`window_picture`,
  Windows' `PrintWindow` with full content). Copying it from the screen's memory gave a black picture for Chrome and every program built on it.
- For computer actions the order stays: a program's own structure first (web page, Windows UI Automation), then text recognition, then
  the picture ([pressing buttons by sight](find-and-open.md#pressing-buttons-by-sight)). What a picture seems to show never authorises a risky click by itself.
- Without a vision model the picture tools are not offered; taking screenshots still works.
