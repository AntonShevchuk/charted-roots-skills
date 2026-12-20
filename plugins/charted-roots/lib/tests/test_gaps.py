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
                 ("", "1909", False),
                 # "about a year" and that bare year say the same thing
                 ("ABT 1850", "1850", False),
                 ("Abt. 1850", "1850", False),
                 ("EST 1850", "1850", False),
                 ("ABT 1850", "1852", True),
                 ("ABT 1850", "3 MAY 1850", True)]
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

    def test_christening_and_baptism_are_one_event(self):
        found = person_gaps(["1 BAPM", "2 DATE 21 JAN 1819"],
                            ["1 CHR", "2 DATE 21 JAN 1819", "2 PLAC Musterkirche, Berlin"])
        self.assertEqual(kinds(found), [("missing_place", "christening")])

    def test_second_baptism_record_pairs_by_date_and_is_not_missing(self):
        found = person_gaps(["1 BAPM", "2 DATE 16 FEB 1817", "2 PLAC Musterkirche"],
                            ["1 BAPM", "2 DATE 1817", "2 PLAC Musterland",
                             "1 CHR", "2 DATE 16 FEB 1817", "2 PLAC Musterkirche"])
        self.assertEqual(found, [])

    def test_single_event_pairs_by_best_date(self):
        found = person_gaps(["1 BAPM", "2 DATE 8 JAN 1899"],
                            ["1 BAPM", "2 DATE 1898", "2 PLAC Musterland",
                             "1 CHR", "2 DATE 8 JAN 1899", "2 PLAC Musterkirche"])
        self.assertEqual(kinds(found), [("missing_place", "christening")])

    def test_residence_without_place_not_missing(self):
        self.assertEqual(person_gaps(other_lines=["1 RESI", "2 DATE 1959"]), [])

    def test_census_pairs_with_residence(self):
        found = person_gaps(["1 RESI", "2 DATE 1906", "2 PLAC Musterdorf"],
                            ["1 CENS", "2 DATE 1 FEB 1906", "2 PLAC Musterdorf"])
        self.assertEqual(kinds(found), [("approximate_date", "census")])

    def _couple_gaps(self, main_marr, other_marr):
        def couple(xh, xw, f, marr):
            return (indi(xh, "Hans /Beispiel/", "M", birt="1800", fams=[f]),
                    indi(xw, "Anna /Muster/", "F", birt="1805", fams=[f]),
                    fam(f, xh, xw, extra=marr))
        m = tree(*couple("A1", "A2", "F1", main_marr))
        o = tree(*couple("B1", "B2", "G1", other_marr))
        return gaps.person_gaps(m, o, "A1", "B1", compare.match(m, o))

    def test_disagreeing_marriage_is_not_missing(self):
        self.assertEqual(self._couple_gaps(["1 MARR", "2 DATE 1850", "2 PLAC Bremen"],
                                           ["1 MARR", "2 DATE 12 MAY 1853"]), [])

    def test_undated_marriage_pairs_with_dated_one(self):
        found = self._couple_gaps(["1 MARR", "2 PLAC Bremen"],
                                  ["1 MARR", "2 DATE 1850", "2 PLAC Hamburg"])
        self.assertEqual(kinds(found), [("missing_date", "marriage")])

    def test_clashing_dates_give_no_place_line(self):
        found = person_gaps(["1 BURI", "2 DATE 1900"],
                            ["1 BURI", "2 DATE 1920", "2 PLAC Bremen"])
        self.assertEqual(found, [])

    def test_event_note_is_a_description(self):
        found = person_gaps(["1 BURI", "2 DATE 1900"],
                            ["1 BURI", "2 DATE 1900", "2 NOTE Familiengrab"])
        self.assertEqual(kinds(found), [("missing_description", "burial")])
        self.assertEqual(found[0].fix, 'add description "Familiengrab"')

    def test_event_with_only_a_note_is_missing(self):
        found = person_gaps(other_lines=["1 BURI", "2 NOTE Familiengrab"])
        self.assertEqual(kinds(found), [("missing_event", "burial")])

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


class Links(unittest.TestCase):
    def test_missing_father_link(self):
        m = tree(indi("A1", "Karl /Muster/", "M", birt="1800"),
                 indi("A2", "Paul /Muster/", "M", birt="1830"))
        o = tree(indi("B1", "Karl /Muster/", "M", birt="1800", fams=["G1"]),
                 indi("B2", "Paul /Muster/", "M", birt="1830", famc=["G1"]),
                 fam("G1", "B1", "", ["B2"]))
        found = gaps.link_gaps(m, o, compare.match(m, o))
        self.assertEqual(kinds(found), [("missing_link", "father")])
        self.assertEqual(found[0].who, "A2")
        self.assertEqual(found[0].fix,
                         "add Karl Muster (main @A1@) as father of Paul Muster (main @A2@)")

    def test_existing_link_not_reported(self):
        recs = lambda p: (indi(p + "1", "Karl /Muster/", "M", birt="1800", fams=[p + "F"]),
                          indi(p + "2", "Paul /Muster/", "M", birt="1830", famc=[p + "F"]),
                          fam(p + "F", p + "1", "", [p + "2"]))
        m, o = tree(*recs("A")), tree(*recs("B"))
        self.assertEqual(gaps.link_gaps(m, o, compare.match(m, o)), [])

    def test_spouse_link_once(self):
        m = tree(indi("A1", "Hans /Beispiel/", "M", birt="1800"),
                 indi("A2", "Anna /Muster/", "F", birt="1805"))
        o = tree(indi("B1", "Hans /Beispiel/", "M", birt="1800", fams=["G1"]),
                 indi("B2", "Anna /Muster/", "F", birt="1805", fams=["G1"]),
                 fam("G1", "B1", "B2"))
        found = gaps.link_gaps(m, o, compare.match(m, o))
        self.assertEqual(kinds(found), [("missing_link", "spouse")])


class Missing(unittest.TestCase):
    def test_missing_person_relation_to_matched(self):
        m = tree(indi("A1", "Karl /Muster/", "M", birt="1800"))
        o = tree(indi("B1", "Karl /Muster/", "M", birt="1800", fams=["G1"]),
                 indi("B2", "Clara /Muster/", "F", birt=("1830", "Bremen"), famc=["G1"]),
                 fam("G1", "B1", "", ["B2"]))
        people = gaps.missing_people(m, o, compare.match(m, o))
        self.assertEqual(len(people), 1)
        p = people[0]
        self.assertEqual((p.xref, p.name), ("B2", "Clara Muster"))
        self.assertEqual(p.birth["date"], "1830")
        self.assertEqual(p.birth["place"], "Bremen")
        self.assertEqual(p.relations, ["daughter of Karl Muster (main @A1@)"])

    def test_missing_person_marriage_listed(self):
        m = tree(indi("A1", "Hans /Beispiel/", "M", birt="1800"))
        o = tree(indi("B1", "Hans /Beispiel/", "M", birt="1800", fams=["G1"]),
                 indi("B2", "Greta /Probe/", "F", fams=["G1"]),
                 fam("G1", "B1", "B2", extra=["1 MARR", "2 DATE 1825", "2 PLAC Bremen"]))
        p = gaps.missing_people(m, o, compare.match(m, o))[0]
        self.assertEqual(p.relations, ["wife of Hans Beispiel (main @A1@)"])
        self.assertEqual(p.events, [{"event": "marriage", "with": "Hans Beispiel (main @A1@)",
                                     "date": "1825", "place": "Bremen",
                                     "description": "", "line": p.events[0]["line"]}])

    def test_relation_to_another_missing_person(self):
        m = tree(indi("A1", "Karl /Muster/", "M", birt="1800"))
        o = tree(indi("B1", "Otto /Fremd/", "M", birt="1700", fams=["G1"]),
                 indi("B2", "Ida /Fremd/", "F", birt="1730", famc=["G1"]),
                 fam("G1", "B1", "", ["B2"]))
        people = {p.xref: p for p in gaps.missing_people(m, o, compare.match(m, o))}
        self.assertEqual(people["B2"].relations, ["daughter of Otto Fremd (missing @B1@)"])
        self.assertEqual(people["B1"].relations, ["father of Ida Fremd (missing @B2@)"])

    def test_unnamed_missing_person(self):
        m = tree(indi("A1", "Karl /Muster/", "M", birt="1800"))
        o = tree(indi("B1", "Karl /Muster/", "M", birt="1800", fams=["G1"]),
                 "0 @B2@ INDI\n1 SEX F\n1 FAMS @G1@\n", fam("G1", "B1", "B2"))
        p = gaps.missing_people(m, o, compare.match(m, o))[0]
        self.assertEqual(p.name, "(no name)")

    def test_missing_people_sorted_attached_first(self):
        m = tree(indi("A1", "Karl /Zettel/", "M", birt="1800"))
        o = tree(indi("B1", "Karl /Zettel/", "M", birt="1800", fams=["G1"]),
                 indi("B2", "Ida /Zettel/", "F", famc=["G1"]),
                 indi("B3", "Otto /Abend/", "M", birt="1700"),
                 indi("B4", "Emil /Abend/", "M", birt="1650"),
                 fam("G1", "B1", "", ["B2"]))
        people = gaps.missing_people(m, o, compare.match(m, o))
        self.assertEqual([p.xref for p in people], ["B2", "B4", "B3"])
