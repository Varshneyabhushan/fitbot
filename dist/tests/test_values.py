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

    def test_offsets_in_use(self):
        for good in ("+00:00", "+05:45", "+14:00", "-12:00", "-09:30"):
            self.assertIsNotNone(V.parse_offset(good, "o"))
        for bad in ("0530", "+5:30", "+14:30", "-12:30", "+05:60", 5.5):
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

    def test_text_has_no_limit_unless_given(self):
        self.assertEqual(len(V.check_text("x" * 10_000, "t", None)), 10_000)
        with self.assertRaises(InvalidInput):
            V.check_text("abc", "t", 2)

    def test_extra(self):
        self.assertEqual(V.check_extra({"a": 1}, 100, 3), '{"a":1}')
        self.assertEqual(V.check_extra(None, 100, 3), "{}")
        for bad in ([1], "x", {"a": float("nan")}, {"a": "x" * 200}, {"a": {"b": {"c": {}}}}):
            with self.subTest(bad=str(bad)[:20]):
                with self.assertRaises(InvalidInput):
                    V.check_extra(bad, 100, 3)


if __name__ == "__main__":
    unittest.main()
