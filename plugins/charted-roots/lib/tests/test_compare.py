"""Matching people between two GEDCOM trees that share no IDs."""

from __future__ import annotations

import unittest

from crsync import compare

from .gedfix import fam, indi, tree


class Matching(unittest.TestCase):
    def test_seed_exact_name_and_birth(self):
        m = tree(indi("A1", "Anna /Muster/", "F", birt="1 JUN 1824"))
        o = tree(indi("B1", "Anna /Muster/", "F", birt="1 JUN 1824"))
        r = compare.match(m, o)
        self.assertEqual(r.matches["B1"].main, "A1")
        self.assertEqual(r.matches["B1"].confidence, "high")
        self.assertEqual(r.by_main, {"A1": "B1"})

    def test_spelling_variant_matches(self):
        m = tree(indi("A1", "Maria /Testnauer/", "F", birt="1850"))
        o = tree(indi("B1", "Maria /Testnaurer/", "F", birt="3 MAR 1850"))
        self.assertEqual(compare.match(m, o).matches["B1"].main, "A1")

    def test_sex_conflict_rejected(self):
        m = tree(indi("A1", "Kim /Muster/", "M", birt="1850"))
        o = tree(indi("B1", "Kim /Muster/", "F", birt="1850"))
        r = compare.match(m, o)
        self.assertNotIn("B1", r.matches)

    def test_incompatible_birth_rejected(self):
        m = tree(indi("A1", "Anna /Muster/", "F", birt="1820"))
        o = tree(indi("B1", "Anna /Muster/", "F", birt="1870"))
        r = compare.match(m, o)
        self.assertNotIn("B1", r.matches)
        self.assertEqual(r.missing, ["B1"])

    def test_unknown_person_missing(self):
        m = tree(indi("A1", "Anna /Muster/", "F", birt="1820"))
        o = tree(indi("B1", "Anna /Muster/", "F", birt="1820"),
                 indi("B2", "Otto /Beispiel/", "M", birt="1790"))
        r = compare.match(m, o)
        self.assertEqual(r.missing, ["B2"])

    def test_same_name_father_and_son_disambiguated_by_parents(self):
        # Both files hold two "Johann Muster": the father b. 1820 and the
        # son b. ABT 1850 (approximate, so it overlaps the father's +/-10
        # years only in the other file's undated form). The son's mother
        # matches; that settles which Johann is which.
        m = tree(
            indi("A1", "Johann /Muster/", "M", birt="1820", fams=["F1"]),
            indi("A2", "Greta /Probe/", "F", birt="1825", fams=["F1"]),
            indi("A3", "Johann /Muster/", "M", famc=["F1"]),
            fam("F1", "A1", "A2", ["A3"]))
        o = tree(
            indi("B1", "Johann /Muster/", "M", famc=["G1"]),
            indi("B2", "Greta /Probe/", "F", birt="1825", fams=["G1"]),
            indi("B3", "Johann /Muster/", "M", birt="1820", fams=["G1"]),
            fam("G1", "B3", "B2", ["B1"]))
        r = compare.match(m, o)
        self.assertEqual(r.matches["B3"].main, "A1")
        self.assertEqual(r.matches["B1"].main, "A3")

    def test_same_name_no_context_goes_to_confirm(self):
        m = tree(indi("A1", "Johann /Muster/", "M", birt="1850"),
                 indi("A2", "Johann /Muster/", "M", birt="1850"))
        o = tree(indi("B1", "Johann /Muster/", "M", birt="1850"))
        r = compare.match(m, o)
        self.assertNotIn("B1", r.matches)
        self.assertEqual(len(r.confirm), 1)
        self.assertEqual({c.main for c in r.confirm[0].options}, {"A1", "A2"})
        self.assertEqual(r.confirm[0].options[0].confidence, "low")

    def test_undated_person_matches_through_parent(self):
        m = tree(indi("A1", "Karl /Muster/", "M", birt="1800", fams=["F1"]),
                 indi("A2", "Paul /Muster/", "M", famc=["F1"]),
                 fam("F1", "A1", "", ["A2"]))
        o = tree(indi("B1", "Karl /Muster/", "M", birt="1800", fams=["G1"]),
                 indi("B2", "Paul /Muster/", "M", famc=["G1"]),
                 fam("G1", "B1", "", ["B2"]))
        r = compare.match(m, o)
        self.assertEqual(r.matches["B2"].main, "A2")
        self.assertEqual(r.matches["B2"].confidence, "medium")

    def test_undated_person_is_never_a_seed(self):
        m = tree(indi("A1", "Paul /Muster/", "M"))
        o = tree(indi("B1", "Paul /Muster/", "M"))
        r = compare.match(m, o)
        self.assertNotIn("B1", r.matches)
        self.assertEqual(r.confirm[0].options[0].main, "A1")

    def test_married_surname_matches_through_spouse(self):
        m = tree(indi("A1", "Hans /Beispiel/", "M", birt="1800", fams=["F1"]),
                 indi("A2", "Anna /Beispiel/", "F", alt=["Anna /Muster/"], fams=["F1"]),
                 fam("F1", "A1", "A2"))
        o = tree(indi("B1", "Hans /Beispiel/", "M", birt="1800", fams=["G1"]),
                 indi("B2", "Anna /Muster/", "F", fams=["G1"]),
                 fam("G1", "B1", "B2"))
        r = compare.match(m, o)
        self.assertEqual(r.matches["B2"].main, "A2")

    def test_maiden_surname_without_alt_matches_through_spouse(self):
        m = tree(indi("A1", "Hans /Beispiel/", "M", birt="1800", fams=["F1"]),
                 indi("A2", "Anna /Beispiel/", "F", fams=["F1"]),
                 fam("F1", "A1", "A2"))
        o = tree(indi("B1", "Hans /Beispiel/", "M", birt="1800", fams=["G1"]),
                 indi("B2", "Anna /Muster/", "F", fams=["G1"]),
                 fam("G1", "B1", "B2"))
        r = compare.match(m, o)
        self.assertEqual(r.matches["B2"].main, "A2")


    def test_husband_with_another_surname_is_not_matched(self):
        # Her husband in main is Becker; the other file knows only her second
        # husband, Schmidt. Same given name, different man.
        m = tree(indi("A1", "Greta /Muster/", "F", birt="1820", fams=["F1"]),
                 indi("A2", "Johann /Becker/", "M", fams=["F1"]),
                 fam("F1", "A2", "A1"))
        o = tree(indi("B1", "Greta /Muster/", "F", birt="1820", fams=["G1"]),
                 indi("B2", "Johann /Schmidt/", "M", fams=["G1"]),
                 fam("G1", "B2", "B1"))
        self.assertNotIn("B2", compare.match(m, o).matches)

    def test_open_ended_date_is_not_a_seed(self):
        m = tree(indi("A1", "Johann /Muster/", "M", deat="BEF 1900"))
        o = tree(indi("B1", "Johann /Muster/", "M", deat="1850"))
        self.assertNotIn("B1", compare.match(m, o).matches)

    def test_wide_about_date_is_not_a_seed(self):
        m = tree(indi("A1", "Johann /Muster/", "M", birt="ABT 1830"))
        o = tree(indi("B1", "Johann /Muster/", "M", birt="1838"))
        self.assertNotIn("B1", compare.match(m, o).matches)


class Helpers(unittest.TestCase):
    def test_relatives_skip_dangling_xrefs(self):
        t = tree(indi("A1", "Karl /Muster/", "M", fams=["F1"]),
                 fam("F1", "A1", "A9", ["A8"]))
        self.assertEqual(compare.relatives(t, "A1"),
                         {"father": [], "mother": [], "spouse": [], "child": []})

    def test_relatives(self):
        t = tree(indi("A1", "Karl /Muster/", "M", fams=["F1"]),
                 indi("A2", "Greta /Probe/", "F", fams=["F1"]),
                 indi("A3", "Paul /Muster/", "M", famc=["F1"]),
                 fam("F1", "A1", "A2", ["A3"]))
        self.assertEqual(compare.relatives(t, "A3"),
                         {"father": ["A1"], "mother": ["A2"], "spouse": [], "child": []})
        self.assertEqual(compare.relatives(t, "A1"),
                         {"father": [], "mother": [], "spouse": ["A2"], "child": ["A3"]})

    def test_life(self):
        t = tree(indi("A1", "Karl /Muster/", "M", birt="1800", deat="ABT 1870"))
        self.assertEqual(compare.life(t.individuals["A1"]), ("1800", "ABT 1870"))


if __name__ == "__main__":
    unittest.main()
