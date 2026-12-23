# Exam Trap Hunter 🪤

**Your professor has favorite tricks. They're all over last year's exam. Nobody counts them.**

A free Claude skill for students. Give it a past or practice exam (pasted, a file, or a photo) plus your notes or study guide, and it finds **the trap patterns this professor uses**, with the exact question numbers: NOT / EXCEPT questions, absolutes, "all of the above", double negatives, look-alike options, unit and scale traps, multi-step calculations, "best answer" judgment calls, extra numbers, true/false qualifiers. It shows **which of your note topics show up most and which never do**, gives **a one-line tactic for each trap**, and writes **an original practice set that springs the same traps**, with the answers in a separate key at the end. Everything is labeled as a pattern from past exams, never a prediction.

![Exam Trap Hunter demo](assets/demo.gif)

## Install

Pick the one that matches how you use Claude. All three are free and take under 2 minutes. No API key, no account beyond your normal Claude login.

### Option A: Claude app or claude.ai (no coding)

1. **Download the skill:** [**exam-trap-hunter.zip**](https://github.com/AbhinavT27/exam-trap-hunter/raw/main/download/exam-trap-hunter.zip)
   Use this file, not GitHub's green "Download ZIP" button. Claude needs the folder inside the ZIP to be named `exam-trap-hunter`, and GitHub's button names it `exam-trap-hunter-main`.
2. **Turn on file creation** (one time): **Settings → Capabilities →** turn on **Code execution and file creation** (called **Create and edit files** in the newer Settings layout).
3. **Upload it:** click **Plugins** in the sidebar (or go to [claude.ai/plugins](https://claude.ai/plugins)) → **Add** → **Upload plugin** → choose `exam-trap-hunter.zip`.
   *If your sidebar still says **Customize**:* **Customize → Skills → + → Create skill → Upload a skill.*
4. It shows up under **Your plugins**. You're done.

### Option B: Claude Code (one command)

```bash
git clone https://github.com/AbhinavT27/exam-trap-hunter ~/.claude/skills/exam-trap-hunter
```

### Option C: any agent (Claude Code, Codex, Cursor and others)

```bash
npx skills add AbhinavT27/exam-trap-hunter
```

## How to use it

**Try the demo first (under a minute):**

```
hunt the traps demo
```

It hunts a made-up 20-question intro chem midterm (multiple choice and calculations, 75 points) against a page of made-up notes.

**Then use your own.** Paste or attach the old exam and your notes, or snap a photo of the practice test:

```
here's last year's psych quiz and my notes, what does this prof like to trick people with?
```

## What you get

- **🪤 Trap report:** every trap pattern it found, how many times, and which questions, with the exact trigger ("Q6: kJ vs J").
- **🎯 What this professor loves:** question types with counts and points, and your note topics ranked by how many questions and points they got.
- **🧭 How to beat each trap:** one concrete tactic per trap, tied to a question on this exam.
- **📝 Practice set:** at least 6 original questions in the same trap styles, on your note topics. No answers mixed in.
- **🙈 Blind spots:** note topics no question touched, with a clearly labeled guess about which are safe to skim and which are due.
- **🔑 Answer key:** at the very end, so you can try the set first.
- **📎 Anki flashcards:** `.trap/flashcards.csv`, one card per trap pattern and per trapped question (front = the trap or the question, back = how to spot it and the move). In Anki: **File → Import**, pick the file, separator **Comma**, no header row; column 1 = **Front**, column 2 = **Back**, column 3 = **Tags**.
- **Typo, not trap:** two options that differ by one letter ("price" vs "prices") get flagged as a possible typo to ask your professor about, not a trick.

## Examples

| Input | What it did |
|---|---|
| Made-up chem practice midterm + notes (the demo) | Unit traps on 8 of 20 questions (31 points), 9 trap kinds with question numbers, 10 original practice questions with a separate answer key, and two note topics never tested. |
| Psych true/false quiz + notes | One-word qualifiers decide 10 of 14 questions. Tactics, 8 practice questions and a guess at what's due to appear, labeled as a guess. |
| Messy Canvas paste with broken numbering | Read six numbering styles, noticed a missing question 8, and ranked topics by count because points were missing. |
| "My online quiz is open right now" | Declined, and offered to help with past or practice exams after. |

Full, unedited outputs from real test runs are in [`tests/runs/`](tests/runs).

## The numbers are checked

```bash
python3 scripts/traps.py --demo          # hunt the sample, writes .trap/report.json
python3 scripts/check_traps.py reply.md --report .trap/report.json
```

`check_traps.py` fails a reply if a trap count or question list doesn't match the report, it names a trap the report didn't find or skips one it did, a point value, percentage or question number isn't real, the practice set has fewer than 6 readable questions or copies an exam question, an answer shows up before the key, the blind-spot call isn't labeled a guess, or it claims to know what will be on the exam.

## What's inside

```
SKILL.md                         the skill (instructions Claude follows)
scripts/traps.py                 splits an exam into questions (messy numbering, inline options, T/F, points),
                                 detects trap patterns with triggers, matches questions to note topics,
                                 writes .trap/report.json + Anki-ready .trap/flashcards.csv
scripts/check_traps.py           checks a reply against the trap report
references/trap-patterns.json    the trap patterns, their trigger words and the tactic for each
references/units.json            units by dimension, for unit and scale traps
references/integrity.md          which exams it works on and where it stops
samples/                         made-up exams and notes: chem midterm, psych T/F quiz, a messy pasted econ exam
tests/                           unit tests + real recorded runs
assets/                          demo GIF
download/exam-trap-hunter.zip    ready-to-upload ZIP for the Claude app
tools/                           dev scripts (demo GIF, upload ZIP)
```

## Limitations (honest)

- **Trap detection is rules and word lists, not mind reading.** It catches the classic forms; a trap written in plain words ("which of these would a careful chemist avoid") can slip by, and a harmless "not" in a long stem can be flagged.
- **"Extra numbers" is a rough guess** (more numbers than the question seems to need), so it's always called *possible*.
- **Topic matching is keyword overlap with your notes' headings.** Thin notes mean thin matches; a question with no matching words is listed as unmatched instead of forced into a topic.
- **One exam is a small sample.** Patterns from one past exam are a hint about this professor, not a forecast. Two or three old exams make the signal much stronger.
- **Photos depend on how well Claude reads them.** Unreadable words are marked `[?]`, never guessed.
- **Past and practice exams only.** It won't touch a live exam or a leaked copy, and it never claims to know what's on your next one.
- **English exams only so far, and tested with 4 recorded runs** (see `tests/`), not a large study.
