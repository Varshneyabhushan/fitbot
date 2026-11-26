import unittest

import support  # noqa: F401  (sets the path)

from fitbot.errors import InvalidInput
from fitbot.utils import values as V


class TimeTest(unittest.TestCase):
    def test_times_are_stored_in_utc(self):
        utc = V.format_time(V.parse_time("2026-11-26T06:40:00+05:30", "t"))
        self.assertEqual(utc, "2026-11-26T01:10:00.000Z")

    def test_a_time_needs_its_offset(self):
        with self.assertRaises(InvalidInput):
            V.parse_time("2026-11-26T06:40:00", "t")
        with self.assertRaises(InvalidInput):
            V.parse_time(1764119400, "t")

    def test_local_time_from_utc_and_offset(self):
        self.assertEqual(V.local_time("2026-11-26T01:10:00.000Z", "+05:30"),
                         "2026-11-26T06:40:00.000+05:30")
        self.assertEqual(V.local_time("2026-11-26T01:10:00.000Z", "-08:00"),
                         "2026-11-25T17:10:00.000-08:00")

    def test_one_offset_is_written_one_way(self):
        self.assertEqual(V.format_offset(V.parse_offset("Z", "o")), "+00:00")
        self.assertEqual(V.format_offset(V.parse_offset("-09:30", "o")), "-09:30")

    def test_offsets_are_zone_offsets(self):
        for good in ("Z", "+00:00", "+05:45", "+14:00", "-12:00", "-09:30", "+18:00", "-18:00"):
            self.assertIsNotNone(V.parse_offset(good, "o"))
        for bad in ("0530", "+5:30", "+18:30", "-19:00", "+05:60", 5.5, "z"):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidInput):
                    V.parse_offset(bad, "o")


class ValueTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(V.check_number(140.0, "n", 1, 300, True), 140)
        for bad in ("5", True, float("nan"), 1.5, 0, 301):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidInput):
                    V.check_number(bad, "n", 1, 300, True)

    def test_no_bound_means_no_bound(self):
        self.assertEqual(V.check_number(-1e9, "n", None, None, False), -1e9)

    def test_text_has_no_length_limit(self):
        self.assertEqual(len(V.check_text("x" * 10_000, "t")), 10_000)

    def test_json_object(self):
        self.assertEqual(V.check_json_object({"a": 1}, "j", 100, 3), '{"a":1}')
        for bad in ([1], "x", None, {"a": float("nan")}, {"a": "x" * 200},
                    {"a": {"b": {"c": {}}}}):
            with self.subTest(bad=str(bad)[:20]):
                with self.assertRaises(InvalidInput) as ctx:
                    V.check_json_object(bad, "j", 100, 3)
                self.assertEqual(ctx.exception.field, "j")


if __name__ == "__main__":
    unittest.main()
