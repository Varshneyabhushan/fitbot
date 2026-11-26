"""The measures: the catalogue is complete and consistent, and records of each check."""

import re
import unittest

import support  # noqa: F401  (sets the path)

from fitbot.domain import sleep
from fitbot.domain.measures import MEASURES
from fitbot.domain.record import check_record
from fitbot.errors import InvalidInput

H = 3_600_000


def check(name, record):
    return check_record(MEASURES[name], record, 16_384, 6)


class CatalogueTest(unittest.TestCase):
    def test_only_measures_a_source_provides(self):
        self.assertEqual(set(MEASURES), {
            "steps", "distance", "total_calories_burned", "exercise_session", "weight",
            "height", "sleep_session", "resting_heart_rate", "heart_rate_variability_rmssd",
            "oxygen_saturation", "respiratory_rate"})

    def test_every_measure_names_its_standard(self):
        for m in MEASURES.values():
            self.assertTrue(m.adopted_from.startswith(("Health Connect", "IEEE")), m.name)

    def test_names_are_snake_case(self):
        snake = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
        for m in MEASURES.values():
            names = [m.name, *(f.name for f in m.fields), *(p.name for p in m.parts),
                     *(f.name for p in m.parts for f in p.fields)]
            for name in names:
                self.assertRegex(name, snake, f"{m.name}: {name}")

    def test_every_number_has_a_unit(self):
        for m in MEASURES.values():
            for f in [*m.fields, *(f for p in m.parts for f in p.fields)]:
                if f.kind in ("number", "integer"):
                    self.assertIsNotNone(f.unit, f"{m.name}.{f.name}")

    def test_rules_describe_themselves(self):
        described = MEASURES["sleep_session"].describe()
        self.assertIn("no longer than the session", described["rules"])

    def test_the_only_coded_list_is_the_one_a_fact_depends_on(self):
        choices = {(m.name, f.name) for m in MEASURES.values()
                   for f in [*m.fields, *(f for p in m.parts for f in p.fields)]
                   if f.kind == "choice"}
        self.assertEqual(choices, {("sleep_session", "stage")})
        self.assertEqual(len(sleep.STAGE_TYPES), 8)


class MeasureRecordsTest(unittest.TestCase):
    def test_a_point_measure(self):
        row = check("resting_heart_rate", {"time": "2026-11-26T01:30:00Z", "time_offset": "+05:30",
                                           "beats_per_minute": 52}).row
        self.assertEqual(row["beats_per_minute"], 52)
        for bad in (0, 301, 52.5):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidInput):
                    check("resting_heart_rate", {"time": "2026-11-26T01:30:00Z",
                                                 "beats_per_minute": bad})

    def test_an_interval_measure(self):
        row = check("steps", {"start_time": "2026-11-26T00:00:00Z",
                              "end_time": "2026-11-26T01:00:00Z", "count": 900}).row
        self.assertEqual(row["count"], 900)
        with self.assertRaises(InvalidInput):
            check("steps", {"start_time": "2026-11-26T00:00:00Z",
                            "end_time": "2026-11-26T01:00:00Z", "count": 0})

    def test_an_activity_keeps_the_source_s_own_name(self):
        session = {"start_time": "2026-11-26T12:00:00Z", "end_time": "2026-11-26T13:00:00Z"}
        for name in ("Weightlifting_MSK", "lacrosse", "pickleball"):
            with self.subTest(name=name):
                self.assertEqual(check("exercise_session", {**session, "activity_name": name})
                                 .row["activity_name"], name)
        self.assertIsNone(check("exercise_session", session).row["activity_name"])

class SleepTest(unittest.TestCase):
    SESSION = {"start_time": "2026-11-25T17:30:00Z", "end_time": "2026-11-26T01:30:00Z"}

    def stages(self, *spans):
        return [{"start_time": f"2026-11-{d}:00Z", "end_time": f"2026-11-{e}:00Z", "stage": s}
                for d, e, s in spans]

    def times(self, record):
        checked = check("sleep_session", record)
        return sleep.stage_times(checked.row, checked.parts["stages"])

    def test_stage_intervals(self):
        t = self.times({**self.SESSION, "is_main_sleep": True, "stages": self.stages(
            ("25T17:30", "25T17:45", "awake"), ("25T17:45", "25T21:45", "light"),
            ("25T21:45", "25T23:45", "deep"), ("25T23:45", "26T01:15", "rem"),
            ("26T01:15", "26T01:30", "awake_in_bed"))})
        self.assertEqual((t.total_sleep_ms, t.unclassified_ms), (int(7.5 * H), 0))
        self.assertEqual((t.per_stage_ms["deep"], t.per_stage_ms["awake"]), (2 * H, H // 4))

    def test_session_duration_is_not_time_in_bed(self):
        checked = check("sleep_session", {**self.SESSION, "stages": self.stages(
            ("25T17:30", "25T18:30", "out_of_bed"), ("25T18:30", "26T01:30", "light"))})
        self.assertEqual(sleep.session_duration_ms(checked.row), 8 * H)
        t = sleep.stage_times(checked.row, checked.parts["stages"])
        self.assertEqual((t.per_stage_ms["out_of_bed"], t.total_sleep_ms), (H, 7 * H))

    def test_reported_time_per_stage(self):
        t = self.times({**self.SESSION, "reported_awake_ms": H // 2, "reported_light_ms": 4 * H,
                        "reported_deep_ms": 2 * H, "reported_rem_ms": int(1.5 * H)})
        self.assertEqual((t.total_sleep_ms, t.unclassified_ms), (int(7.5 * H), 0))

    def test_a_stage_not_reported_is_missing_not_zero(self):
        t = self.times({**self.SESSION, "reported_light_ms": 4 * H})
        self.assertIsNone(t.per_stage_ms["deep"])
        self.assertEqual((t.total_sleep_ms, t.unclassified_ms), (4 * H, 4 * H))

    def test_a_reported_zero_is_known(self):
        t = self.times({**self.SESSION, "reported_light_ms": 0, "reported_awake_ms": 8 * H})
        self.assertEqual(t.total_sleep_ms, 0)

    def test_sleep_not_known_is_never_zero(self):
        only_awake = self.times({**self.SESSION, "reported_awake_ms": H})
        self.assertIsNone(only_awake.total_sleep_ms)
        partly_awake = self.times({**self.SESSION, "stages": self.stages(
            ("25T17:30", "25T18:30", "awake"))})
        self.assertIsNone(partly_awake.total_sleep_ms)
        all_unknown = self.times({**self.SESSION, "stages": self.stages(
            ("25T17:30", "26T01:30", "unknown"))})
        self.assertEqual((all_unknown.total_sleep_ms, all_unknown.unclassified_ms), (None, 8 * H))
        nothing = self.times(self.SESSION)
        self.assertIsNone(nothing.total_sleep_ms)

    def test_awake_all_session_is_known_zero(self):
        t = self.times({**self.SESSION, "stages": self.stages(("25T17:30", "26T01:30", "awake"))})
        self.assertEqual(t.total_sleep_ms, 0)

    def test_gaps_between_stages_are_unclassified(self):
        t = self.times({**self.SESSION, "stages": self.stages(
            ("25T17:30", "25T21:30", "light"), ("25T22:30", "26T01:30", "deep"))})
        self.assertEqual((t.total_sleep_ms, t.unclassified_ms), (7 * H, H))

    def test_intervals_are_used_when_both_are_given(self):
        t = self.times({**self.SESSION, "reported_light_ms": 7 * H,
                        "stages": self.stages(("25T17:30", "25T19:30", "light"))})
        self.assertEqual(t.total_sleep_ms, 2 * H)

    def test_the_reported_times_fit_in_the_session_together(self):
        with self.assertRaises(InvalidInput):
            check("sleep_session", {**self.SESSION, "reported_light_ms": 9 * H})
        with self.assertRaises(InvalidInput):
            check("sleep_session", {**self.SESSION, "reported_light_ms": 7 * H,
                                    "reported_deep_ms": 7 * H})
        check("sleep_session", {**self.SESSION, "reported_light_ms": 4 * H,
                                "reported_deep_ms": 4 * H})

    def test_main_sleep_is_missing_unless_the_source_says(self):
        self.assertIsNone(check("sleep_session", self.SESSION).row["is_main_sleep"])

    def test_stages_do_not_overlap(self):
        with self.assertRaises(InvalidInput):
            check("sleep_session", {**self.SESSION, "stages": self.stages(
                ("25T17:30", "25T20:00", "light"), ("25T19:00", "25T21:00", "deep"))})


if __name__ == "__main__":
    unittest.main()
