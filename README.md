# Letter Explainer

Official German letters from a health insurer, a bank or the Beitragsservice are hard to read, even for people who speak some German. Letter Explainer reads a photo or PDF of such a letter and tells you, in plain English:

- **what the letter is about**, in a few sentences
- **what you have to do**, and whether you have to do anything at all
- **deadlines**, worked out as real calendar dates with the German rules, step by step
- **amounts**: what you pay, what you receive, what only applies if something happens, and what is only information
- **reference numbers** to quote when you reply or pay, with an IBAN checksum check
- **how urgent it is**, including whether it is a payment reminder or an enforcement letter
- **calendar entries**: tick the deadlines you want, and download them as one `.ics` file for Outlook, Apple or Google Calendar, with reminders 3 days and 1 day before
- **a reply in German**: choose what you want to say (ask for more time, disagree, ask a question, pay in instalments, send documents), add a note in English, and get a formal German letter with an English translation, ready to fill in and send
- **background from official pages**: related sentences from the Beitragsservice, the federal health portal, the laws and the Verbraucherzentrale, each translated into English and linked to its source

Every fact comes with the exact words from the letter it was taken from, **highlighted on the original page**, so you can check it yourself instead of trusting the tool.

**Everything runs on your own computer.** The letter is never uploaded anywhere: the text recognition (Tesseract), the language model (Gemma 3 through Ollama) and the search over the background pages all run locally. The background pages are downloaded once, by a script that only asks for their fixed addresses.

> This tool explains what a letter says. It is not legal advice and it can make mistakes. Check every fact against the highlighted original.

## How it works

```
photo or PDF
  │
  ├─ 1. Load        PDF with a text layer: use that text. Scan or photo: an image.
  ├─ 2. Clean up    find the page in the photo, flatten it, remove shadows,
  │                 turn it upright and straighten it (OpenCV)
  ├─ 3. Read        Tesseract OCR (German), keeping every word's position on the page
  ├─ 4. Extract     gemma3:4b via Ollama answers in JSON that must follow a fixed
  │                 schema. Every fact carries a quote: the exact words from the letter
  ├─ 5. Verify      each quote is looked up in the OCR text (exact, then fuzzy) and
  │                 highlighted on the page; a quote that is not found is flagged
  ├─ 6. Calculate   plain code, not the model: deadline dates, IBAN checksums,
  │                 reminder detection, urgency
  └─ 7. Show        a local Streamlit page

On request, in the app:
  ├─ Calendar       chosen deadlines as an .ics file (plain code)
  ├─ Reply          a German reply: fixed sentences, plus your note put into German
  └─ Background     retrieval-augmented generation (RAG) over official pages:
                      search  keywords (BM25) + meaning (embeddinggemma), merged
                      read    the model looks at the best passages one at a time:
                              does it help with this letter? if so, copy its key
                              sentence and translate it
                      check   the sentence must really be in the passage, and every
                              number in the translation must be in the sentence
```

A few design decisions:

- **The model never calculates.** It only reports what the letter says ("within two weeks of receipt"). The deadline calculator turns that into a date in plain code and shows each step: the 4-day rule for official letters sent by post (§ 37 SGB X, § 41 VwVfG, § 122 AO, since 2025), counting under §§ 187, 188 BGB, and moving off weekends and the public holidays of your state (§ 193 BGB, § 26 SGB X). That is why the app asks for your Bundesland.
- **Two dates per deadline.** "Due" is the estimate with all the rules applied. "Safe" relies on none of the generous rules (no extra days for posting, no moving off weekends). Acting by the safe date is always early enough.
- **Quotes before facts.** In the JSON schema the quote comes before the value, so the model finds the passage first and then states the fact. The quote is what makes each fact checkable.
- **Plain code where plain code is enough.** Payment reminders and enforcement letters are recognised by keywords (Mahnung, Vollstreckung, Pfändung, …), and IBANs by their checksum, not by the model.
- **Replies are mostly plain code.** The letter frame and the key sentence for each kind of reply ("hiermit lege ich gegen Ihr Schreiben vom … Widerspruch ein.") are fixed, correct German. The model only puts your note into German and translates its German back into English, so you see what you would really send. Any number in its German that is not in your note is flagged.
- **Background is quoted, not summarised.** Each background point is one sentence copied from an official page, translated into English, with a link. The model is not asked what a page "means": when it was, it added claims no page makes.
- **Limits on list length.** The schema caps how many amounts, deadlines and actions the model may list, and Ollama enforces the cap while the model writes. Without it, one real letter made the model repeat "actions" about 119 times until its answer was cut off.

## Install

Tested on Windows 11 with Python 3.13 and an 8 GB laptop GPU (RTX 5070). Other systems should work, but have not been tried.

1. **Tesseract OCR with German.** On Windows, for example with the [UB Mannheim installer](https://github.com/UB-Mannheim/tesseract/wiki); tick *German* during installation. The tool finds Tesseract on the PATH or in `C:\Program Files\Tesseract-OCR\`; anywhere else, set `LETTER_EXPLAINER_TESSERACT` to the full path of `tesseract.exe`.
2. **Ollama** from [ollama.com](https://ollama.com), then download the model (about 3.3 GB), and the small search model for the background section (about 0.6 GB):
   ```
   ollama pull gemma3:4b
   ollama pull embeddinggemma
   ```
3. **The project:**
   ```
   git clone https://github.com/nrhitik/Letter-explainer.git
   cd Letter-explainer
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. **The background pages** (optional, only for the background section): download them once and build the search index. The pages listed in `knowledge/sources.yaml` are saved in `knowledge/pages/`, which git ignores, because their texts belong to their publishers.
   ```
   python -m scripts.fetch_sources
   python -m scripts.build_index
   ```

## Use

```
python -m streamlit run app.py
```

Your browser opens the app at `http://localhost:8501`. Choose your Bundesland, optionally enter the date you received the letter, and upload the letter's pages (photos or a PDF; several photos are read as pages in file-name order). A letter takes about 10 to 30 seconds.

The app only listens on your own computer (`localhost`) and Streamlit's usage statistics are turned off (see `.streamlit/config.toml`).

From the command line, for a folder with one letter's pages:

```
python -m scripts.explain path\to\letter --state BE --received 2026-11-24
```

To try another Ollama model, set `LETTER_EXPLAINER_MODEL` (for example `gemma3:12b`), or pick it under *Advanced* in the app.

## How accurate is it?

### The letters

27 real letters (mostly from a statutory health insurer and banks, plus the Rundfunkbeitrag), 59 pages, almost all phone photos and a few PDFs. They are private and not part of this repository. The correct answer for each letter was written by hand in a YAML file.

The letters were split at random, before any measuring:

- **7 build letters**, used while developing: every change to the prompt or the code was measured on these.
- **10 check letters**, measured once the tool seemed ready. No change to the tool followed.
- **10 final letters**, kept aside for one last measurement, after the last change.

Every run on check or final letters is logged, so it is clear how often they were used.

For the build and check letters, the answer files were started from the tool's own draft and then corrected by hand, to save time. The final letters were answered from scratch, without running the tool on them. To keep that manageable, they cover only the key fields: letter type, sender, sender kind, letter date, whether action is needed, the money to pay or receive, and the deadlines. Reference numbers and amounts that are only information are not measured on them.

### Results on the 10 final letters

These are the honest numbers. The answers were written from scratch, the tool had never been run on these letters, and it was not changed afterwards. The 10 letters were run 3 times in a row. Where the runs differed, the range is shown in brackets.

| | Score |
|---|---|
| Sender | 100 % |
| Letter date | 90 % |
| Letter type | 83 % (80–90 %) |
| Sender kind (public body or company) | 70 % |
| Action needed or not | 30 % |
| Money to pay or receive found | 2 of 2 |
| Pay or receive amounts that are real | 2 of 6 |
| Deadlines found | 2 of 3 |
| Deadlines that are real | 2 of 9 (2 of 8 in one run) |
| Quotes found in the letter | 93 % (93–95 %) |
| Time per letter | 15 s |

The mistakes show one clear weakness: **the tool sees duties that are not there.**

- **Action needed.** By the hand-written answers, only 3 of these 10 letters need any action. All 7 mistakes go the same way: the tool said something must be done when nothing has to be done, for example when a payment is collected by SEPA direct debit.
- **Dates that are not deadlines.** The tool listed 7 dates that are not deadlines, for example a card's validity date, years after the letter.
- **"Pay" amounts.** 4 of the tool's 6 "pay" amounts are not money the recipient has to pay.
- **Nothing important was missed.** The tool found all the money to pay or receive. False alarms are the safer kind of mistake, but they still cost the reader time and trust.

Why the build letters below look so much better:

- **The drafts hid this weakness.** In the build and check answers, which started from the tool's drafts, all 17 letters are marked as needing action. In the final answers, written from scratch, only 3 of 10 are. The most likely reason is that the drafts' "yes" was kept, which is exactly the bias the final letters were meant to avoid.
- **The answer files had a mistake too.** After the run, one deadline in the final answers turned out to be a card's validity date, which is not a deadline. It was removed. With the first answers, deadlines found was 2 of 4.
- **10 letters is few.** One letter more or less right moves a score by 10 points.

### Why plain code instead of the model for dates and IBANs?

To test whether a 4B local model can apply German statutory deadline and checksum rules directly, `gemma3:4b` (`temperature = 0`, JSON output) was given the exact statutory rules in its system prompt and evaluated against the deterministic modules (`letter_explainer/deadlines.py` and `letter_explainer/checks.py`, covered by 140 `pytest` unit tests across 18 test files):

| Task | `gemma3:4b` given the rules | Plain code (`deadlines.py` / `checks.py`) |
|---|---|---|
| Statutory deadlines (30 cases across all 16 *Bundesländer*: 4-day postal rule under § 37 SGB X / § 41 VwVfG / § 122 AO, month-end clipping under § 188 Abs. 3 BGB, weekends and state public holidays under § 193 BGB) | 6 / 30 (20.0 %) | 30 / 30 |
| German IBAN checks (40 cases: 20 valid IBANs with OCR `0`/`O` and `1`/`I`/`l` confusions + 20 invalid 1-digit tampered IBANs under ISO 13616 mod-97) | 20 / 40 (50.0 %) | 40 / 40 |

Note what this does and does not solve: plain code removes arithmetic, holiday-calendar and checksum errors *once* the time span is extracted, but end-to-end deadline accuracy still depends on the model first extracting the right span and starting point from the letter (see *Results on the 10 final letters* and *Known limitations*).

### Results on the 7 build letters

These were measured while developing, so they are not a fair test. They are here for the comparison of the two models.

| | gemma3:4b (used) | gemma3:12b |
|---|---|---|
| Letter type | 7/7 | 7/7 |
| Sender kind (public body or company) | 7/7 | 7/7 |
| Sender | 6/7 | 5/7 |
| Letter date | 6/7 | 7/7 |
| Action needed or not | 7/7 | 5/7 |
| Reference numbers found | 10/12 | 5/12 |
| Amounts found | 10/12 | 6/12 |
| Amount category right | 9/10 | 4/6 |
| Money to pay or receive found | 3/3 | 2/3 |
| Pay or receive amounts that are real | 3 of 5 | 2 of 5 |
| Deadlines found | 6/6 | 3/6 |
| Deadlines that are real | 6 of 7 | 3 of 3 |
| Quotes found in the letter | 74/75 | 63/64 |
| Time per letter | 15 s | 59 s |

"Found" counts how many of the correct items the tool gave. "Real" counts how many of the tool's own items are correct. IBANs are left out of the reference numbers, because the checksum checks them separately.

The bigger model missed more of what is in the letter and was four times slower, so the tool uses `gemma3:4b`.

Please read these numbers with care:

- **7 letters is very few.** One letter more or less right moves a score a lot.
- **The build answers favour the tool.** They started from the tool's own draft, which makes it easy to overlook its mistakes. The final letters avoid this.
- **The answer files had mistakes too.** Three deadlines in the build answer files were not in the letters at all. They were found by checking the misses and removed, and the scores above use the corrected files.
- **The model is not perfectly repeatable.** Even with temperature 0 and a fixed seed, asking again can give a slightly different answer. That is why the final letters were run 3 times.
- **The image cleanup was tuned with all 27 letters**, using only the OCR confidence numbers, never the letter content or the answers.

### OCR: what each cleanup step adds

Measured on images generated from the 3 made-up letters: rendered as a page, then tilted, shadowed, photographed at an angle, turned sideways and so on, by code (`scripts/make_test_images.py`). The OCR text is compared with the typed original.

| Image | No cleanup | Full cleanup | Full cleanup without the step that fixes it |
|---|---|---|---|
| Clean page | 0.4 % | 0.4 % | |
| Low quality | 0.4 % | 0.4 % | |
| Tilted | 0.9 %, 14/18 | 0.4 %, 18/18 | without straightening: 0.9 %, 14/18 |
| Phone photo at an angle | 13.3 %, 17/18 | 0.4 %, 18/18 | without flattening: 0.6 % |
| Shadow | 8.4 % | 0.4 % | without shadow removal: 8.4 % |
| Photo with a shadow | 17.7 %, 17/18 | 0.3 %, 18/18 | without shadow removal: 9.1 % |
| Sideways | 90.8 %, 0/18 | 0.4 %, 18/18 | without turning upright: 90.8 %, 0/18 |
| Scanned PDF | 0.4 % | 0.4 % | |
| PDF with a text layer | 0.0 % (no OCR needed) | | |

The percentage is the character error rate (CER): the share of characters read wrong. Across the 15 degraded camera views (`tilt`, `shadow`, `photo`, `photo_shadow` and `sideways` across all 3 sample letters), mean CER drops from **26.2 %** without OpenCV cleanup to **0.37 %** with full cleanup, which raises `QuoteFinder` recall on verbatim sentences from **76.0 % (57/75)** to **75/75**. "14/18" means 14 of the 18 key facts (amounts, dates, reference numbers) were read exactly, character for character; where no number is shown, all 18 were. Cleanup costs time: 1.7 s per page instead of 0.9 s.

Generated images are easier than real photos. On the 27 real letters (59 pages), Tesseract's own average confidence after cleanup is 86.6 out of 100. Also note a limitation of fuzzy quote matching (`MIN_SCORE = 90` in RapidFuzz): while multi-word fabrications are rejected, a single wrong digit inside a long real sentence still scores above 90 % similarity and will not be caught by quote matching alone.

### Background: how well the search finds the right page

The collection has 33 pages (289 passages): 8 from rundfunkbeitrag.de, 3 from gesund.bund.de (the federal health ministry's portal), 1 from the GKV-Spitzenverband, 8 from the Verbraucherzentrale and 13 laws from gesetze-im-internet.de.

**1. With letter-type filtering (as used in the app once the letter type is known; 20 questions in `knowledge/questions.yaml`, `python -m scripts.rag_check`):**

| Search | A right page first | in the top 3 | in the top 5 | MRR | English questions, top 3 | German questions, top 3 |
|---|---|---|---|---|---|---|
| Keywords only (BM25) | 9/20 | 12/20 | 13/20 | 0.53 | 5/12 | 7/8 |
| Meaning only (embeddinggemma) | 16/20 | 20/20 | 20/20 | 0.88 | 12/12 | 8/8 |
| Both, merged (used) | 16/20 | 20/20 | 20/20 | 0.90 | 12/12 | 8/8 |

**2. Unfiltered global search across all 289 passages (`topic=None`, no letter-type hint; 30 unseen questions: 15 colloquial English + 15 German):**

| Search | Recall@1 | Recall@3 | English Recall@3 | MRR | Mean query time |
|---|---|---|---|---|---|
| Keywords only (BM25) | 11/30 (36.7 %) | 17/30 (56.7 %) | 3/15 (20.0 %) | 0.48 | 131 ms |
| Meaning only (embeddinggemma) | 26/30 (86.7 %) | 30/30 (100 %) | 15/15 (100 %) | 0.93 | 13.7 ms |
| Both, merged via RRF (used) | 21/30 (70.0 %) | 27/30 (90.0 %) | 12/15 (80.0 %) | 0.82 | 14.5 ms |

MRR (mean reciprocal rank) scores how high the first right page comes: 1.0 means always first, 0.5 means usually second. Without a letter-type filter, merging BM25 with dense embeddings raises overall Recall@3 from 56.7 % to 90.0 % (and English-to-German Recall@3 from 20.0 % to 80.0 %) over keywords alone. Notice that pure dense embeddings (`0.93` MRR) beat the fused ranking (`0.82` MRR) on unfiltered English questions, where German lexical overlap adds noise; BM25 is kept in the app because letter-type filtering removes cross-topic noise and lexical matching anchors exact German statute names (such as `§ 37 SGB X`).

### Background: are the points true and useful?

The 3 made-up letters, each run 3 times. All 3 runs gave the same points, so the counts are per run. Usefulness was judged by hand.

| | Rundfunkbeitrag reminder | Health insurance (family insurance) | Bank (price increase) | Total |
|---|---|---|---|---|
| Points shown | 4 | 2 | 4 | 10 |
| German sentence really on the page | 4/4 | 2/2 | 4/4 | 10/10 |
| English matches the German | 4/4 | 2/2 | 4/4 | 10/10 |
| Useful for this letter | 2 | 1 | 2 | 5/10 |
| Related, but not needed | 2 | 1 | 0 | 3/10 |
| Off-topic | 0 | 0 | 2 | 2/10 |
| Key fact found | yes: no payment leads to an assessment notice | no: the income limit for family insurance | yes: you must agree actively; refusing can lead to cancellation | 2/3 |
| Time | 5 s | 7–10 s | 4 s | about 6 s |

The checks hold: no invented sentence and no wrong translation reached the reader. The weak spot is relevance: half of the points do not really help with the letter, and one key fact was missed although its law is in the collection.

Read this with care: the questions were written knowing the pages, the letters are made up, and usefulness was judged by the developer. It is a sanity check, not a fair test like the final letters above.

### What did not work

Measuring every change also showed what to throw away:

- A third page detector (looking for the brightest area) found the wrong "page" on 11 of 12 real pages it was used on. Removing it raised the average OCR confidence on the real letters from 84.2 to 86.6 and found 14 % more words.
- Telling the model to "list each reference, amount, deadline and action only once" made it find fewer reference numbers (only 5 of 10), so it was removed.
- A second, focused question to the model about each amount marked "pay" or "receive". On the made-up letters it removed every false "pay". On the real build letters it turned a real payment into "information" (asked as yes/no) or mixed up "pay" and "receive" (asked as a choice of the four categories). Missing a real payment is worse than a false alarm, so it was left out.
- Asking for all background points in one answer. The model ended a text with ” instead of " and then wrote ””” until Ollama stopped it. Forbidding curly quotes with a pattern made Ollama ignore the answer format altogether, and a strong repeat penalty broke the JSON. Now the model looks at one passage at a time, a much smaller task.
- Asking the model what a page "means for the reader". It added claims that no page makes, such as advice to put dates in a calendar. Now it only translates the one sentence it picked.
- Taking the best 5 passages as they come. One long page on bank fees filled 4 of the 5 places, and the page on what to do when an account gets more expensive was missed. Now at most 2 passages come from one page.
- Letting the model write the whole reply from the letter's facts. On a made-up letter it repeated the letter's warnings, asked the sender to pay instead of the person, left out the person's reason, and once even "confirmed" the debt. Now plain code writes the key sentences and the model only translates the person's note.

### Known limitations

- **Too many false alarms.** On the final letters, the tool said "action needed" for 7 letters where nothing had to be done (for example SEPA direct debits), and listed 7 dates that are not deadlines (for example a card's validity date).
- **Some amounts are marked "pay" when they are not**: 4 of 6 on the final letters, 2 of 5 on the build letters, and 3 of 4 on the made-up letters, which contain such traps on purpose. No real payment was missed. Check the highlighted quote before you pay anything.
- **Where a time span starts is often wrong**: from receiving the letter, or from its date. On the build letters it was right for only 1 of 2. If you don't enter the date you received the letter, the "safe" date does not depend on it.
- **Background points are not always useful.** Each is a real sentence from a real page, but the small model also picks sentences that do not help with the letter. The collection is small (33 pages), and pages can be out of date: check the date on the page.
- Developed with health insurance, bank and Rundfunkbeitrag letters. Other letters (tax office, Ausländerbehörde, landlord) should work, but have not been measured.
- Very dark, blurry or cut-off photos give poor OCR, and then poor answers.

## Privacy

- Nothing leaves your computer: OCR, the language model and the background search run locally, and the app only listens on `localhost`.
- The background pages are downloaded once by `scripts/fetch_sources.py`, which only asks for the fixed addresses in `knowledge/sources.yaml`, follows each site's robots.txt and sends a generic name. Searching them later happens on your computer.
- Uploaded files are written to a temporary folder that is deleted after reading.
- When the model's answer is unusable, the error message names only the fields and the kind of problem, never letter text, so it is safe to paste into a bug report.
- The evaluation scripts print only scores and field names, never letter content. The tool's full answers are saved locally in `outputs/`, which git ignores, as is `data/`, where real letters live.
- All development was done with made-up letters (`samples/`), whose IBANs start with `DE00`, which no real German IBAN does.

## Measure it on your own letters

Put each letter in its own folder under `data/Letter/` (page files in name order) with an `answers.yaml`:

```yaml
letter_type: broadcasting_fee        # health_insurance | broadcasting_fee | bank | other
sender: Beitragsservice (Beispiel)   # or a list of acceptable names
sender_kind: public_body             # public_body | company
letter_date: 2026-11-20              # YYYY-MM-DD
references:
  - label: Beitragsnummer
    value: "123 456 789"             # in quotes, so YAML keeps it as written
amounts:
  - amount: "55,08"
    category: pay                    # pay | receive | only_if | info
  - amount: "8,00"
    category: only_if
deadlines:
  - kind: relative                   # fixed_date (with date:) | relative
    count: 2
    unit: weeks                      # days | weeks | months
    starts_from: unclear             # receipt | letter_date | unclear
action_needed: true
notes: ""
```

A file that starts with `scope: key_fields` gives only the key fields: no `references`, and only the `pay` and `receive` amounts. Reference numbers and the other amounts are then not scored for that letter.

Then:

```
python -m scripts.make_split                  # splits the letters into build, check and final, once
python -m scripts.draft_answers               # the tool's drafts for the build letters (--set check: check letters)
python -m scripts.prepare_final_answers       # empty key-field answer forms for the final letters
python -m scripts.fill_answers                # fill in a final letter's form, one simple question at a time
python scripts\check_answers.py               # checks every answers.yaml, without showing its content
python -m scripts.evaluate                    # scores the build letters
python -m scripts.evaluate --set check        # scores the check letters
python -m scripts.evaluate --samples          # scores the made-up letters
python -m scripts.evaluate --set final --final --repeat 3   # the final measurement
```

## Development

```
python -m pytest
```

The tests (140 unit and integration tests across 18 modules) use made-up letters and a stand-in for the model, so they run without Ollama. The OCR tests need Tesseract.

| Folder | What is in it |
|---|---|
| `letter_explainer/` | the tool: loading, image cleanup, OCR, extraction, quote matching, checks, deadlines, scoring |
| `app.py` | the Streamlit app |
| `scripts/` | command-line tools: explain one letter, evaluate, check answer files, OCR measurements, diagnostics |
| `samples/` | made-up letters with deliberate traps, and their correct answers |
| `knowledge/` | the list of background pages and the made-up search questions; the downloaded pages and the index are created here |
| `tests/` | the tests |

## Next

- **v2 (done):** deadlines as calendar (.ics) files, reply drafts in German, and background from official pages (RAG).
- **v3:** a Telegram bot or a phone-friendly version.

## License

[GNU AGPL-3.0](LICENSE). The tool uses PyMuPDF, which is licensed under the AGPL.
