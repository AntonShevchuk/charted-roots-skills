"""Name normalisation and similarity for cross-file person matching."""

from __future__ import annotations

import unittest

from crsync import namekey


class Norm(unittest.TestCase):
    def test_diacritics_and_eszett(self):
        self.assertEqual(namekey.norm("Müßig"), "mussig")

    def test_cyrillic(self):
        self.assertEqual(namekey.norm("Шевчук"), "shevchuk")

    def test_particles_dropped(self):
        self.assertEqual(namekey.tokens("von Testhausen"), ["testhausen"])

    def test_punctuation_collapsed(self):
        self.assertEqual(namekey.norm("  Anna-Maria  (Muster) "), "anna maria muster")


class Score(unittest.TestCase):
    def test_spelling_variant(self):
        self.assertGreater(namekey.name_score(
            "Maria", ["Testnauer"], "Maria", ["Testnaurer"]), 0.85)

    def test_given_subset(self):
        self.assertGreater(namekey.name_score(
            "Anna", ["Muster"], "Anna Margarethe", ["Muster"]), 0.9)

    def test_cyrillic_vs_latin(self):
        self.assertGreater(namekey.name_score(
            "Петро", ["Вигаданко"], "Petro", ["Vyhadanko"]), 0.85)

    def test_cyrillic_h_or_g(self):
        self.assertGreater(namekey.name_score(
            "Григорий", ["Вигаданко"], "Grigoriy", ["Vigadanko"]), 0.8)

    def test_different_people(self):
        self.assertLess(namekey.name_score(
            "Anna", ["Muster"], "Karl", ["Beispiel"]), 0.5)

    def test_same_surname_different_given(self):
        self.assertLess(namekey.name_score(
            "Anna", ["Muster"], "Karl", ["Muster"]), 0.75)

    def test_different_second_given_name_is_not_a_seed(self):
        # Johann / Anna lead most German given names; the rest tells people apart.
        self.assertLess(namekey.name_score(
            "Johann Adam", ["Muster"], "Johann Engelhardt", ["Muster"]), 0.85)

    def test_given_spelling_variants(self):
        self.assertGreater(namekey.name_score(
            "Carolina", ["Glassenappen"], "Caroline", ["Glasenapp"]), 0.8)

    def test_alt_surname(self):
        self.assertGreater(namekey.name_score(
            "Anna", ["Muster", "Beispiel"], "Anna", ["Beispiel"]), 0.9)

    def test_missing_surname_is_weaker(self):
        self.assertLess(namekey.name_score("Anna", [], "Anna", ["Muster"]), 0.8)


class PersonNames(unittest.TestCase):
    def test_from_individual(self):
        from crsync.gedcom import Individual
        ind = Individual(xref="I1", name="Anna Muster", given="Anna",
                         surname="Muster", alt_names=["Anna Beispiel"])
        self.assertEqual(namekey.person_names(ind), ("Anna", ["Muster", "Beispiel"]))

    def test_without_givn(self):
        from crsync.gedcom import Individual
        ind = Individual(xref="I1", name="Karl Otto Muster", surname="Muster")
        self.assertEqual(namekey.person_names(ind), ("Karl Otto", ["Muster"]))


if __name__ == "__main__":
    unittest.main()
