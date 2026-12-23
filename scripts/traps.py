#!/usr/bin/env python3
"""Hunt the traps in a past or practice exam: question types, trap patterns (with the exact trigger and question
numbers), which note topics show up most and which never do.

Usage:
  python3 scripts/traps.py --exam exam.txt [--notes notes.txt]     # writes .trap/report.json + flashcards.csv, prints a digest
  python3 scripts/traps.py --demo                                   # made-up chem midterm + notes

Exam text it reads: questions numbered "1." "1)" "Q1" "Question 1:" "(1)" "1 -"; options "A)" "a." "(a)" on their
own lines or several on one line; true/false ("True or False:", "T / F", a True/False section); point values like
"(5 pts)" "[3 marks]" or a section header "(3 pts each)". Page headers, name lines and answer blanks are skipped.
Notes: Markdown headings, ALL CAPS lines, "Unit 2: ..." or short "Topic:" lines; the lines under each are its terms.
Standard library only.
"""
import argparse
import csv
import json
import math
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"
PATTERNS = json.loads((REF / "trap-patterns.json").read_text(encoding="utf-8"))
UNITS = json.loads((REF / "units.json").read_text(encoding="utf-8"))
PAT = PATTERNS["patterns"]
WORDS = PATTERNS["words"]
PATTERN_ORDER = list(PAT)
TYPE_LABELS = {"multiple_choice": "Multiple choice", "true_false": "True/false", "calculation": "Calculation",
               "short_answer": "Short answer"}

STOP = set("""a an the and or of to in on for with by is are be as at that this it its from into each every any some not no
which what when where who whom whose why how than then also more most very well can could would should will shall may might
does do did done has have had was were been being if so such these those there their they them you your yours i we our us he
she his her one two three following statement statements true false correct incorrect best example examples question questions
answer answers explain describe give find calculate compute determine show work value amount about after before during while
because between both only all none above below other same different many much use used using given result results likely
least except""".split())

# ---------- small helpers ----------


class TrapError(ValueError):
    pass


def stem_word(w):
    w = w.lower().strip("'’").replace("’", "'")
    if w.endswith("'s"):
        w = w[:-2]
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 4 and re.search(r"(ss|x|z|ch|sh)es$", w):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    if len(w) > 6 and w.endswith("ing"):
        w = w[:-3]
    elif len(w) > 5 and w.endswith("ed"):
        w = w[:-2]
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def tokens(text):
    out = []
    for w in re.findall(r"[A-Za-z][A-Za-z0-9'’-]*", text):
        lw = w.lower()
        if lw in STOP:
            continue
        if len(lw) < 3:
            if len(w) == 2 and w[0].islower() and w[1].isupper():  # pH, pK
                out.append(lw)
            continue
        for part in lw.split("-"):
            if len(part) >= 3 and part not in STOP:
                out.append(stem_word(part))
    return out


def norm_text(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9%.$ ]+", " ", s.lower())).strip()


def similarity(a, b):
    return SequenceMatcher(None, norm_text(a), norm_text(b)).ratio()


# ---------- units and numbers ----------

UNIT_MAP = {}  # spelling -> (dimension, canonical)
for dim, canon in UNITS["dimensions"].items():
    for c, spellings in canon.items():
        for s in spellings:
            UNIT_MAP[s] = (dim, c)
STANDALONE = sorted(UNITS["standalone"], key=len, reverse=True)
SUPER = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻", "0123456789-")
NUM_RX = re.compile(
    r"(?<![A-Za-z\d.^⁻_])(?P<cur>\$)?(?P<n>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"(?:\s*(?:x|×|\*)\s*10\s*(?:\^|\*\*)?\s*(?P<exp>[-−⁻]?[\d⁰¹²³⁴⁵⁶⁷⁸⁹]+))?"
    r"(?:\s*(?P<unit>°\s?[CF]|º[CF]|%|mm Hg|[A-Za-zµ][A-Za-z0-9µ/·°^³²\-]*))?")


def unit_of(token):
    """Map a unit token to (dimension, canonical). Compound units like g/mol become their own dimension."""
    if not token:
        return None
    t = token.strip().rstrip(".,;:)")
    t = re.sub(r"^°\s+", "°", t)
    if t in UNIT_MAP:
        return UNIT_MAP[t]
    if "/" in t or "·" in t:
        return ("compound:" + t, t)
    low = t.lower()
    for s, v in UNIT_MAP.items():
        if len(s) > 2 and s.lower() == low:
            return v
    return None


def quantities(text):
    """Numbers in a question with their units. Equation coefficients (the 2 in '2 H2O') and formula digits are skipped."""
    out = []
    for m in NUM_RX.finditer(text):
        raw_n = m.group("n").replace(",", "")
        try:
            val = float(raw_n)
        except ValueError:
            continue
        if m.group("exp"):
            try:
                val *= 10 ** int(m.group("exp").translate(SUPER).replace("−", "-"))
            except ValueError:
                pass
        unit_tok = m.group("unit")
        u = unit_of(unit_tok) if unit_tok else None
        after = text[m.end("n"):m.end("n") + 12]
        if not u and unit_tok and re.match(r"\s*[A-Z][a-z]?\d", after):
            continue  # '2 O2', '2 H2O': a coefficient, not a quantity
        if m.group("cur"):
            u = ("money", "$")
        dim, canon = u if u else ("count", None)
        raw = (m.group("cur") or "") + m.group("n") + (f" {unit_tok}" if u and unit_tok and not m.group("cur") else "")
        if not u and unit_tok and unit_tok.lower() in ("units", "items", "workers", "people", "students", "cars", "trials"):
            raw += " " + unit_tok
        out.append({"value": val, "raw": raw.replace(" %", "%"), "dim": dim, "unit": canon})
    return out


def standalone_units(text):
    found = []
    for s in STANDALONE:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(s)}(?![A-Za-z0-9])", text):
            u = UNIT_MAP.get(s) or unit_of(s)
            if u:
                found.append(u)
    return found


def digits_sig(v):
    s = f"{abs(v):.10g}".replace(".", "").lstrip("0").rstrip("0")
    return s


# ---------- exam parsing ----------

Q_RXS = [
    re.compile(r"^\s*(?:question|q)\s*\.?\s*#?\s*(\d{1,3})\s*(?:[.):\-–]|(?=\s)|$)\s*(.*)$", re.I),
    re.compile(r"^\s*\((\d{1,3})\)\s*(.*)$"),
    re.compile(r"^\s*#?(\d{1,3})\s*[.)\]:](?!\d)\s*(.*)$"),
    re.compile(r"^\s*(\d{1,3})\s+[-–]\s+(.*)$"),
]
BONUS_RX = re.compile(r"^\s*(bonus|extra credit)\s*(?:question)?\s*[:.)\-–]?\s*(.*)$", re.I)
OPT_RX = re.compile(r"^\s*(?:\(([A-Ha-h])\)|([A-Ha-h])\s*[.)\]:])\s+(.*)$")
INLINE_OPT_RX = re.compile(r"(?:(?<=\s)|^)(?:\(([A-Ha-h])\)|([A-Ha-h])[.)])\s+")
PTS_RX = re.compile(r"[\(\[]\s*(\d+(?:\.\d+)?)\s*(?:pts?|points?|marks?)\.?\s*(each)?\s*[\)\]]", re.I)
PTS_TAIL_RX = re.compile(r"(?:^|\s)[-–(]?\s*(\d+(?:\.\d+)?)\s*(?:pts?|points?|marks?)\.?\s*(each)?\s*\)?\s*$", re.I)
TF_RX = re.compile(r"^\s*true\s*(?:or|/)\s*false\s*[:.\-–]?\s*|^\s*\(?T\s*/\s*F\)?\s*[:.\-–]\s*|\(\s*T\s*/?\s*F\s*\)|\s+T\s*/\s*F\s*\.?\s*$|\s+T\s+F\s*$|"
                   r"\s+true\s*/\s*false\s*\.?\s*$", re.I)
HEADER_RX = re.compile(r"^\s*(?:part|section|unit)\s+(?:[ivx]+|\d+|[a-f])\b|^\s*(?:multiple[- ]choice|true\s*(?:or|/)?\s*false|"
                       r"short[- ]answer|calculations?|free[- ]response|problems?|matching|fill[- ]in[- ]the[- ]blanks?|essay)\b", re.I)
JUNK_RX = re.compile(r"^\s*(?:page\s+\d+(?:\s*(?:of|/)\s*\d+)?|name\s*[:_]|id\s*[:#_]|student id|date\s*:|"
                     r"answer\s*:?\s*_*\s*$|_{4,}\s*$|-{4,}\s*$|\(?continued\)?|turn over|end of (?:exam|quiz|test))", re.I)
PAGE_RX = re.compile(r"\bpage\s+\d+\s*(?:of|/)\s*\d+\b", re.I)
TOTAL_RX = re.compile(r"^\s*total\s*[:=]?\s*(\d+(?:\.\d+)?)\s*(?:pts?|points?|marks?)?\s*$", re.I)
TAG_RX = re.compile(r"^\s*[\[(]([^\])]{2,60})[\])]\s*")


def match_question(line):
    for rx in Q_RXS:
        m = rx.match(line)
        if m:
            return m.group(1), m.group(2)
    m = BONUS_RX.match(line)
    if m and (m.group(2) or "").strip():
        return "Bonus", m.group(2)
    return None


def split_inline_options(text, expected="A"):
    """'Which? (a) x (b) y (c) z' -> ('Which?', [('A','x'),...]). Needs >= 2 markers in order from `expected`."""
    marks = [(m.start(), m.end(), (m.group(1) or m.group(2)).upper()) for m in INLINE_OPT_RX.finditer(text)]
    seq, want = [], expected
    for s, e, letter in marks:
        if letter == want:
            seq.append((s, e, letter))
            want = chr(ord(want) + 1)
    if len(seq) < 2:
        return text, []
    stem = text[:seq[0][0]].strip()
    opts = []
    for i, (s, e, letter) in enumerate(seq):
        end = seq[i + 1][0] if i + 1 < len(seq) else len(text)
        opts.append((letter, text[e:end].strip()))
    return stem, opts


def take_points(text):
    m = PTS_RX.search(text)
    if m:
        return float(m.group(1)), bool(m.group(2)), (text[:m.start()] + " " + text[m.end():]).strip()
    m = PTS_TAIL_RX.search(text)
    if m:
        return float(m.group(1)), bool(m.group(2)), text[:m.start()].strip()
    return None, False, text


def unflatten(text):
    """A paste that lost its line breaks ('1. ... A) ... 2. ...'): put each question number back on its own line,
    but only when the numbers run 1, 2, 3 in order."""
    t = text.replace("\r\n", "\n").replace("\r", "\n")
    if sum(1 for l in t.split("\n") if match_question(l)) >= 2:
        return t
    marks, want = [], 1
    for m in re.finditer(r"(?:(?<=\s)|^)(?:Q\s*)?(\d{1,3})[.)]\s+(?=\S)", t):
        if int(m.group(1)) == want:
            marks.append(m.start())
            want += 1
    if len(marks) < 2:
        return t
    for pos in reversed(marks):
        t = t[:pos].rstrip(" ") + "\n" + t[pos:]
    return t


def parse_exam(text):
    lines = unflatten(text).replace("\t", "    ").split("\n")
    if not any(l.strip() for l in lines):
        raise TrapError("the exam is empty")
    preamble, questions, warnings = [], [], []
    cur, section, section_pts, section_tf, pending_ctx, stated_total = None, None, None, False, [], None
    first = next((l.strip() for l in lines if l.strip()), "")
    page_header = re.sub(r"\s+", " ", PAGE_RX.sub(" ", first)).strip() if PAGE_RX.search(first) else None

    def new_q(label, rest, raw):
        nonlocal cur
        pts, _, rest = take_points(rest)
        rest = re.sub(r"^\s*question\s+\d+\s*[:.)\-–]?\s*", "", rest, flags=re.I)
        tag = None
        tm = TAG_RX.match(rest)
        if tm and not re.match(r"^[A-Ha-h]$", tm.group(1).strip()) and not re.search(r"\d", tm.group(1)):
            tag, rest = tm.group(1).strip(), rest[tm.end():]
        from_section = pts is None and section_pts is not None
        cur = {"label": label, "stem": rest.strip(), "options": [], "points": pts if pts is not None else section_pts,
               "points_from_section": from_section, "section": section,
               "section_tf": section_tf, "context": " ".join(pending_ctx).strip(), "tag": tag, "raw_numbering": raw}
        pending_ctx.clear()
        questions.append(cur)
        stem, opts = split_inline_options(cur["stem"])
        if opts:
            cur["stem"], cur["options"] = stem, [{"letter": l, "text": t} for l, t in opts]

    for line in lines:
        s = line.strip()
        if not s:
            continue
        if JUNK_RX.match(s):
            continue
        if PAGE_RX.search(s) and not match_question(line):
            if questions:
                continue  # a repeated page header or footer
            s = PAGE_RX.sub(" ", s).strip()
            if not s:
                continue
        if questions and page_header and re.sub(r"\s+", " ", s) == page_header:
            continue
        tm = TOTAL_RX.match(s)
        if tm:
            stated_total = float(tm.group(1))
            continue
        q = match_question(line)
        if q and not (cur and cur["options"] and OPT_RX.match(line) and not re.match(r"^\s*\(?\d", line)):
            label, rest = q
            raw = line.strip()[:max(1, len(line.strip()) - len(rest.strip()))].strip() if rest.strip() else line.strip()
            new_q(label, rest, raw)
            continue
        om = OPT_RX.match(line)
        if cur is not None and om:
            letter = (om.group(1) or om.group(2)).upper()
            expected = chr(ord("A") + len(cur["options"]))
            if letter == expected:
                body = om.group(3).strip()
                rest_stem, more = split_inline_options(f"{letter}) {body}", letter)
                if more:
                    cur["options"] += [{"letter": l, "text": t} for l, t in more]
                else:
                    cur["options"].append({"letter": letter, "text": body})
                continue
        if HEADER_RX.match(s) and len(s.split()) <= 10 and "?" not in s and "___" not in s:
            section = s
            pts, each, _ = take_points(s)
            section_pts = pts if pts is not None else None
            section_tf = bool(re.search(r"true\s*(?:or|/)?\s*false|\bT\s*/\s*F\b", s, re.I))
            cur = None
            continue
        if cur is None:
            if questions:
                pending_ctx.append(s)
            else:
                preamble.append(s)
            continue
        if cur["options"]:
            if line[:1].isspace():
                cur["options"][-1]["text"] = (cur["options"][-1]["text"] + " " + s).strip()
            else:
                pending_ctx.append(s)
                cur = None
            continue
        cur["stem"] = (cur["stem"] + " " + s).strip()
        stem, opts = split_inline_options(cur["stem"])
        if opts:
            cur["stem"], cur["options"] = stem, [{"letter": l, "text": t} for l, t in opts]
    return preamble, questions, warnings, stated_total


def numbering_style(raw):
    return re.sub(r"\d+", "N", (raw or "").lower())


def fold_numbered_options(qs):
    """Options numbered (1) (2) (3) (4) under a question numbered another way ('1.'): fold them back into options."""
    out, i = [], 0
    while i < len(qs):
        q = qs[i]
        out.append(q)
        j = i + 1
        if not q["options"]:
            run = []
            while j < len(qs) and qs[j]["label"] == str(len(run) + 1) and not qs[j]["options"] \
                    and numbering_style(qs[j]["raw_numbering"]) != numbering_style(q["raw_numbering"]) \
                    and len(qs[j]["stem"]) <= 100 and "?" not in qs[j]["stem"] and qs[j]["section"] == q["section"]:
                run.append(qs[j])
                j += 1
            if 2 <= len(run) <= 8:
                q["options"] = [{"letter": chr(ord("A") + k), "text": r["stem"]} for k, r in enumerate(run)]
                q["options_were_numbered"] = True
                i = j
                continue
        i += 1
    return out


def parse_exam_full(text):
    """parse_exam plus true/false detection and numbering checks."""
    preamble, qs, warnings, stated_total = parse_exam(text)
    qs = fold_numbered_options(qs)
    if not qs:
        raise TrapError("couldn't find numbered questions. Paste the exam with its question numbers (1. / Q1 / (1)) "
                        "and options on their own lines (A) ... B) ...)")
    for q in qs:
        # T/F markers inside the stem
        tf = False
        new_stem, n = TF_RX.subn(" ", q["stem"])
        if n:
            tf, q["stem"] = True, new_stem.strip()
        opts = [o["text"].strip().lower().rstrip(".") for o in q["options"]]
        if opts and set(opts) <= {"true", "false", "t", "f"} and len(opts) == 2:
            tf, q["options"] = True, []
        if not q["options"] and q["section_tf"]:
            tf = True
        q["tf"] = tf
    # numbering
    labels = [q["label"] for q in qs]
    if len(set(labels)) != len(labels):
        dup = sorted({l for l in labels if labels.count(l) > 1}, key=lambda x: (len(x), x))
        warnings.append(f"question numbers repeat ({', '.join(dup)}); I numbered all {len(qs)} questions 1-{len(qs)} in the order they appear")
        idents = [re.match(r"^\s*(?:part|section)\s+([ivx]+|\d+|[a-f])\b", q["section"] or "", re.I) for q in qs]
        part_labels = [f"{m.group(1).upper()}{q['label']}" if m else None for m, q in zip(idents, qs)]
        if all(part_labels) and len(set(part_labels)) == len(qs):
            warnings[-1] = f"question numbers restart in each part; labeled them by part ({', '.join(part_labels[:4])}...)"
            for q, pl in zip(qs, part_labels):
                q["printed"], q["label"] = q["label"], pl
        else:
            for i, q in enumerate(qs, 1):
                q["printed"] = q["label"]
                q["label"] = str(i)
    nums = [int(l) for l in (q["label"] for q in qs) if l.isdigit()]
    if nums:
        missing = [n for n in range(min(nums), max(nums) + 1) if n not in nums]
        if missing and len(missing) <= 10:
            warnings.append("no question " + ", ".join(f"Q{n}" for n in missing) + " (skipped in the numbering, or it didn't paste)")
        if nums != sorted(nums):
            warnings.append("question numbers are out of order; kept the printed numbers")
    seen_styles = {}
    for q in qs:
        raw = q.get("raw_numbering") or ""
        seen_styles.setdefault(re.sub(r"\d+", "N", raw.lower()), raw)
    if len(seen_styles) > 1:
        warnings.append("mixed numbering styles (" + ", ".join(f'"{v}"' for v in list(seen_styles.values())[:6])
                        + "); read them all as question numbers")
    for q in qs:  # point values that sit on a wrapped line
        if q["points"] is None or q.get("points_from_section"):
            pts, _, rest = take_points(q["stem"])
            if pts is not None:
                q["points"], q["stem"], q["points_from_section"] = pts, rest, False
    title = next((p for p in preamble if len(p) > 3 and not re.match(r"^(instructions|directions)\b", p, re.I)), "your exam")
    title = re.split(r"\s{3,}", title)[0].strip(" -:")
    return title, qs, warnings, stated_total


# ---------- classification and trap detection ----------

def wordlist_rx(words, flags=re.I):
    alt = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return re.compile(rf"(?<![A-Za-z'-]){'(?:' + alt + ')'}(?![A-Za-z'-])", flags)


NEG_STRONG_RX = re.compile(r"\b(" + "|".join(WORDS["negation_strong"]) + r")\b")
NEG_STEM_RX = re.compile(r"\b(" + "|".join(WORDS["negation_stem"]) + r")\b|\bwhich\b[^?]{0,60}?\b(?:is|are|was|were|would|does|do|did|could|can|will|should)(?:n't| not)\b", re.I)
NEG_TOKEN_RX = wordlist_rx(WORDS["negation_tokens"])
ABS_RX = wordlist_rx(WORDS["absolutes"])
HEDGE_RX = wordlist_rx(WORDS["hedges"])
JUDGE_RX = wordlist_rx(WORDS["judgment"])
CALC_RX = wordlist_rx(WORDS["calc_verbs"])
STEP_RX = wordlist_rx(WORDS["step_words"])
ABOVE_RX = re.compile(r"\b(?:all|none|neither|both) of the (?:above|choices|options|answers)\b|\bboth\s+\(?[A-H]\)?\s+and\s+\(?[A-H]\)?|"
                      r"\b[A-H]\s*(?:,\s*[A-H]\s*)*,?\s*and\s+[A-H]\s+only\b|\bneither\s+\(?[A-H]\)?\s+nor\s+\(?[A-H]\)?", re.I)
SAFE_ALL_RX = re.compile(r"\b(?:all|none|each|every one) of the (?:following|above|choices|options|answers)\b|\bwhich of the following\b", re.I)


def classify(q):
    stem = q["stem"]
    qty = quantities(stem)
    q["quantities"] = qty
    opt_nums = [quantities(o["text"]) for o in q["options"]]
    numeric_opts = sum(1 for o, n in zip(q["options"], opt_nums) if n and re.match(r"^\s*[$\-.\d]", o["text"]))
    has_units = any(x["dim"] not in ("count",) for x in qty) or bool(standalone_units(stem))
    calc = bool(qty) and (bool(CALC_RX.search(stem)) or has_units or len(qty) >= 2)
    if q["options"] and numeric_opts >= max(2, len(q["options"]) // 2) and (qty or CALC_RX.search(stem)):
        calc = True
    if q["tf"]:
        t = "true_false"
        calc = False
    elif len(q["options"]) >= 2:
        t = "multiple_choice"
    elif calc:
        t = "calculation"
    else:
        t = "short_answer"
    q["type"], q["calc"] = t, calc
    return q


def detect(q):
    """Return {pattern_id: trigger text} for one parsed question."""
    stem, opts = q["stem"], [o["text"] for o in q["options"]]
    hits = {}
    neg_tokens = NEG_TOKEN_RX.findall(stem)

    # negation
    if q["type"] == "true_false":
        if neg_tokens:
            hits["negation"] = neg_tokens[0]
    else:
        m = NEG_STRONG_RX.search(stem) or NEG_STEM_RX.search(stem)
        if m:
            hits["negation"] = m.group(0).strip()
    # double negative: two negations in the stem, or a negative stem + a negated option
    if len(neg_tokens) >= 2:
        hits["double_negative"] = " + ".join(neg_tokens[:2])
    elif "negation" in hits and q["options"]:
        for o in q["options"]:
            ot = NEG_TOKEN_RX.findall(o["text"])
            if ot and not ABOVE_RX.search(o["text"]):
                hits["double_negative"] = f"{hits['negation']} in the question + '{ot[0]}' in option {o['letter']}"
                break
    # absolutes and true/false qualifiers
    if q["type"] == "true_false":
        quals = [w.lower() for w in ABS_RX.findall(stem) + HEDGE_RX.findall(stem)]
        if quals:
            hits["tf_qualifier"] = ", ".join(dict.fromkeys(quals))
    else:
        found = []
        for where, txt in [("question", stem)] + [(f"option {o['letter']}", o["text"]) for o in q["options"]]:
            clean = SAFE_ALL_RX.sub(" ", ABOVE_RX.sub(" ", txt))
            if where == "question" and q["calc"]:
                continue  # 'burns completely' in a calculation is a condition, not a trap
            for w in ABS_RX.findall(clean):
                found.append(f"'{w.lower()}' ({where})")
        if found:
            hits["absolute"] = ", ".join(dict.fromkeys(found))
    # all / none of the above
    for o in q["options"]:
        m = ABOVE_RX.search(o["text"])
        if m:
            hits["above_options"] = f"{o['letter']}) {o['text'].strip()}"
            break
    # look-alike options (a tiny edit with nothing pointing to a deliberate trap is a possible typo, not a trap)
    pair = lookalike_pair(q)
    if pair and not possible_typo(q, pair):
        hits["near_duplicate"] = f"options {pair[1]} and {pair[2]} are {round(pair[0] * 100)}% alike"
    # unit / scale
    unit_trig = unit_trap(q)
    if unit_trig:
        hits["unit_scale"] = unit_trig
    # judgment
    m = JUDGE_RX.search(stem)
    if m and q["type"] != "true_false":
        hits["judgment"] = m.group(0)
    # multi-step and extra info (calculations only)
    qty = q["quantities"]
    if q["calc"]:
        sm = STEP_RX.search(stem)
        if len(qty) >= 3 or sm:
            hits["multi_step"] = f"{len(qty)} numbers given" + (f", '{sm.group(0)}'" if sm else "")
        by_dim = {}
        for x in qty:
            by_dim.setdefault(x["dim"], []).append(x["raw"])
        crowded = [(d, v) for d, v in by_dim.items() if len(v) >= 3]
        if crowded or (len(qty) >= 5 and len(qty) > len(by_dim) + 2):
            d, v = crowded[0] if crowded else ("", [x["raw"] for x in qty])
            hits["extra_info"] = f"{len(qty)} numbers for {len(by_dim)} kinds of quantity" + (f" ({', '.join(v)})" if crowded else "")
    return hits


def lookalike_pair(q):
    """(ratio, letter, letter, text, text) for the most alike pair of word options at 85%+, or None."""
    text_opts = [o for o in q.get("options") or [] if len(o["text"]) >= 8 and not re.match(r"^\s*[$\-.\d]", o["text"])]
    best = None
    for i in range(len(text_opts)):
        for j in range(i + 1, len(text_opts)):
            r = similarity(text_opts[i]["text"], text_opts[j]["text"])
            if r >= 0.85 and (best is None or r > best[0]):
                best = (r, text_opts[i]["letter"], text_opts[j]["letter"], text_opts[i]["text"], text_opts[j]["text"])
    return best


def edit_distance(a, b):
    """Optimal string alignment distance (insert, delete, substitute, swap two neighbours)."""
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        d[i][0] = i
    for j in range(len(b) + 1):
        d[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[len(a)][len(b)]


# small edits that change the meaning, so they ARE the trap: negation prefixes, opposite prefixes and
# suffixes (hypo/hyper, sulfite/sulfate, lactase/lactose) and classic confusable words
TYPO_NEG_PREFIX = ("un", "in", "im", "il", "ir", "non", "dis", "mis", "a", "an", "anti", "de")
TYPO_PREFIX_PAIRS = [("hypo", "hyper"), ("intra", "inter"), ("endo", "exo"), ("pre", "post"), ("sub", "super"),
                     ("homo", "hetero"), ("micro", "macro"), ("ana", "cata"), ("in", "ex"), ("im", "ex"), ("over", "under"),
                     ("hyp", "hyper"), ("mono", "poly"), ("uni", "bi"), ("bi", "tri"), ("an", "cat")]
TYPO_SUFFIX_PAIRS = [("ite", "ate"), ("ous", "ic"), ("ide", "ate"), ("ide", "ite"), ("ase", "ose"), ("ine", "ide"),
                     ("ane", "ene"), ("ene", "yne"), ("ane", "yne"), ("ol", "al"), ("er", "est")]
TYPO_CONFUSABLE = {frozenset(p) for p in [("affect", "effect"), ("accept", "except"), ("than", "then"), ("there", "their"),
                   ("lose", "loose"), ("principal", "principle"), ("complement", "compliment"), ("cite", "site"),
                   ("weather", "whether"), ("allusion", "illusion"), ("elicit", "illicit"), ("adverse", "averse"),
                   ("discreet", "discrete"), ("ensure", "insure"), ("emigrate", "immigrate"), ("eminent", "imminent"),
                   ("prostate", "prostrate"), ("ileum", "ilium"), ("anion", "cation"), ("venous", "venus"),
                   ("efferent", "afferent"), ("dependent", "independent"), ("explicit", "implicit"), ("ascent", "assent"),
                   ("raise", "rise"), ("lay", "lie"), ("fewer", "less"), ("absorb", "adsorb"), ("absorption", "adsorption"),
                   ("mitosis", "meiosis")]}
TYPO_DELIBERATE_RX = re.compile(r"\b(?:spell(?:ed|ing|t)?|misspell\w*|singular|plural|grammatical\w*|correct (?:form|word|term)|typo)\b", re.I)


def meaningful_edit(w1, w2):
    """True when a small word change changes the meaning (so it is a real look-alike trap)."""
    if re.search(r"\d", w1 + w2) or min(len(w1), len(w2)) <= 3 and not (w1 + "s" == w2 or w2 + "s" == w1):
        return True
    if frozenset((w1, w2)) in TYPO_CONFUSABLE:
        return True
    for a, b in ((w1, w2), (w2, w1)):
        if any(b == p + a for p in TYPO_NEG_PREFIX):
            return True
        for p1, p2 in TYPO_PREFIX_PAIRS + [(y, x) for x, y in TYPO_PREFIX_PAIRS]:
            if a.startswith(p1) and b.startswith(p2) and a[len(p1):] == b[len(p2):]:
                return True
        for s1, s2 in TYPO_SUFFIX_PAIRS + [(y, x) for x, y in TYPO_SUFFIX_PAIRS]:
            if a.endswith(s1) and b.endswith(s2) and a[:-len(s1)] == b[:-len(s2)] and len(a) - len(s1) >= 2:
                return True
    return False


def possible_typo(q, pair=None):
    """'options B and C differ only by ...' when two look-alike options differ by a tiny edit (one word, 1-2 letters,
    e.g. a plural or a misspelling) and nothing in the question points to a deliberate trap. Otherwise None."""
    pair = pair or lookalike_pair(q)
    if not pair:
        return None
    _, la, lb, ta, tb = pair
    if TYPO_DELIBERATE_RX.search(q.get("stem", "")):
        return None
    def words(t):
        return [w for w in (x.strip(".") for x in norm_text(t).split()) if w]

    def one_word_diff(x, y):
        ops = [op for op in SequenceMatcher(None, x, y).get_opcodes() if op[0] != "equal"]
        if len(ops) == 1 and ops[0][0] == "replace" and ops[0][2] - ops[0][1] == 1 and ops[0][4] - ops[0][3] == 1:
            return ops[0][1], x[ops[0][1]], y[ops[0][3]]
        return None

    wa, wb = words(ta), words(tb)
    if wa == wb:
        return f"options {la} and {lb} say the same thing"
    diff = one_word_diff(wa, wb)
    if not diff:
        return None
    pos, w1, w2 = diff
    if edit_distance(w1, w2) > 2 or meaningful_edit(w1, w2):
        return None
    # a third option that changes the same word (price / prices / priced) makes it a deliberate set, not a slip
    for o in q.get("options") or []:
        if o["letter"] in (la, lb):
            continue
        other = one_word_diff(wa, words(o["text"]))
        if other and other[0] == pos:
            return None
    return f"options {la} and {lb} differ only by '{w1}' vs '{w2}'"


def unit_trap(q):
    allq = q["stem"] + " " + " ".join(o["text"] for o in q["options"])
    units = {}
    for x in quantities(allq):
        if x["unit"] and not x["dim"].startswith("compound:") and x["dim"] not in ("money", "count"):
            units.setdefault(x["dim"], []).append(x["unit"])
    for dim, canon in standalone_units(allq):
        if not dim.startswith("compound:"):
            units.setdefault(dim, []).append(canon)
    for c, (dim, implied) in UNITS["implies"].items():
        if c in units.get("concentration", []) and units.get(dim):
            if any(u != implied for u in units[dim]):
                return f"{'/'.join(sorted(set(u for u in units[dim] if u != implied)))} vs {c} (mol per {implied})"
    for dim, us in units.items():
        uniq = list(dict.fromkeys(us))
        if len(uniq) >= 2 and dim != "percent":
            return " vs ".join(uniq[:3])
    # °C in a gas-law question: needs kelvin
    if "°C" in units.get("temperature", []) and "K" not in units.get("temperature", []) and \
            any(re.search(rf"\b{w}", allq, re.I) for w in UNITS["gas_words"]):
        return "°C given, gas laws need kelvin"
    # percent vs decimal
    pct = [x["value"] for x in quantities(allq) if x["dim"] == "percent"]
    decs = [x["value"] for o in q["options"] for x in quantities(o["text"]) if x["dim"] != "percent"]
    for p in pct:
        for dv in decs:
            if abs(dv - p / 100) < 1e-9 and p != 0:
                return f"percent vs decimal ({p:g}% vs {dv:g})"
    if re.search(r"\bpercent\b|%", allq, re.I) and re.search(r"\bdecimal\b", allq, re.I):
        return "percent vs decimal"
    # options that differ only by a power of ten
    vals = []
    for o in q["options"]:
        qs_ = quantities(o["text"])
        if len(qs_) == 1 and qs_[0]["value"] != 0:
            vals.append((o["letter"], qs_[0]))
    for i in range(len(vals)):
        for j in range(i + 1, len(vals)):
            a, b = vals[i][1], vals[j][1]
            if digits_sig(a["value"]) == digits_sig(b["value"]) and a["value"] != b["value"]:
                k = math.log10(b["value"] / a["value"])
                if abs(k - round(k)) < 1e-6 and 1 <= abs(round(k)) <= 6:
                    return f"options differ by a power of ten ({a['raw']} vs {b['raw']})"
    return None


# ---------- notes and topics ----------

HEAD_MD = re.compile(r"^\s*#{1,6}\s+(.+?)\s*#*\s*$")
HEAD_UNIT = re.compile(r"^\s*(?:unit|chapter|ch\.?|week|lecture|topic|module|section)\s*\d+\s*[:.\-–]?\s*(.+)$", re.I)


def parse_notes(text):
    lines = [l.rstrip() for l in text.replace("\r\n", "\n").split("\n")]
    if not any(l.strip() for l in lines):
        return []
    md = [l for l in lines if HEAD_MD.match(l)]
    if len(md) >= 2:
        md_levels = [len(re.match(r"^\s*(#+)", l).group(1)) for l in md]
        top = min(md_levels)
        # the single top-level heading is usually the file title: use the next level down
        use = top + 1 if md_levels.count(top) == 1 and any(x > top for x in md_levels) else top
    topics, cur = [], None

    def is_heading(l):
        s = l.strip()
        if not s:
            return None
        if len(md) >= 2:
            m = HEAD_MD.match(l)
            if m and len(re.match(r"^\s*(#+)", l).group(1)) == use:
                return m.group(1)
            return None
        m = HEAD_UNIT.match(s)
        if m and len(s.split()) <= 10:
            return s
        letters = re.sub(r"[^A-Za-z]", "", s)
        if len(letters) >= 4 and letters.isupper() and len(s.split()) <= 8:
            return s
        if s.endswith(":") and len(s.split()) <= 6 and not s.startswith(("-", "*", "•")):
            return s
        return None

    for l in lines:
        h = is_heading(l)
        if h:
            name = re.sub(r"^\s*(?:unit|chapter|ch\.?|week|lecture|topic|module|section)\s*\d+\s*[:.\-–]?\s*", "", h, flags=re.I)
            name = name.strip(" :#-–")
            if name.isupper():
                name = name.title().replace(" And ", " and ").replace(" Of ", " of ").replace(" Vs ", " vs ")
            cur = {"topic": name, "lines": []}
            topics.append(cur)
        elif l.strip() and cur is not None:
            cur["lines"].append(l.strip(" -*•\t"))
    if not topics:  # no headings: every line is a topic
        for l in lines:
            s = l.strip(" -*•\t")
            if len(s) > 2:
                topics.append({"topic": " ".join(s.split()[:6]), "lines": [s]})
    for t in topics:
        w = {}  # a term's weight = where it shows up: heading 3, a defined term 2, anywhere under the heading 1 (+0.25 per repeat)
        for tok in tokens(t["topic"]):
            w[tok] = 3
        for line in t["lines"]:
            defined = re.split(r"\s*(?::|=|->|→|\s-\s)\s*", line, maxsplit=1)[0] if re.search(r":|=|->|→|\s-\s", line) else ""
            for tok in set(tokens(defined)):
                w[tok] = max(w.get(tok, 0), 2)
            for tok in set(tokens(line)):
                w[tok] = min(max(w.get(tok, 0), 1) + (0.25 if tok in w else 0), 3.5)
        t["weights"] = w
    df = {}
    for t in topics:
        for tok in t["weights"]:
            df[tok] = df.get(tok, 0) + 1
    for t in topics:
        t["weights"] = {k: round(v / df[k], 3) for k, v in t["weights"].items()}
        del t["lines"]
    return topics


def topic_tokens(stem, extra=""):
    """Tokens of a question, weighted: the ask and the options count fully; given data (in parentheses, after the
    first '?' of the stem, or a shared passage) counts half."""
    main = re.sub(r"\([^)]*\)", " ", stem)
    if "?" in main.rstrip(" ?"):
        main = main.split("?", 1)[0]
    w = {k: 0.5 for k in tokens(stem + " " + extra)}
    w.update({k: 1.0 for k in tokens(main)})
    return w


def match_topic(stem, topics, options="", context="", min_score=1.0):
    toks = topic_tokens(stem, context)
    for k in tokens(options):
        toks[k] = 1.0
    scored = []
    for t in topics:
        s = sum(t["weights"].get(k, 0) * f for k, f in toks.items())
        if s > 0:
            scored.append((s, t["topic"]))
    if not scored:
        return None, 0
    scored.sort(key=lambda x: -x[0])
    if scored[0][0] < min_score:
        return None, round(scored[0][0], 2)
    return scored[0][1], round(scored[0][0], 2)


# ---------- the report ----------

def hunt(exam_text, notes_text=""):
    title, qs, warnings, stated_total = parse_exam_full(exam_text)
    topics = parse_notes(notes_text) if notes_text and notes_text.strip() else []
    if notes_text and notes_text.strip() and not topics:
        warnings.append("couldn't find topics in the notes; ran without them")
    pat_hits = {p: [] for p in PATTERN_ORDER}
    for q in qs:
        classify(q)
        q["traps"] = detect(q)
        for p, trig in q["traps"].items():
            pat_hits[p].append({"q": q["label"], "trigger": trig})
        typo = possible_typo(q)
        if typo:
            q["possible_typo"] = typo
        if topics:
            q["topic"], q["topic_score"] = match_topic(q["stem"], topics, " ".join(o["text"] for o in q["options"]), q["context"])
    pts_known = [q for q in qs if q["points"] is not None]
    total = round(sum(q["points"] for q in pts_known), 2) if pts_known else None
    if stated_total is not None and total is not None and abs(stated_total - total) > 0.01 and len(pts_known) == len(qs):
        warnings.append(f"the exam says Total: {stated_total:g} points but the questions add up to {total:g}")
    n = len(qs)

    def pts_of(labels):
        known = [q["points"] for q in qs if q["label"] in labels and q["points"] is not None]
        return round(sum(known), 2) if known else None

    def share(x, whole):
        return round(100 * x / whole, 1) if whole else None

    types = {}
    for q in qs:
        types.setdefault(q["type"], []).append(q["label"])
    type_rows = []
    for t in ["multiple_choice", "true_false", "calculation", "short_answer"]:
        if t in types:
            labels = types[t]
            p = pts_of(labels)
            type_rows.append({"type": t, "label": TYPE_LABELS[t], "count": len(labels), "questions": labels,
                              "points": p, "share_of_questions": share(len(labels), n), "share_of_points": share(p, total) if p is not None else None,
                              "with_calculation": sum(1 for q in qs if q["type"] == t and q["calc"]) if t == "multiple_choice" else None})
    patterns = []
    for p in PATTERN_ORDER:
        hits = pat_hits[p]
        if not hits:
            continue
        labels = [h["q"] for h in hits]
        patterns.append({"id": p, "label": PAT[p]["label"], "count": len(labels), "questions": labels,
                         "points": pts_of(labels), "share_of_questions": share(len(labels), n),
                         "triggers": hits, "tactic": PAT[p]["tactic"], "possible": p == "extra_info"})
    patterns.sort(key=lambda x: (-x["count"], PATTERN_ORDER.index(x["id"])))
    topic_rows, untested, unmatched = [], [], []
    if topics:
        for t in topics:
            labels = [q["label"] for q in qs if q.get("topic") == t["topic"]]
            if labels:
                p = pts_of(labels)
                topic_rows.append({"topic": t["topic"], "count": len(labels), "questions": labels, "points": p,
                                   "share_of_questions": share(len(labels), n), "share_of_points": share(p, total) if p is not None else None})
            else:
                untested.append(t["topic"])
        if total is not None and len(pts_known) == n:
            topic_rows.sort(key=lambda r: (-(r["points"] or 0), -r["count"]))
        else:
            topic_rows.sort(key=lambda r: (-r["count"], -(r["points"] or 0)))
        unmatched = [q["label"] for q in qs if not q.get("topic")]
    if n < 5:
        warnings.append(f"only {n} questions: treat these patterns as a small sample")
    q_out = []
    for q in qs:
        q_out.append({k: q.get(k) for k in ["label", "printed", "type", "calc", "points", "stem", "options", "traps", "possible_typo", "topic", "tag", "context"]
                      if q.get(k) not in (None, "", [], {}) or k in ("label", "type", "traps")})
        q_out[-1]["numbers"] = len(q["quantities"])
    return {"exam_title": title, "question_count": n, "total_points": total, "stated_total": stated_total,
            "points_known_for": len(pts_known), "points_partial": 0 < len(pts_known) < n, "types": type_rows, "patterns": patterns,
            "pattern_count": len(patterns), "notes_given": bool(topics), "topics": topic_rows,
            "untested_topics": untested, "unmatched_questions": unmatched,
            "topic_index": [{"topic": t["topic"], "weights": t["weights"]} for t in topics],
            "possible_typos": [{"q": q["label"], "label": "possible_typo", "trigger": q["possible_typo"]}
                               for q in qs if q.get("possible_typo")],
            "questions": q_out, "warnings": warnings}


def digest(r):
    L = [f"{r['exam_title']}: {r['question_count']} questions" + (f", {r['total_points']:g} points" if r["total_points"] is not None else ", no point values found")
         + (f" (points found for {r['points_known_for']}/{r['question_count']})" if r["total_points"] is not None and r["points_known_for"] < r["question_count"] else "") + "."]
    L.append("Types: " + "; ".join(f"{t['label']} {t['count']}" + (f" ({t['with_calculation']} with a calculation)" if t.get("with_calculation") else "")
                                    + (f", {t['points']:g} pts" if t["points"] is not None else "") for t in r["types"]))
    L.append(f"Trap patterns ({r['pattern_count']} kinds):" if r["patterns"] else "Trap patterns: none found.")
    for p in r["patterns"]:
        trig = "; ".join(f"Q{h['q']}: {h['trigger']}" for h in p["triggers"][:3]) + (" ..." if len(p["triggers"]) > 3 else "")
        L.append(f"  {p['label']}: {p['count']} -> " + ", ".join("Q" + x for x in p["questions"])
                 + (f" ({p['points']:g} pts)" if p["points"] is not None else "") + (" [possible]" if p["possible"] else "") + f"  | {trig}")
    if r["notes_given"]:
        L.append("Topics from your notes (" + ("by points, then count" if r["total_points"] is not None and not r["points_partial"] else "by count") + "):")
        for t in r["topics"]:
            L.append(f"  {t['topic']}: {t['count']} q" + (f", {t['points']:g} pts" if t["points"] is not None else "") + " -> " + ", ".join("Q" + x for x in t["questions"]))
        L.append("Never tested: " + (", ".join(r["untested_topics"]) if r["untested_topics"] else "none, every note topic showed up"))
        if r["unmatched_questions"]:
            L.append("No note topic matched: " + ", ".join("Q" + x for x in r["unmatched_questions"]))
    else:
        L.append("No notes given: topic frequency needs your notes or study guide.")
    for t in r.get("possible_typos", []):
        L.append(f"Possible typo (not a trap): Q{t['q']}: {t['trigger']}. Say \"this may be a typo, ask your professor\"; "
                 "don't list it in the trap table.")
    for w in r["warnings"]:
        L.append("Note: " + w)
    return "\n".join(L)


# ---------- keepable export: Anki-ready flashcards ----------

def _slug(s):
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:40] or "x"


def _one_line(s):
    return re.sub(r"\s+", " ", s or "").strip()


def flashcards(r):
    """Rows of [Front, Back, Tags]: one card per trap pattern, one per trapped question, one per possible typo."""
    cards = []
    for p in r["patterns"]:
        trig = "; ".join(f"Q{h['q']}: {h['trigger']}" for h in p["triggers"][:4])
        front = f"Trap: {p['label']}. How do you spot it, and what's the move?"
        back = (f"Spot it: {trig}{' (possible, check it)' if p['possible'] else ''}. Seen on this past exam in "
                + ", ".join("Q" + x for x in p["questions"]) + f". Move: {p['tactic']}")
        cards.append([front, back, f"exam-trap-hunter trap::{p['id']}"])
    for q in r["questions"]:
        if not q.get("traps"):
            continue
        opts = " ".join(f"{o['letter']}) {o['text']}" for o in q.get("options") or [])
        front = _one_line(f"Past exam Q{q['label']}: {q['stem']} {opts}") + " What's the trap?"
        spots = "; ".join(f"{PAT[k]['label']} ({v})" for k, v in q["traps"].items())
        moves = " ".join(PAT[k]["tactic"] for k in q["traps"])
        tags = ["exam-trap-hunter", f"Q{_slug(q['label'])}"] + [f"trap::{k}" for k in q["traps"]]
        if q.get("topic"):
            tags.append("topic::" + _slug(q["topic"]))
        cards.append([front, f"Spot it: {spots}. Move: {moves}", " ".join(tags)])
    for q in r["questions"]:
        if q.get("possible_typo"):
            opts = " ".join(f"{o['letter']}) {o['text']}" for o in q.get("options") or [])
            front = _one_line(f"Past exam Q{q['label']}: {q['stem']} {opts}") + " Trap or typo?"
            back = (f"Probably a typo, not a trap: {q['possible_typo']}. This may be a typo, ask your professor "
                    "(or TA) instead of guessing; on your exam, raise your hand if two options read the same.")
            cards.append([front, back, f"exam-trap-hunter possible_typo Q{_slug(q['label'])}"])
    return cards


def write_flashcards(r, path):
    """Anki CSV import: comma-separated, no header row. Column 1 = Front, 2 = Back, 3 = Tags (space-separated)."""
    rows = flashcards(r)
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--exam")
    ap.add_argument("--notes")
    ap.add_argument("--out", default=".trap/report.json")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args(argv)
    if a.demo or not a.exam:
        a.exam, a.notes = str(ROOT / "samples" / "chem-midterm.txt"), str(ROOT / "samples" / "chem-notes.md")
    try:
        et = Path(a.exam).read_text(encoding="utf-8", errors="replace")
        nt = Path(a.notes).read_text(encoding="utf-8", errors="replace") if a.notes else ""
        r = hunt(et, nt)
    except FileNotFoundError as e:
        print(f"error: no file at {e.filename}", file=sys.stderr)
        return 2
    except TrapError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    fc = out.parent / "flashcards.csv"
    n_cards = len(write_flashcards(r, fc))
    print(digest(r))
    print(f"Saved {out}")
    print(f"Export: {fc} ({n_cards} Anki cards: Front, Back, Tags; no header row)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
