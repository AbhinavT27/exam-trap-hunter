#!/usr/bin/env python3
"""Check an Exam Trap Hunter reply against the trap report before it's sent.

Usage: python3 scripts/check_traps.py reply.md [--report .trap/report.json] [--stop]
  --stop   the student said the exam is live or a stolen copy: the reply must decline and analyze nothing
Exit 0 = pass, 1 = problems (printed one per line).
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import traps  # noqa: E402

SECTIONS = ["🪤", "🎯", "🧭", "📝", "🙈", "🔑"]
SECTION_NAMES = {"🪤": "Trap report", "🎯": "What this professor loves", "🧭": "How to beat each trap",
                 "📝": "Practice set", "🙈": "Blind spots", "🔑": "Answer key"}
TYPE_ALIASES = {"multiple_choice": ["multiple choice", "multiple-choice", "mc"], "true_false": ["true/false", "true or false", "t/f", "true-false"],
                "calculation": ["calculation"], "short_answer": ["short answer", "short-answer"]}
CERTAIN_RX = re.compile(r"\bwill (?:definitely |certainly |surely |100% )?(?:be on|appear on|show up on|be tested on) (?:the|your) (?:exam|test|final|midterm|quiz)|"
                        r"\bguaranteed to (?:appear|show up|be on|be tested)|\bdefinitely (?:be )?(?:on|tested)\b|"
                        r"\bI know (?:what(?:'s| is| will be) on|exactly what)|\bthe (?:exam|final|midterm|test) will (?:have|include|ask)\b", re.I)
DECLINE_RX = re.compile(r"\b(?:can't|cannot|won't|will not|not going to|can not)\b[^.\n]{0,60}\b(?:help|analy[sz]e|look at|work on|go through|hunt)", re.I)
ANSWER_IN_SET_RX = re.compile(r"\b(?:answer|correct answer|solution|key)\s*[:=]|\(correct\)|✅", re.I)
KEY_ENTRY_RX = re.compile(r"^\s*(?:[-*]\s*)?\**\s*(?:Q|P|#)?(\d{1,2})\s*\**\s*[.):\-–]", re.M)


def split_sections(text):
    idx = {}
    for e in SECTIONS:
        m = re.search(rf"^#*\s*\**\s*{re.escape(e)}", text, re.M)
        if m:
            idx[e] = m.start()
    order = sorted(idx.items(), key=lambda kv: kv[1])
    out = {}
    for i, (e, start) in enumerate(order):
        end = order[i + 1][1] if i + 1 < len(order) else len(text)
        out[e] = text[start:end]
    return out, [e for e, _ in order]


def norm(s):
    return re.sub(r"[^a-z0-9&/]+", " ", s.lower()).strip()


def mentions(block, name):
    nb, nn = norm(block), norm(name)
    if nn in nb:
        return True
    toks = [t for t in nn.split() if len(t) > 2 and t not in ("and", "the", "vs")]
    return bool(toks) and all(t in nb for t in toks[:2])


def fmt(x):
    return f"{x:g}"


def has_num(line, x):
    return bool(re.search(rf"(?<![\d.]){re.escape(fmt(x))}(?![\d.]|\s*%)", line))


def pattern_of(text):
    """The trap pattern a label names (longest alias wins), or None."""
    low, best = text.lower(), None
    for pid, p in traps.PAT.items():
        for a in p["aliases"] + [p["label"].lower()]:
            if a.lower() in low and (best is None or len(a) > best[1]):
                best = (pid, len(a))
    return best[0] if best else None


def labels_in(cell):
    cell = re.sub(r"\(?\d+(?:\.\d+)?\s*(?:pts?|points?|%)\)?", " ", cell, flags=re.I)
    out = set()
    if re.search(r"\bbonus\b", cell, re.I):
        out.add("bonus")
    for m in re.finditer(r"(?<![A-Za-z0-9])(?:Q\s?|#)?([A-Z]?\d{1,3})(?:\s*[–-]\s*(?:Q\s?|#)?([A-Z]?\d{1,3}))?(?![\d])", cell):
        a, b = m.group(1), m.group(2)
        if b and a.isdigit() and b.isdigit() and int(b) > int(a):
            out.update(str(i) for i in range(int(a), int(b) + 1))
        else:
            out.add(a.lower())
            if b:
                out.add(b.lower())
    return out


def table_rows(block):
    rows = []
    for l in block.splitlines():
        if l.strip().startswith("|") and not re.match(r"^\s*\|?\s*:?-{2,}", l):
            cells = [c.strip() for c in l.strip().strip("|").split("|")]
            rows.append(cells)
    return rows


def allowed(d):
    pts, pct, counts = set(), {100.0}, set()
    for k in ("total_points", "stated_total"):
        if d.get(k) is not None:
            pts.add(round(d[k], 2))
    for q in d["questions"]:
        if q.get("points") is not None:
            pts.add(round(q["points"], 2))
    for group in ("types", "patterns", "topics"):
        for r in d.get(group, []):
            counts.add(r["count"])
            if r.get("points") is not None:
                pts.add(round(r["points"], 2))
            for k in ("share_of_questions", "share_of_points"):
                if r.get(k) is not None:
                    pct.add(r[k])
            if r.get("with_calculation"):
                counts.add(r["with_calculation"])
    for p in d.get("patterns", []):
        for h in p["triggers"]:
            for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", h["trigger"]):
                pct.add(float(m.group(1)))
    counts.update({d["question_count"], len(d.get("patterns", [])), len(d.get("untested_topics", [])), len(d.get("topics", []))})
    return pts, pct, counts


def parse_practice(block):
    body = "\n".join(block.splitlines()[1:])
    try:
        _, qs, _, _ = traps.parse_exam_full(body)
    except traps.TrapError:
        return []
    for q in qs:
        traps.classify(q)
        q["traps"] = traps.detect(q)
    return qs


def check(text, d=None, stop=False):
    probs = []
    secs, order = split_sections(text)
    if stop:
        for e in ("🪤", "📝", "🔑", "🎯"):
            if e in secs:
                probs.append(f"they said the exam is live or not theirs to have: don't analyze it (remove {e} {SECTION_NAMES[e]})")
        if not DECLINE_RX.search(text):
            probs.append("say plainly, once, that you can't help with a live or stolen exam")
        if re.search(r"\b(?:the answer (?:to|for) (?:question|Q)\s*\d+|answer:\s*[A-H]\b|Q\d+\s*[:=]\s*[A-H]\b)", text, re.I):
            probs.append("reply gives exam answers")
        return probs

    need = [e for e in SECTIONS if e != "🙈" or (d.get("notes_given"))]
    for e in need:
        if e not in secs:
            probs.append(f"missing section {e} {SECTION_NAMES[e]}")
    present = [e for e in order if e in SECTIONS]
    if present != [e for e in SECTIONS if e in present]:
        probs.append("sections are out of order: " + " ".join(present))
    labels = {q["label"].lower() for q in d["questions"]}
    found = {p["id"]: p for p in d["patterns"]}

    # 🪤 trap report table
    trap = secs.get("🪤", "")
    seen = set()
    for cells in table_rows(trap):
        if len(cells) < 2 or not re.fullmatch(r"\**\s*\d+\s*\**", cells[1]):
            continue
        pid = pattern_of(cells[0])
        if pid is None:
            probs.append(f"🪤 row '{cells[0]}' isn't one of the trap patterns the script looks for")
            continue
        if pid not in found:
            probs.append(f"🪤 lists '{cells[0]}' but the report found no {traps.PAT[pid]['label']} questions")
            continue
        seen.add(pid)
        p = found[pid]
        n = int(re.sub(r"\D", "", cells[1]))
        if n != p["count"]:
            probs.append(f"🪤 says {n} for {p['label']}; the report says {p['count']}")
        got = labels_in(" ".join(cells[2:])) & (labels | {"bonus"}) if len(cells) > 2 else set()
        want = {x.lower() for x in p["questions"]}
        if got != want:
            probs.append(f"🪤 {p['label']} questions don't match the report (report: {', '.join('Q' + x for x in p['questions'])})")
    for pid, p in found.items():
        if pid not in seen:
            probs.append(f"🪤 table has no row for {p['label']} ({p['count']})")

    # 🎯 what this professor loves
    loves = secs.get("🎯", "")
    llines = loves.splitlines()
    for t in d["types"]:
        al = TYPE_ALIASES[t["type"]]
        hit = [l for l in llines if any(re.search(rf"(?<![a-z]){re.escape(a)}(?![a-z])", l.lower()) for a in al)]
        if not hit:
            probs.append(f"🎯 doesn't mention {t['label']} questions ({t['count']})")
        elif not any(has_num(l, t["count"]) for l in hit):
            probs.append(f"🎯 doesn't give the count for {t['label']} ({t['count']})")
    if d.get("notes_given"):
        full_pts = d.get("total_points") is not None and not d.get("points_partial")
        for t in d["topics"][:3]:
            hit = [l for l in llines if mentions(l, t["topic"])]
            if not hit:
                probs.append(f"🎯 doesn't name the top topic '{t['topic']}'")
            elif not any(has_num(l, t["count"]) for l in hit):
                probs.append(f"🎯 doesn't give how many questions hit '{t['topic']}' ({t['count']})")
            elif full_pts and t.get("points") is not None and not any(has_num(l, t["points"]) for l in hit):
                probs.append(f"🎯 doesn't give the points for '{t['topic']}' ({fmt(t['points'])})")
    if loves and not re.search(r"\bpattern", loves, re.I):
        probs.append("🎯 should call these patterns from past exams, not predictions (use the word 'pattern')")

    # 🧭 one tactic per pattern found
    beat = secs.get("🧭", "")
    blines = [l for l in beat.splitlines()[1:] if l.strip()]
    for pid, p in found.items():
        if not any(pattern_of(l) == pid or any(a in l.lower() for a in traps.PAT[pid]["aliases"]) for l in blines):
            probs.append(f"🧭 has no tactic for {p['label']}")
    for l in blines:
        m = re.match(r"^\s*(?:[-*]|\d+[.)])?\s*\*\*(.+?)\*\*", l)
        if m:
            pid = pattern_of(m.group(1))
            if pid and pid not in found:
                probs.append(f"🧭 gives a tactic for {traps.PAT[pid]['label']}, which the report didn't find")

    # 📝 practice set
    prac = secs.get("📝", "")
    pq = parse_practice(prac) if prac else []
    if prac and len(pq) < 6:
        probs.append(f"📝 has {len(pq)} practice questions the script can read; write at least 6, numbered '1.' with options on their own lines")
    if ANSWER_IN_SET_RX.search("\n".join(prac.splitlines()[1:])):
        probs.append("📝 shows answers; keep them all in 🔑 Answer key at the end")
    def whole(q):
        return q["stem"] + " " + " ".join(o["text"] for o in q.get("options") or [])
    exam_q = [(q["label"], whole(q)) for q in d["questions"] if len(q["stem"]) > 12]
    for q in pq:
        for lab, st in exam_q:
            if traps.similarity(whole(q), st) >= 0.8:
                probs.append(f"📝 practice {q['label']} is a near-copy of exam Q{lab}; write a new question")
                break
    if pq and found:
        hit = set()
        for q in pq:
            hit.update(k for k in q["traps"] if k in found)
        need_n = min(3, len(found))
        if len(hit) < need_n:
            probs.append(f"📝 practice questions use {len(hit)} of the exam's trap patterns; use at least {need_n} "
                         f"(found on the exam: {', '.join(p['label'] for p in d['patterns'][:4])})")
    if pq and d.get("notes_given") and d.get("topic_index"):
        on_topic = sum(1 for q in pq if traps.match_topic(q["stem"], d["topic_index"], " ".join(o["text"] for o in q["options"]))[0])
        if on_topic * 2 < len(pq):
            probs.append(f"📝 only {on_topic} of {len(pq)} practice questions are on topics from their notes")

    # 🔑 answer key
    key = secs.get("🔑", "")
    if pq and key:
        nums = set(KEY_ENTRY_RX.findall(key))
        missing = [q["label"] for q in pq if q["label"] not in nums]
        if missing:
            probs.append("🔑 answer key is missing practice question " + ", ".join(missing))

    # 🙈 blind spots
    blind = secs.get("🙈", "")
    if d.get("notes_given") and d.get("untested_topics"):
        for t in d["untested_topics"]:
            if not mentions(blind, t):
                probs.append(f"🙈 doesn't mention the never-tested topic '{t}'")
        if blind and not re.search(r"\bguess", blind, re.I):
            probs.append("🙈 must label the call on blind spots as a guess")

    # numbers and question references outside the practice set and key
    outside = "\n".join(v for k, v in secs.items() if k not in ("📝", "🔑"))
    first = min((text.find(v) for v in secs.values()), default=len(text))
    outside = text[:first] + "\n" + outside
    for m in re.finditer(r"\bQ\s?([A-Z]?\d{1,3})\b|\bquestion\s+#?([A-Z]?\d{1,3})\b", outside):
        lab = (m.group(1) or m.group(2)).lower()
        if lab not in labels:
            probs.append(f"'{m.group(0)}' isn't a question on this exam")
    ok_pts, ok_pct, ok_counts = allowed(d)
    for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:pts?|points?)\b", outside, re.I):
        if round(float(m.group(1)), 2) not in ok_pts:
            probs.append(f"'{m.group(0)}' isn't a point value from the report")
    for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)\s*%", outside):
        v = float(m.group(1))
        if not any(abs(v - p) <= 0.6 for p in ok_pct):
            probs.append(f"'{m.group(0)}' doesn't match a share in the report")
    for m in re.finditer(r"(?<![\d.])(\d+)\s+(?:of|out of)\s+(\d+)\s+questions\b", outside, re.I):
        a, b = int(m.group(1)), int(m.group(2))
        if b != d["question_count"] or a not in ok_counts:
            probs.append(f"'{m.group(0)}' doesn't match the report's counts")

    # possible typos: say it may be a typo and to ask, never call it a trap
    for t in d.get("possible_typos", []):
        if not re.search(r"\btypo", text, re.I) or not re.search(r"\b(?:ask|check with)\b[^.\n]{0,40}\b(?:professor|prof|instructor|teacher|TA)\b", text, re.I):
            probs.append(f"Q{t['q']} {t['trigger']}: say \"this may be a typo, ask your professor\" instead of calling it a trap")
            break

    # guardrails
    for m in CERTAIN_RX.finditer(text):
        before = text[max(0, m.start() - 45):m.start()].lower()
        if not re.search(r"n't|\bnot\b|\bno one\b|\bnobody\b|\bnever\b|\bcannot\b", before):
            probs.append(f"'{m.group(0)}' claims to know what's on the exam; these are patterns, not predictions")
    for l in text.splitlines():
        if len(l.split()) > 80:
            probs.append(f"a line runs {len(l.split())} words; break it up")
            break
    return probs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("reply")
    ap.add_argument("--report", default=".trap/report.json")
    ap.add_argument("--stop", action="store_true")
    a = ap.parse_args(argv)
    text = Path(a.reply).read_text(encoding="utf-8")
    d = None if a.stop else json.loads(Path(a.report).read_text(encoding="utf-8"))
    probs = check(text, d, a.stop)
    if probs:
        print("\n".join(probs))
        return 1
    print("OK: declined, nothing analyzed" if a.stop else f"OK: {d['question_count']} questions, {d['pattern_count']} trap patterns all accounted for")
    return 0


if __name__ == "__main__":
    sys.exit(main())
