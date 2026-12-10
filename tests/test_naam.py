import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import naam  # noqa: E402

EX = os.path.join(os.path.dirname(__file__), "..", "examples")


def load(name):
    with open(os.path.join(EX, name), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


@pytest.mark.parametrize("row", load("dev_pairs.jsonl"), ids=lambda r: f"{r['a']} | {r['b']}")
def test_dev_pairs(row):
    assert (naam.compare(row["a"], row["b"]).decision != "different") == row["same"]


def test_doctest_in_module():
    import doctest
    assert doctest.testmod(naam).failed == 0


@pytest.mark.parametrize("roman,urdu", [("Rizwan", "رضوان"), ("Khurram", "خرم"), ("Fatima", "فاطمہ"), ("Shahzad", "شہزاد")])
def test_skeleton_is_script_independent(roman, urdu):
    assert naam.skeleton(roman) == naam.skeleton(urdu)


def test_colliding_skeletons_are_kept_apart():
    assert naam.skeleton("Hamid") == naam.skeleton("Ahmed")
    assert naam.compare("Hamid", "Ahmed").decision == "different"
    assert naam.compare("Mahmood Hussain", "Muhammad Hussain").decision == "different"


def test_father_name_decides():
    assert naam.compare("Fatima Bibi w/o Aslam", "Fatima Bibi w/o Akram").reason == "fathers' names differ"
    assert naam.compare("Ali Hassan s/o Ghulam Rasool", "Ali Hasan S/O Ghulam Rasul").decision == "same"


def test_abd_compounds():
    assert naam.parse("Abdur-Rehman").tokens[0].key == naam.parse("عبدالرحمن").tokens[0].key
    assert [t.key for t in naam.parse("Abdullah").tokens] == ["abdullah"]


def test_titles_dropped_and_initials_match():
    m = naam.compare("Engr. M. Usman", "Muhammad Osman")
    assert m.decision == "same"
    assert ("M", "Muhammad", 0.8) in m.pairs


def test_dedupe_groups():
    names = ["Muhammad Hussain", "Mohd Husain", "محمد حسین", "Mahmood Hussain", "Ayesha Khan", "Aisha Khan", "Ayesha Omar"]
    groups = [sorted(names[i] for i in g) for g in naam.dedupe(names)]
    assert sorted(["Mohd Husain", "Muhammad Hussain", "محمد حسین"]) in groups
    assert ["Aisha Khan", "Ayesha Khan"] in groups
    assert ["Mahmood Hussain"] in groups


def test_cli_exit_codes(capsys):
    assert naam.main(["Syed Ali Raza", "سید علی رضا"]) == 0
    assert naam.main(["Hamid Khan", "Ahmed Khan"]) == 1
