"""The record model, checked with two small example measures."""

import unittest

import support  # noqa: F401  (sets the path)

from fitbot.domain.record import (INTERVAL, POINT, Measure, Part, check_record)
from fitbot.errors import InvalidInput
from fitbot.utils.schema import Field

READING = Measure("reading", "example", "a point measure", POINT,
                  (Field("value", "number", "a value", unit="u", required=True, low=0, high=10),),
                  adopted_from="an example standard")
SESSION = Measure(
    "session", "example", "an interval measure with parts", INTERVAL,
    (Field("note", "text", "a note"),), adopted_from="an example standard",
    parts=(Part("phases", "phases of the session", INTERVAL,
                (Field("kind", "choice", "which phase", required=True, choices=("a", "b")),),
                within_record=True, no_overlap=True),),
)


def check(measure, record):
    return check_record(measure, record, 16_384, 6)


def session(**overrides):
    record = {"source_id": "s1", "start_time": "2026-11-25T17:30:00Z",
              "start_offset": "+05:30", "end_time": "2026-11-26T01:10:00Z",
              "end_offset": "+05:30",
              "phases": [{"start_time": "2026-11-25T17:30:00Z",
                          "end_time": "2026-11-25T20:00:00Z", "kind": "a"},
                         {"start_time": "2026-11-25T20:00:00Z",
                          "end_time": "2026-11-26T01:10:00Z", "kind": "b"}]}
    record.update(overrides)
    return record


class TimeTest(unittest.TestCase):
    def test_a_point_has_a_time_and_its_local_time(self):
        row = check(READING, {"source_id": 7, "time": "2026-11-26T01:10:00Z",
                              "time_offset": "+05:30", "value": 3}).row
        self.assertEqual((row["source_id"], row["time"], row["time_local"]),
                         ("7", "2026-11-26T01:10:00.000Z", "2026-11-26T06:40:00.000+05:30"))

    def test_without_an_offset_there_is_no_local_time(self):
        row = check(READING, {"source_id": "r", "time": "2026-11-26T01:10:00Z", "value": 3}).row
        self.assertEqual((row["time_offset"], row["time_local"]), (None, None))

    def test_an_interval_has_both_ends_with_their_own_offsets(self):
        row = check(SESSION, session(end_offset="+04:00")).row
        self.assertEqual(row["start_local"], "2026-11-25T23:00:00.000+05:30")
        self.assertEqual(row["end_local"], "2026-11-26T05:10:00.000+04:00")

    def test_no_calendar_date_is_assigned(self):
        row = check(SESSION, session()).row
        self.assertFalse(any("date" in key for key in row))

    def test_a_utc_offset_written_z(self):
        row = check(READING, {"time": "2026-11-26T01:10:00Z", "time_offset": "Z", "value": 1}).row
        self.assertEqual((row["time_offset"], row["time_local"]),
                         ("+00:00", "2026-11-26T01:10:00.000+00:00"))

    def test_the_offset_is_never_guessed_from_the_timestamp(self):
        row = check(READING, {"time": "2026-11-26T06:40:00+05:30", "value": 1}).row
        self.assertEqual((row["time"], row["time_offset"]), ("2026-11-26T01:10:00.000Z", None))

    def test_the_end_is_after_the_start(self):
        with self.assertRaises(InvalidInput) as ctx:
            check(SESSION, session(end_time="2026-11-25T17:30:00Z", phases=[]))
        self.assertEqual(ctx.exception.field, "end_time")


class OriginTest(unittest.TestCase):
    def test_origin_uses_health_connect_vocabularies(self):
        row = check(READING, {"source_id": "r", "time": "2026-11-26T01:10:00Z", "value": 1,
                              "device_type": "fitness_band", "device_manufacturer": "Acme",
                              "recording_method": "automatically_recorded"}).row
        self.assertEqual((row["device_type"], row["recording_method"]),
                         ("fitness_band", "automatically_recorded"))
        with self.assertRaises(InvalidInput) as ctx:
            check(READING, {"source_id": "r", "time": "2026-11-26T01:10:00Z", "value": 1,
                            "device_type": "wristband"})
        self.assertEqual(ctx.exception.field, "device_type")

    def test_unknown_has_one_spelling(self):
        missing = check(READING, {"time": "2026-11-26T01:10:00Z", "value": 1}).row
        unknown = check(READING, {"time": "2026-11-26T01:10:00Z", "value": 1,
                                  "device_type": "unknown", "recording_method": "unknown"}).row
        self.assertEqual((missing["device_type"], unknown["device_type"],
                          unknown["recording_method"]), (None, None, None))

    def test_blank_optional_text_is_missing(self):
        row = check(READING, {"time": "2026-11-26T01:10:00Z", "value": 1, "device_model": " "}).row
        self.assertIsNone(row["device_model"])

    def test_source_id_is_optional(self):
        row = check(READING, {"time": "2026-11-26T01:10:00Z", "value": 1}).row
        self.assertIsNone(row["source_id"])
        for bad in ("", " ", True, 1.5):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidInput):
                    check(READING, {"source_id": bad, "time": "2026-11-26T01:10:00Z", "value": 1})


class MeasureTest(unittest.TestCase):
    def test_a_measure_says_which_standard_it_follows(self):
        with self.assertRaises(ValueError):
            Measure("m", "g", "doc", POINT, (), adopted_from=" ")


class FieldsTest(unittest.TestCase):
    def test_unknown_fields_point_to_extra(self):
        with self.assertRaises(InvalidInput) as ctx:
            check(READING, {"source_id": "r", "time": "2026-11-26T01:10:00Z", "value": 1,
                            "strain": 12})
        self.assertEqual(ctx.exception.field, "strain")
        self.assertIn("extra", ctx.exception.message)

    def test_extra_is_kept(self):
        row = check(READING, {"source_id": "r", "time": "2026-11-26T01:10:00Z", "value": 1,
                              "extra": {"strain": 12}}).row
        self.assertEqual(row["extra"], '{"strain":12}')

    def test_required_and_range(self):
        for bad in ({}, {"value": 11}, {"value": "1"}):
            with self.subTest(bad=bad):
                with self.assertRaises(InvalidInput) as ctx:
                    check(READING, {"source_id": "r", "time": "2026-11-26T01:10:00Z", **bad})
                self.assertEqual(ctx.exception.field, "value")


class PartsTest(unittest.TestCase):
    def test_parts_are_checked_and_returned(self):
        checked = check(SESSION, session())
        self.assertEqual([p["kind"] for p in checked.parts["phases"]], ["a", "b"])
        self.assertNotIn("phases", checked.row)

    def test_parts_have_times_but_no_offsets_of_their_own(self):
        part = check(SESSION, session()).parts["phases"][0]
        self.assertEqual(set(part), {"start_time", "end_time", "kind"})
        with_offset = session()
        with_offset["phases"][0]["start_offset"] = "+05:30"
        with self.assertRaises(InvalidInput) as ctx:
            check(SESSION, with_offset)
        self.assertEqual(ctx.exception.field, "phases[0].start_offset")

    def test_no_parts_is_fine(self):
        self.assertEqual(check(SESSION, session(phases=[])).parts["phases"], [])
        record = session()
        del record["phases"]
        self.assertEqual(check(SESSION, record).parts["phases"], [])

    def test_parts_lie_within_the_record(self):
        late = session()
        late["phases"][1]["end_time"] = "2026-11-26T02:00:00Z"
        with self.assertRaises(InvalidInput) as ctx:
            check(SESSION, late)
        self.assertEqual(ctx.exception.field, "phases[1]")

    def test_parts_do_not_overlap(self):
        overlapping = session()
        overlapping["phases"][1]["start_time"] = "2026-11-25T19:00:00Z"
        with self.assertRaises(InvalidInput) as ctx:
            check(SESSION, overlapping)
        self.assertEqual(ctx.exception.field, "phases")

    def test_part_errors_name_the_part(self):
        bad = session()
        bad["phases"][0]["kind"] = "c"
        with self.assertRaises(InvalidInput) as ctx:
            check(SESSION, bad)
        self.assertEqual(ctx.exception.field, "phases[0].kind")


if __name__ == "__main__":
    unittest.main()
