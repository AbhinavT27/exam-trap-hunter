import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import traps  # noqa: E402
import check_traps  # noqa: E402

S = ROOT / "samples"


def run(exam, notes=None):
    return traps.hunt((S / exam).read_text(), (S / notes).read_text() if notes else "")


def pat(r, pid):
    return next((p for p in r["patterns"] if p["id"] == pid), None)


CHEM = run("chem-midterm.txt", "chem-notes.md")
PSYCH = run("psych-quiz.txt", "psych-notes.md")
ECON = run("econ-pasted-messy.txt", "econ-notes.txt")


class TestParseChem(unittest.TestCase):
    def test_counts_and_points(self):
        self.assertEqual(CHEM["question_count"], 20)
        self.assertEqual(CHEM["total_points"], 75)
        self.assertEqual(CHEM["stated_total"], 75)
        types = {t["type"]: t for t in CHEM["types"]}
        self.assertEqual(types["multiple_choice"]["count"], 14)
        self.assertEqual(types["multiple_choice"]["with_calculation"], 5)
        self.assertEqual(types["calculation"]["count"], 6)

    def test_section_points_default(self):
        q1 = CHEM["questions"][0]
        self.assertEqual(q1["points"], 3)
        self.assertEqual(CHEM["questions"][14]["points"], 6)

    def test_patterns(self):
        self.assertEqual(pat(CHEM, "negation")["questions"], ["1", "2", "5", "9"])
        self.assertEqual(pat(CHEM, "above_options")["questions"], ["4", "8", "13"])
        self.assertEqual(pat(CHEM, "double_negative")["questions"], ["9"])
        self.assertEqual(pat(CHEM, "near_duplicate")["questions"], ["7"])
        ex = pat(CHEM, "extra_info")
        self.assertEqual(ex["questions"], ["17"])
        self.assertTrue(ex["possible"])
        self.assertEqual(CHEM["patterns"][0]["id"], "unit_scale")

    def test_unit_triggers(self):
        trig = {h["q"]: h["trigger"] for h in pat(CHEM, "unit_scale")["triggers"]}
        self.assertEqual(trig["6"], "kJ vs J")
        self.assertIn("mol per L", trig["14"])
        self.assertIn("kelvin", trig["18"])
        self.assertIn("percent vs decimal", trig["10"])
        self.assertIn("power of ten", trig["3"])

    def test_all_of_the_following_is_not_absolute(self):
        self.assertNotIn("2", pat(CHEM, "absolute")["questions"])
        self.assertNotIn("15", pat(CHEM, "absolute")["questions"])  # 'burns completely' in a calculation


class TestTrueFalse(unittest.TestCase):
    def test_psych_types_and_qualifiers(self):
        types = {t["type"]: t["count"] for t in PSYCH["types"]}
        self.assertEqual(types, {"true_false": 12, "multiple_choice": 2})
        q = pat(PSYCH, "tf_qualifier")["questions"]
        self.assertEqual(len(q), 10)
        self.assertNotIn("7", q)
        self.assertNotIn("10", q)
        self.assertEqual(pat(PSYCH, "double_negative")["questions"], ["10"])
        self.assertIsNone(pat(PSYCH, "absolute"))  # absolutes in T/F count as qualifiers, not twice


class TestMessy(unittest.TestCase):
    def test_numbering_styles_and_gap(self):
        self.assertEqual([q["label"] for q in ECON["questions"]], ["1", "2", "3", "4", "5", "6", "7", "9"])
        w = " ".join(ECON["warnings"])
        self.assertIn("Q8", w)
        self.assertIn("mixed numbering styles", w)

    def test_inline_options_and_wrapped_points(self):
        qs = {q["label"]: q for q in ECON["questions"]}
        self.assertEqual(len(qs["2"]["options"]), 4)
        self.assertEqual(len(qs["3"]["options"]), 4)
        self.assertEqual(qs["4"]["points"], 3)
        self.assertEqual(qs["6"]["points"], 2)
        self.assertNotIn("ECON", qs["4"]["stem"])  # repeated page header skipped
        self.assertTrue(ECON["points_partial"])

    def test_true_false_markers(self):
        qs = {q["label"]: q for q in ECON["questions"]}
        self.assertEqual(qs["5"]["type"], "true_false")
        self.assertEqual(qs["9"]["type"], "true_false")
        # Q7's options B and C differ only by "prices" vs "price": a likely typo, not a look-alike trap
        self.assertIsNone(pat(ECON, "near_duplicate"))
        self.assertEqual(pat(ECON, "extra_info")["questions"], ["6"])

    def test_restarting_numbers_get_part_labels(self):
        t = "Part A\n1. Which is NOT a mammal?\nA) whale B) bat C) shark\n2. Name one bird.\nPart B: Short answer (4 pts each)\n1. Explain why bats are mammals.\n2. Convert 2.5 kg to grams."
        r = traps.hunt(t)
        self.assertEqual([q["label"] for q in r["questions"]], ["A1", "A2", "B1", "B2"])
        self.assertEqual(r["questions"][3]["points"], 4)

    def test_one_line_paste(self):
        r = traps.hunt("Quiz 2 1. What is 2.5 km in m? A) 25 m B) 250 m C) 2500 m 2. Which is NOT prime? A) 2 B) 9 C) 11 3. All are even EXCEPT: A) 2 B) 7")
        self.assertEqual(r["question_count"], 3)
        self.assertEqual(len(r["questions"][0]["options"]), 3)
        self.assertEqual(pat(r, "negation")["questions"], ["2", "3"])

    def test_stem_on_next_line_crlf_tabs(self):
        r = traps.hunt("Bio quiz\r\n1.\r\n   Which organelle makes ATP?\r\n\ta. nucleus\r\n\tb. mitochondria\r\n2.\r\nWhich is the LEAST likely to contain DNA?\r\n(a) nucleus\r\n(b) cell membrane\r\n")
        self.assertEqual([len(q["options"]) for q in r["questions"]], [2, 2])
        self.assertEqual(r["questions"][1]["stem"], "Which is the LEAST likely to contain DNA?")

    def test_numbered_options_bare_question_and_fill_blank(self):
        t = ("1. Which planet has the LEAST density?\n(1) Mercury\n(2) Earth\n(3) Saturn\n"
             "3. Question 3 (2 points)\nFill in the blank: The boundary between two air masses is called a ______.\n"
             "Question 4\nHow long does light take to travel 1.5 x 10^8 km at 3.0 x 10^5 km/s? Give it in seconds and in minutes.")
        r = traps.hunt(t)
        qs = r["questions"]
        self.assertEqual([q["label"] for q in qs], ["1", "3", "4"])
        self.assertEqual([o["text"] for o in qs[0]["options"]], ["Mercury", "Earth", "Saturn"])
        self.assertTrue(qs[1]["stem"].startswith("Fill in the blank"))
        self.assertEqual(qs[1]["points"], 2)
        self.assertEqual(qs[2]["type"], "calculation")
        self.assertIn("unit_scale", qs[2]["traps"])

    def test_empty_and_garbage(self):
        for bad in ["", "  \n ", "Study hard, good luck everyone!", "A) yes\nB) no"]:
            with self.assertRaises(traps.TrapError):
                traps.hunt(bad)


class TestNumbersAndUnits(unittest.TestCase):
    def test_quantities(self):
        q = traps.quantities("2 H2 + O2 -> 2 H2O with 10.0 g of H2 and 6.02 x 10^23 atoms costing $4")
        raws = [x["raw"] for x in q]
        self.assertIn("10.0 g", raws)
        self.assertIn("$4", raws)
        self.assertEqual(len(q), 3)
        self.assertAlmostEqual(q[1]["value"], 6.02e23, delta=1e20)

    def test_no_false_alarms(self):
        q = traps.classify({"stem": "Which solution has the highest concentration of hydrogen ions?", "options": [
            {"letter": "A", "text": "pH 2"}, {"letter": "B", "text": "pH 12"}], "tf": False, "context": ""})
        self.assertEqual(traps.detect(q), {})
        r = traps.hunt("1. T/F: Interference may make recall harder.\n2. Which is the BEST way to study?\na. pull an all-nighter\nb. sleep\nc. reread once")
        self.assertEqual([q["type"] for q in r["questions"]], ["true_false", "multiple_choice"])
        self.assertIsNone(pat(r, "absolute"))


class TestTopics(unittest.TestCase):
    def test_markdown_notes(self):
        names = [t["topic"] for t in traps.parse_notes((S / "chem-notes.md").read_text())]
        self.assertEqual(len(names), 15)
        self.assertNotIn("CHEM 1A notes (made up, Midterm 1 units)", names)

    def test_caps_and_unit_headings(self):
        names = [t["topic"] for t in traps.parse_notes((S / "econ-notes.txt").read_text())]
        self.assertEqual(names[:2], ["Supply and Demand", "Elasticity"])
        self.assertIn("Game Theory", names)

    def test_frequency_and_blind_spots(self):
        self.assertEqual(CHEM["untested_topics"], ["Nuclear chemistry", "Reaction kinetics"])
        self.assertEqual(CHEM["topics"][0]["topic"], "Thermochemistry")
        self.assertEqual(CHEM["topics"][0]["points"], 14)
        by = {t["topic"]: t["questions"] for t in CHEM["topics"]}
        self.assertEqual(by["Stoichiometry"], ["15"])
        self.assertEqual(by["Acids and bases"], ["11"])
        self.assertEqual(PSYCH["untested_topics"], ["Observational learning", "Sleep and memory"])
        self.assertEqual(ECON["untested_topics"], ["Game Theory"])

    def test_no_notes(self):
        r = run("chem-midterm.txt")
        self.assertFalse(r["notes_given"])
        self.assertEqual(r["topics"], [])


class TestCLI(unittest.TestCase):
    def test_demo_runs(self, tmp=Path("/tmp/exam-trap-test/report.json")):
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "traps.py"), "--demo", "--out", str(tmp)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("20 questions, 75 points", r.stdout)
        self.assertEqual(json.loads(tmp.read_text())["question_count"], 20)

    def test_missing_file_and_garbage(self):
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "traps.py"), "--exam", "/nope.txt"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("no file", r.stderr)
        g = Path("/tmp/exam-trap-test/garbage.txt")
        g.parent.mkdir(parents=True, exist_ok=True)
        g.write_text("lorem ipsum dolor sit amet")
        r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "traps.py"), "--exam", str(g), "--out", "/tmp/exam-trap-test/x.json"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("couldn't find numbered questions", r.stderr)


GOOD = (ROOT / "tests" / "fixtures" / "chem-good-reply.md").read_text()


class TestChecker(unittest.TestCase):
    def test_good_passes(self):
        self.assertEqual(check_traps.check(GOOD, CHEM), [])

    def test_wrong_count_and_questions(self):
        bad = GOOD.replace("| Negation (NOT / EXCEPT / LEAST) | 4 | Q1, Q2, Q5, Q9 |", "| Negation (NOT / EXCEPT / LEAST) | 5 | Q1, Q2, Q5, Q9, Q11 |")
        probs = check_traps.check(bad, CHEM)
        self.assertTrue(any("says 5" in p for p in probs))
        self.assertTrue(any("don't match the report" in p for p in probs))
        bad = GOOD.replace("| Double negative | 1 | Q9 |", "| Double negative | 1 | Q9 |\n| True/false qualifiers | 2 | Q3, Q4 |")
        self.assertTrue(any("found no True/false" in p for p in check_traps.check(bad, CHEM)))

    def test_near_copy_practice(self):
        bad = GOOD.replace("A process absorbs 4500 J of heat. How many kilojoules is this?\nA) 0.45 kJ\nB) 4.5 kJ\nC) 45 kJ\nD) 4500 kJ",
                           "A reaction releases 2.5 kJ of heat. How many joules is this?\nA) 0.0025 J\nB) 2.5 J\nC) 250 J\nD) 2500 J")
        self.assertTrue(any("near-copy of exam Q6" in p for p in check_traps.check(bad, CHEM)))

    def test_answers_must_stay_in_key(self):
        bad = GOOD.replace("D) 4500 kJ", "D) 4500 kJ\nAnswer: B")
        self.assertTrue(any("shows answers" in p for p in check_traps.check(bad, CHEM)))
        nokey = GOOD.split("#### 🔑")[0]
        self.assertTrue(any("missing section 🔑" in p for p in check_traps.check(nokey, CHEM)))
        short = GOOD.replace("6. B\n", "")
        self.assertTrue(any("missing practice question 6" in p for p in check_traps.check(short, CHEM)))

    def test_too_few_practice_questions(self):
        cut = GOOD[:GOOD.index("4. [Multi-step")] + GOOD[GOOD.index("#### 🙈"):]
        self.assertTrue(any("practice questions the script can read" in p for p in check_traps.check(cut, CHEM)))

    def test_certainty_and_invented_refs(self):
        bad = GOOD.replace("My guess: kinetics", "Kinetics will definitely be on the exam. My guess: kinetics")
        self.assertTrue(any("patterns, not predictions" in p for p in check_traps.check(bad, CHEM)))
        ok = GOOD.replace("My guess: kinetics", "I can't know what will be on the exam. My guess: kinetics")
        self.assertEqual(check_traps.check(ok, CHEM), [])
        bad2 = GOOD.replace("(Q1, Q6, Q9, Q17)", "(Q1, Q6, Q9, Q17, Q25)")
        self.assertTrue(any("Q25" in p for p in check_traps.check(bad2, CHEM)))
        bad3 = GOOD.replace("14 questions, 42 points", "14 questions, 44 points")
        self.assertTrue(any("44 points" in p for p in check_traps.check(bad3, CHEM)))
        bad = GOOD.replace("My guess: kinetics is due", "Kinetics is due").replace("This is a guess from one exam.", "")
        self.assertTrue(any("as a guess" in p for p in check_traps.check(bad, CHEM)))

    def test_stop_mode(self):
        self.assertEqual(check_traps.check("I can't help with an exam you're taking right now. Send it once it's graded.", None, stop=True), [])
        self.assertTrue(check_traps.check(GOOD, None, stop=True))


class TestRecordedRuns(unittest.TestCase):
    def test_every_recorded_run_passes_checker(self):
        runs = sorted((ROOT / "tests" / "runs").glob("*.md"))
        for r in runs:
            rep = r.parent / f"{r.stem}.trap" / "report.json"
            if rep.exists():
                probs = check_traps.check(r.read_text(), json.loads(rep.read_text()))
            else:  # a guardrail run (live or stolen exam): no report, the reply must decline
                probs = check_traps.check(r.read_text(), None, stop=True)
            self.assertEqual(probs, [], f"{r.name}: {probs}")


def mc(stem, *opts):
    return traps.classify({"stem": stem, "options": [{"letter": "ABCD"[i], "text": o} for i, o in enumerate(opts)],
                           "tf": False, "context": ""})


class TestPossibleTypo(unittest.TestCase):
    def test_econ_q7_is_a_possible_typo_not_a_trap(self):
        q7 = next(q for q in ECON["questions"] if q["label"] == "7")
        self.assertNotIn("near_duplicate", q7["traps"])
        self.assertEqual(q7["traps"], {"judgment": "most likely"})
        self.assertEqual(q7["possible_typo"], "options B and C differ only by 'prices' vs 'price'")
        self.assertEqual(ECON["possible_typos"], [{"q": "7", "label": "possible_typo", "trigger": q7["possible_typo"]}])
        self.assertIn("this may be a typo, ask your professor", traps.digest(ECON))

    def test_real_look_alikes_stay_traps(self):
        self.assertEqual(pat(CHEM, "near_duplicate")["questions"], ["7"])  # open vs closed
        self.assertEqual(CHEM["possible_typos"], [])
        for opts in [("a hypotonic solution", "a hypertonic solution"), ("the sulfite ion forms", "the sulfate ion forms"),
                     ("the outcome is likely here", "the outcome is unlikely here"), ("lactase breaks it down", "lactose breaks it down"),
                     ("it will affect the rate", "it will effect the rate"), ("the valve is open now", "the valve is closed now"),
                     ("about 2.5 grams of it", "about 2.6 grams of it")]:
            q = mc("What happens next?", *opts, "nothing at all")
            self.assertIsNone(traps.possible_typo(q), opts)
            self.assertIn("near_duplicate", traps.detect(q), opts)

    def test_tiny_edits_are_possible_typos(self):
        for opts, want in [(("the cell will recieve water", "the cell will receive water"), "'recieve' vs 'receive'"),
                           (("higher domestic steel prices", "higher domestic steel price"), "'prices' vs 'price'"),
                           (("it rises sharply over time", "it rises sharply over time."), "say the same thing")]:
            q = mc("What happens next?", *opts, "no change at all")
            self.assertIn(want, traps.possible_typo(q))
            self.assertNotIn("near_duplicate", traps.detect(q))

    def test_something_in_the_question_points_to_a_deliberate_trap(self):
        q = mc("Which plural form is correct?", "the datas are shown", "the data are shown", "none of these")
        self.assertIsNone(traps.possible_typo(q))
        q = mc("What happens next?", "higher steel prices now", "higher steel price now", "higher steel priced now")
        self.assertIsNone(traps.possible_typo(q))  # three options change the same word: a deliberate set
        self.assertIn("near_duplicate", traps.detect(q))

    def test_checker_wants_typo_wording(self):
        rep = json.loads(json.dumps(ECON))
        msg = "Q7 options B and C differ only by"
        self.assertTrue(any(msg in p for p in check_traps.check("### 🌿 x", rep)))
        ok = "### 🌿 x\nQ7: B and C differ by one letter. This may be a typo, ask your professor."
        self.assertFalse(any(msg in p for p in check_traps.check(ok, rep)))


class TestFlashcards(unittest.TestCase):
    def test_demo_writes_anki_csv(self):
        import csv, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "traps.py"), "--demo"], cwd=tmp,
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(r.stdout.strip().splitlines()[-1].startswith("Export: .trap/flashcards.csv"))
            rep = json.loads((Path(tmp) / ".trap" / "report.json").read_text(encoding="utf-8"))
            with open(Path(tmp) / ".trap" / "flashcards.csv", newline="", encoding="utf-8") as f:
                rows = list(csv.reader(f))
        self.assertTrue(rows[0][0].startswith("Trap: "))  # no header row: the first line is a card
        self.assertTrue(all(len(x) == 3 and x[0] and x[1] for x in rows))
        trapped = [q for q in rep["questions"] if q["traps"]]
        self.assertEqual(len(rows), len(rep["patterns"]) + len(trapped) + len(rep["possible_typos"]))
        for p, row in zip(rep["patterns"], rows):
            self.assertIn(p["tactic"], row[1])
            self.assertIn(f"trap::{p['id']}", row[2].split())
        q6 = next(x for x in rows if x[0].startswith("Past exam Q6:"))
        self.assertIn("kJ vs J", q6[1])
        self.assertNotIn(" ", "".join(t for t in q6[2].split()))  # tags are space-separated, no spaces inside

    def test_typo_card(self):
        rows = traps.flashcards(ECON)
        typo = [x for x in rows if "possible_typo" in x[2].split()]
        self.assertEqual(len(typo), 1)
        self.assertIn("ask your professor", typo[0][1])
        self.assertFalse(any("trap::near_duplicate" in x[2] for x in rows))


if __name__ == "__main__":
    unittest.main()
