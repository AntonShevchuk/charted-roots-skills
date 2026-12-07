"""What the main tree lacks for a matched person, event by event."""

from __future__ import annotations

import unittest

from crsync import compare, gaps

from .gedfix import fam, indi, tree


def person_gaps(main_lines=(), other_lines=(), **kw):
    m = tree(indi("A1", "Anna /Muster/", "F", extra=main_lines, **kw))
    o = tree(indi("B1", "Anna /Muster/", "F", extra=other_lines, **kw))
    return gaps.person_gaps(m, o, "A1", "B1", compare.match(m, o))


def kinds(found):
    return [(g.kind, g.event) for g in found]


class MorePrecise(unittest.TestCase):
    def test_cases(self):
        cases = [("ABT 1910", "14 JUN 1909", True),
                 ("JUN 1909", "14 JUN 1909", True),
                 ("1909", "14 JUN 1909", True),
                 ("BET 1900 AND 1910", "1905", True),
                 ("AFT 1900", "1905", True),
                 ("BEF 1900", "1905", False),
                 ("14 JUN 1909", "14 JUN 1909", False),
                 ("ABT 1910", "ABT 1909", False),
                 ("1909", "1909", False),
                 ("", "1909", False)]
        for main, other, want in cases:
            with self.subTest(main=main, other=other):
                self.assertEqual(gaps.more_precise(main, other), want)


class PlaceRefines(unittest.TestCase):
    def test_cases(self):
        cases = [("Germany", "Bremen, Bremen, Germany", True),
                 ("Sumy, Ukraine", "Okhtyrka, Sumy, Ukraine", True),
                 (", , Germany", "Bremen, Germany", True),
                 ("Hamburg, Germany", "Bremen, Germany", False),
                 ("Germany", "Germany", False),
                 ("Bremen, Germany", "Germany", False),
                 ("", "Germany", False)]
        for main, other, want in cases:
            with self.subTest(main=main, other=other):
                self.assertEqual(gaps.place_refines(main, other), want)


class PersonGaps(unittest.TestCase):
    def test_missing_event_burial(self):
        found = person_gaps(other_lines=["1 BURI", "2 DATE 17 JUN 1909", "2 PLAC Bremen"])
        self.assertEqual(kinds(found), [("missing_event", "burial")])
        self.assertEqual(found[0].fix, "missing; other has 17 JUN 1909, Bremen")
        self.assertEqual(found[0].who, "A1")

    def test_missing_date(self):
        found = person_gaps(["1 BURI", "2 PLAC Bremen"],
                            ["1 BURI", "2 DATE 17 JUN 1909", "2 PLAC Bremen"])
        self.assertEqual(kinds(found), [("missing_date", "burial")])
        self.assertEqual(found[0].fix, "add date 17 JUN 1909")

    def test_missing_place(self):
        found = person_gaps(["1 BURI", "2 DATE 17 JUN 1909"],
                            ["1 BURI", "2 DATE 17 JUN 1909", "2 PLAC Bremen"])
        self.assertEqual(kinds(found), [("missing_place", "burial")])
        self.assertEqual(found[0].fix, 'add place "Bremen"')

    def test_missing_description_occupation(self):
        found = person_gaps(["1 OCCU", "2 DATE 1900"], ["1 OCCU Bauer", "2 DATE 1900"])
        self.assertEqual(kinds(found), [("missing_description", "occupation")])
        self.assertEqual(found[0].fix, 'add description "Bauer"')

    def test_approximate_date_reported(self):
        found = person_gaps(["1 DEAT", "2 DATE ABT 1910"], ["1 DEAT", "2 DATE 14 JUN 1909"])
        self.assertEqual(kinds(found), [("approximate_date", "death")])
        self.assertEqual(found[0].fix,
                         "date ABT 1910 is approximate; other has 14 JUN 1909")

    def test_month_only_is_approximate(self):
        found = person_gaps(["1 DEAT", "2 DATE JUN 1909"], ["1 DEAT", "2 DATE 14 JUN 1909"])
        self.assertEqual(kinds(found), [("approximate_date", "death")])

    def test_approximate_outside_bounds_not_reported(self):
        found = person_gaps(["1 DEAT", "2 DATE BEF 1900"], ["1 DEAT", "2 DATE 1905"])
        self.assertEqual(found, [])

    def test_less_precise_place(self):
        found = person_gaps(["1 BURI", "2 PLAC Germany"],
                            ["1 BURI", "2 PLAC Bremen, Bremen, Germany"])
        self.assertEqual(kinds(found), [("less_precise_place", "burial")])
        self.assertEqual(found[0].fix, 'place "Germany" is less specific; '
                                       'other has "Bremen, Bremen, Germany"')

    def test_different_place_not_reported(self):
        found = person_gaps(["1 BURI", "2 PLAC Hamburg, Germany"],
                            ["1 BURI", "2 PLAC Bremen, Germany"])
        self.assertEqual(found, [])

    def test_empty_other_event_ignored(self):
        self.assertEqual(person_gaps(other_lines=["1 BURI"]), [])

    def test_identical_events_no_gap(self):
        ev = ["1 BURI", "2 DATE 17 JUN 1909", "2 PLAC Bremen"]
        self.assertEqual(person_gaps(ev, ev), [])

    def test_several_gaps_on_one_event(self):
        found = person_gaps(["1 BURI"], ["1 BURI", "2 DATE 1909", "2 PLAC Bremen"])
        self.assertEqual(kinds(found), [("missing_date", "burial"), ("missing_place", "burial")])

    def test_residences_pair_by_date(self):
        found = person_gaps(
            ["1 RESI", "2 DATE 1900", "2 PLAC Bremen", "1 RESI", "2 DATE 1910"],
            ["1 RESI", "2 DATE 1900", "2 PLAC Bremen", "1 RESI", "2 DATE 1930",
             "2 PLAC Hamburg"])
        self.assertEqual(kinds(found), [("missing_event", "residence")])
        self.assertIn("1930", found[0].fix)

    def test_residence_pairs_by_place_when_undated(self):
        found = person_gaps(["1 RESI", "2 PLAC Bremen"],
                            ["1 RESI", "2 DATE 1900", "2 PLAC Bremen"])
        self.assertEqual(kinds(found), [("missing_date", "residence")])

    def test_marriage_gap_through_matched_spouse(self):
        def couple(xh, xw, f, marr):
            return (indi(xh, "Hans /Beispiel/", "M", birt="1800", fams=[f]),
                    indi(xw, "Anna /Muster/", "F", birt="1805", fams=[f]),
                    fam(f, xh, xw, extra=marr))
        m = tree(*couple("A1", "A2", "F1", ["1 MARR", "2 DATE 1825"]))
        o = tree(*couple("B1", "B2", "G1", ["1 MARR", "2 DATE 1825", "2 PLAC Bremen"]))
        r = compare.match(m, o)
        husband = gaps.person_gaps(m, o, "A1", "B1", r)
        wife = gaps.person_gaps(m, o, "A2", "B2", r)
        self.assertEqual(kinds(husband), [("missing_place", "marriage")])
        self.assertEqual(wife, [])


if __name__ == "__main__":
    unittest.main()
