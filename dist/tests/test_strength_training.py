"""The strength-training domain: what a program, workout, set and session accept."""

import unittest

import support  # noqa: F401  (puts dist/lib on the path)

from fitbot.domain import strength_training as st
from fitbot.errors import InvalidInput


class ProgramTest(unittest.TestCase):
    def test_a_name_is_enough(self):
        row = st.check_program({"name": " PPL "})
        self.assertEqual(row, {"name": "PPL", "goal": None, "starts_on": None,
                               "ends_on": None, "notes": None})

    def test_dates_are_local_dates(self):
        row = st.check_program({"name": "PPL", "starts_on": "2026-12-01",
                                "ends_on": "2027-02-28"})
        self.assertEqual((row["starts_on"], row["ends_on"]), ("2026-12-01", "2027-02-28"))
        with self.assertRaises(InvalidInput) as caught:
            st.check_program({"name": "PPL", "starts_on": "1 Dec"})
        self.assertEqual(caught.exception.field, "starts_on")

    def test_it_cannot_end_before_it_starts(self):
        with self.assertRaises(InvalidInput) as caught:
            st.check_program({"name": "PPL", "starts_on": "2026-12-01",
                              "ends_on": "2026-11-01"})
        self.assertEqual(caught.exception.field, "ends_on")

    def test_unknown_fields_are_refused(self):
        with self.assertRaises(InvalidInput):
            st.check_program({"name": "PPL", "status": "active"})


class SetTest(unittest.TestCase):
    def test_a_set_needs_only_its_exercise(self):
        row = st.check_performed_set({"exercise": "Bench press"})
        self.assertEqual(row["exercise"], "Bench press")
        self.assertIsNone(row["repetitions"])
        self.assertIsNone(row["time"])

    def test_five_at_one_hundred(self):
        row = st.check_performed_set({"exercise": "Squat", "repetitions": 5, "load": 100,
                                      "rpe": 8.5, "set_type": "working"})
        self.assertEqual((row["repetitions"], row["load"], row["rpe"]), (5, 100, 8.5))

    def test_ranges_catch_unit_mistakes(self):
        for field, value in (("load", 2200), ("rpe", 11), ("repetitions", -1),
                             ("rir", -1), ("duration_ms", -5)):
            with self.subTest(field=field):
                with self.assertRaises(InvalidInput) as caught:
                    st.check_performed_set({"exercise": "Squat", field: value}, "sets[0].")
                self.assertEqual(caught.exception.field, f"sets[0].{field}")

    def test_set_types_are_the_training_vocabulary(self):
        for kind in ("warmup", "working", "top", "backoff", "drop"):
            st.check_performed_set({"exercise": "Squat", "set_type": kind})
        for kind in ("normal", "failure"):
            with self.subTest(kind=kind), self.assertRaises(InvalidInput):
                st.check_performed_set({"exercise": "Squat", "set_type": kind})

    def test_failure_is_an_outcome_of_a_performed_set(self):
        row = st.check_performed_set({"exercise": "Squat", "set_type": "working",
                                      "to_failure": True})
        self.assertIs(row["to_failure"], True)
        with self.assertRaises(InvalidInput):
            st.check_prescribed_set({"exercise": "Squat", "to_failure": True})

    def test_assistance_is_negative_load(self):
        self.assertEqual(st.check_performed_set({"exercise": "Dip", "load": -25})["load"], -25)
        with self.assertRaises(InvalidInput):
            st.check_performed_set({"exercise": "Dip", "load": -1500})

    def test_a_set_time_is_stored_in_utc(self):
        row = st.check_performed_set({"exercise": "Squat",
                                      "time": "2026-11-28T18:05:00+05:30"})
        self.assertEqual(row["time"], "2026-11-28T12:35:00.000Z")

    def test_targets_are_optional_and_any_may_stand_alone(self):
        row = st.check_prescribed_set({"exercise": "Row"})
        self.assertTrue(all(row[n] is None for pair in st.RANGES for n in pair))
        row = st.check_prescribed_set({"exercise": "Squat", "amrap": True,
                                       "intensity_pct_1rm": 85, "rpe_max": 9})
        self.assertEqual((row["amrap"], row["intensity_pct_1rm"], row["rpe_min"]),
                         (True, 85, None))

    def test_no_range_can_be_upside_down(self):
        for least, most in st.RANGES:
            with self.subTest(range=least), self.assertRaises(InvalidInput) as caught:
                st.check_prescribed_set({"exercise": "Row", least: 8, most: 7})
            self.assertEqual(caught.exception.field, most)

    def test_a_prescribed_set_has_no_time_and_a_performed_set_no_rest(self):
        with self.assertRaises(InvalidInput):
            st.check_prescribed_set({"exercise": "Row", "time": "2026-11-28T12:00:00Z"})
        with self.assertRaises(InvalidInput):
            st.check_performed_set({"exercise": "Row", "rest_ms": 90_000})


class SessionTest(unittest.TestCase):
    def test_in_progress_has_no_end(self):
        row = st.check_session({"start_time": "2026-11-28T12:30:00Z", "start_offset": "+05:30"})
        self.assertEqual(row["start_local"], "2026-11-28T18:00:00.000+05:30")
        self.assertIsNone(row["end_time"])
        self.assertIsNone(row["end_local"])

    def test_the_start_is_required(self):
        with self.assertRaises(InvalidInput) as caught:
            st.check_session({"notes": "felt good"})
        self.assertEqual(caught.exception.field, "start_time")

    def test_the_end_is_after_the_start(self):
        with self.assertRaises(InvalidInput) as caught:
            st.check_session({"start_time": "2026-11-28T12:30:00Z",
                              "end_time": "2026-11-28T12:00:00Z"})
        self.assertEqual(caught.exception.field, "end_time")

    def test_an_end_offset_needs_an_end(self):
        with self.assertRaises(InvalidInput) as caught:
            st.check_session({"start_time": "2026-11-28T12:30:00Z", "end_offset": "+05:30"})
        self.assertEqual(caught.exception.field, "end_offset")


if __name__ == "__main__":
    unittest.main()
