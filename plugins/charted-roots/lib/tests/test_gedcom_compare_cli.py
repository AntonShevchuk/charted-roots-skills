"""End-to-end runs of gedcom_compare.py on throwaway GEDCOM files."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest

import gedcom_compare

from .gedfix import fam, indi, text

MAIN = text(indi("A1", "Karl /Muster/", "M", birt="1800",
                 extra=["1 DEAT", "2 DATE ABT 1870"]))
OTHER = text(indi("B1", "Karl /Muster/", "M", birt=("1800", "Bremen"),
                  extra=["1 DEAT", "2 DATE 3 MAR 1869"], fams=["G1"]),
             indi("B2", "Clara /Muster/", "F", birt="1830", famc=["G1"]),
             fam("G1", "B1", "", ["B2"]))


class CliCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def put(self, content, name):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return path

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = gedcom_compare.main(list(argv))
            except SystemExit as exc:      # argparse
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def files(self, main=MAIN, other=OTHER):
        return self.put(main, "main.ged"), self.put(other, "other.ged")

    def test_json_shape(self):
        m, o = self.files()
        code, out, _ = self.run_cli("--main", m, "--other", o, "--json")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(data["main"]["file"], m)
        rep = data["others"][0]
        self.assertEqual(rep["file"], o)
        self.assertEqual(rep["summary"]["matched"], 1)
        self.assertEqual(rep["summary"]["missing"], 1)
        match = rep["matches"][0]
        self.assertEqual((match["main"], match["other"], match["confidence"]),
                         ("A1", "B1", "high"))
        self.assertEqual(sorted(g["kind"] for g in match["gaps"]),
                         ["approximate_date", "missing_place"])
        self.assertEqual(rep["missing"][0]["xref"], "B2")
        self.assertEqual(rep["missing"][0]["relations"],
                         ["daughter of Karl Muster (main @A1@)"])
        for key in ("links", "confirm"):
            self.assertEqual(rep[key], [])

    def test_markdown_sections_present(self):
        m, o = self.files()
        _, out, _ = self.run_cli("--main", m, "--other", o)
        for heading in ("# Main: ", "## Compared with: ", "### Gaps to fill in the main tree",
                        "### People missing from the main tree"):
            self.assertIn(heading, out)
        self.assertIn("#### Karl Muster (1800 – ABT 1870)  main @A1@ ↔ other @B1@  [high]", out)
        self.assertIn("| Event | Date | Place | Description | Flag |", out)
        self.assertIn("| Birth | 1800 | — | — | - |\n|  | 1800 | Bremen | — |  |", out)
        self.assertIn("| Death | ABT 1870 | — | — | ≈ |\n|  | 3 MAR 1869 | — | — |  |", out)
        self.assertIn("- Clara Muster (b. 1830) @B2@ — daughter of Karl Muster (main @A1@)", out)

    def test_table_flags_missing_event_and_escapes_pipes(self):
        other = OTHER.replace("1 FAMS @G1@", "1 BURI\n2 DATE 1869\n2 PLAC Bremen\n"
                                             "2 NOTE Pate: Hans|Greta\n1 FAMS @G1@")
        m, o = self.files(MAIN, other)
        _, out, _ = self.run_cli("--main", m, "--other", o)
        self.assertIn("| Burial | — | — | — | + |\n|  | 1869 | Bremen | Pate: Hans\\|Greta |  |", out)

    def test_several_flags_on_one_event(self):
        main = MAIN.replace("2 DATE ABT 1870", "2 DATE ABT 1870\n2 PLAC Germany")
        other = OTHER.replace("2 DATE 3 MAR 1869", "2 DATE 3 MAR 1869\n2 PLAC Bremen, Germany")
        m, o = self.files(main, other)
        _, out, _ = self.run_cli("--main", m, "--other", o)
        self.assertIn("| Death | ABT 1870 | Germany | — | ≈ |", out)

    def test_confirm_entry_has_a_table(self):
        recs = lambda p: (indi(p + "1", "Karl /Muster/", "M", birt="1800", fams=[p + "F"]),
                          indi(p + "2", "Paul /Muster/", "M", famc=[p + "F"],
                               extra=(["1 BURI", "2 DATE 1880"] if p == "B" else [])),
                          fam(p + "F", p + "1", "", [p + "2"]))
        m, o = self.files(text(*recs("A")), text(*recs("B")))
        _, out, _ = self.run_cli("--main", m, "--other", o, "--min-confidence", "high")
        self.assertIn("### Please confirm these matches", out)
        self.assertIn("| Burial | — | — | — | + |\n|  | 1880 | — | — |  |", out)

    def test_identical_files_exit_0(self):
        m, o = self.files(MAIN, MAIN.replace("@A1@", "@B1@"))
        code, out, _ = self.run_cli("--main", m, "--other", o)
        self.assertEqual(code, 0)
        self.assertIn("Nothing to add", out)

    def test_findings_exit_1(self):
        m, o = self.files()
        self.assertEqual(self.run_cli("--main", m, "--other", o)[0], 1)

    def test_missing_file_exit_2(self):
        m, _ = self.files()
        code, _, err = self.run_cli("--main", m, "--other", os.path.join(self.dir, "nope.ged"))
        self.assertEqual(code, 2)
        self.assertIn("nope.ged", err)

    def test_no_other_exit_2(self):
        m, _ = self.files()
        self.assertEqual(self.run_cli("--main", m)[0], 2)

    def test_out_writes_file(self):
        m, o = self.files()
        target = os.path.join(self.dir, "report.md")
        _, out, _ = self.run_cli("--main", m, "--other", o, "--out", target)
        with open(target, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), out)

    def test_min_confidence_high_moves_medium_to_confirm(self):
        recs = lambda p: (indi(p + "1", "Karl /Muster/", "M", birt="1800", fams=[p + "F"]),
                          indi(p + "2", "Paul /Muster/", "M", famc=[p + "F"],
                               extra=(["1 BURI", "2 DATE 1880"] if p == "B" else [])),
                          fam(p + "F", p + "1", "", [p + "2"]))
        m, o = self.files(text(*recs("A")), text(*recs("B")))
        _, out, _ = self.run_cli("--main", m, "--other", o, "--json")
        rep = json.loads(out)["others"][0]
        self.assertEqual(rep["summary"]["medium"], 1)
        _, out, _ = self.run_cli("--main", m, "--other", o, "--json",
                                 "--min-confidence", "high")
        rep = json.loads(out)["others"][0]
        self.assertEqual(rep["summary"]["medium"], 0)
        self.assertEqual(rep["confirm"][0]["other"], "B2")
        self.assertEqual(rep["confirm"][0]["options"][0]["main"], "A2")
        self.assertEqual(rep["confirm"][0]["options"][0]["gaps"][0]["kind"], "missing_event")

    def test_dangling_reference_does_not_crash(self):
        other = OTHER.replace('1 HUSB @B1@', '1 HUSB @B1@\n1 WIFE @B9@')
        m, o = self.files(MAIN, other)
        code, out, err = self.run_cli("--main", m, "--other", o, "--json")
        self.assertEqual(code, 1, err)
        self.assertEqual(json.loads(out)["others"][0]["summary"]["missing"], 1)

    def test_two_other_files_two_sections(self):
        m, o = self.files()
        o2 = self.put(OTHER, "second.ged")
        code, out, _ = self.run_cli("--main", m, "--other", o, "--other", o2)
        self.assertEqual(out.count("## Compared with: "), 2)


if __name__ == "__main__":
    unittest.main()
