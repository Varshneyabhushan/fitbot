"""The WHOOP integration: its mapping, the sync over a fake WHOOP API and a real
database, and the webhook receiver."""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import support_db
import support_whoop as W
from support_db import WHOOP

from fitbot.adapters.whoop_webhook import Receiver, signature
from fitbot.errors import FitbotError
from fitbot.integrations.whoop import mapping
from fitbot.integrations.whoop.sync import Held, Sync, Writer, drain, take_queue

H = W.H
NOW = dt.datetime(2026, 11, 26, 18, 0, tzinfo=dt.timezone.utc)


class MappingTest(unittest.TestCase):
    def test_a_sleep_becomes_a_session_and_a_breathing_rate(self):
        m = mapping.sleep(W.sleep())
        session = m.records["sleep_session"][0]
        self.assertEqual((session["is_main_sleep"], session["reported_deep_ms"],
                          session["reported_unknown_ms"], session["start_offset"]),
                         (True, 2 * H, 0, "+05:30"))
        breathing = m.records["respiratory_rate"][0]
        self.assertEqual((breathing["time"], breathing["rate"]), (W.sleep()["end"], 15.2))
        self.assertEqual(m.left_out, [])

    def test_an_unscored_sleep_keeps_only_its_times(self):
        m = mapping.sleep(W.sleep(scored=False))
        self.assertNotIn("reported_deep_ms", m.records["sleep_session"][0])
        self.assertEqual(m.records["respiratory_rate"], [])

    def test_a_recovery_is_read_at_the_end_of_its_sleep(self):
        m = mapping.recovery(W.recovery(), W.sleep())
        self.assertEqual(m.source_id, "s-1")
        rhr = m.records["resting_heart_rate"][0]
        self.assertEqual((rhr["time"], rhr["beats_per_minute"]), (W.sleep()["end"], 52))

    def test_an_out_of_range_value_is_left_out_not_rejected(self):
        m = mapping.recovery(W.recovery(hrv=250.0), W.sleep())
        self.assertEqual(m.records["heart_rate_variability_rmssd"], [])
        self.assertEqual(len(m.records["resting_heart_rate"]), 1)
        self.assertIn("heart_rate_variability_rmssd", m.left_out[0])

    def test_a_cycle_gives_total_energy_and_steps_once_it_has_ended(self):
        m = mapping.cycle(W.cycle())
        self.assertAlmostEqual(m.records["total_calories_burned"][0]["energy"], 8869 / 4.184)
        self.assertEqual(m.records["steps"][0]["count"], 9000)
        self.assertEqual(mapping.cycle(W.cycle(end=None)).records,
                         {"total_calories_burned": [], "steps": []})
        self.assertEqual(mapping.cycle(W.cycle(steps=0)).records["steps"], [])

    def test_a_workout_keeps_whoop_s_name_and_not_its_energy(self):
        m = mapping.workout(W.workout(distance=5000.0))
        self.assertEqual(m.records["exercise_session"][0]["activity_name"], "weightlifting_msk")
        self.assertNotIn("energy", json.dumps(m.records))
        self.assertEqual(m.records["distance"][0]["distance"], 5000.0)


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()
        self.db.call(WHOOP, "register_source", source="whoop")
        self.api = W.FakeApi()
        self.held = Held(self.db.path)
        self.writer = Writer(lambda op, **f: self.db.call(WHOOP, op, **f), self.held)
        self.sync = Sync(self.api, self.writer, self.held, dt.timedelta(hours=48))

    def tearDown(self):
        self.db.close()

    def count(self, table, where="1"):
        return self.db.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]

    def night(self):
        self.api.add(W.sleep(), W.cycle(), W.recovery(), W.workout())

    def test_a_write_that_fails_part_way_is_redone_next_run(self):
        self.night()
        real = self.writer.call
        def failing(op, **f):
            if op == "record_sleep_session":
                raise FitbotError("down")
            return real(op, **f)
        self.writer.call = failing
        with self.assertRaises(FitbotError):
            self.sync.poll_new()
        self.writer.call = real
        self.sync.poll_new()
        self.assertEqual(self.count("sleep_session"), 1)

    def test_a_recovery_s_readings_move_with_its_sleep_s_end(self):
        self.night()
        self.sync.poll_new()
        self.api.add(W.sleep(end="2026-11-26T01:50:00.000Z", updated="2026-11-26T09:00:00.000Z"))
        self.sync.event({"type": "sleep.updated", "id": "s-1"})
        self.assertEqual(self.db.conn.execute("SELECT time FROM resting_heart_rate").fetchone()[0],
                         "2026-11-26T01:50:00.000Z")

    def test_a_record_missing_from_the_window_is_kept_unless_whoop_says_it_is_gone(self):
        self.night()
        self.sync.poll_new()
        self.api.collection = lambda path, start: []  # the list leaves everything out
        self.sync.check_window(NOW)
        self.assertEqual((self.count("sleep_session"), self.count("resting_heart_rate"),
                          self.count("exercise_session")), (1, 1, 1))

    def test_deleting_a_sleep_deletes_its_recovery(self):
        self.night()
        self.sync.poll_new()
        self.sync.event({"type": "sleep.deleted", "id": "s-1"})
        self.assertEqual((self.count("resting_heart_rate"),
                          self.count("source_records", "kind = 'recovery'")), (0, 0))

    def test_the_first_poll_reads_recoveries_as_a_list(self):
        self.night()
        self.sync.poll_new()
        self.assertNotIn("/v2/cycle/101/recovery", self.api.requests)
        self.assertEqual(self.count("resting_heart_rate"), 1)

    def test_a_sleep_event_brings_its_cycle_and_recovery(self):
        self.night()
        self.sync.event({"type": "sleep.updated", "id": "s-1"})
        self.assertEqual((self.count("sleep_session"), self.count("resting_heart_rate"),
                          self.count("steps"), self.count("source_records")), (1, 1, 1, 3))
        self.assertEqual(self.api.requests, ["/v2/activity/sleep/s-1", "/v2/cycle/101",
                                              "/v2/cycle/101/recovery"])

    def test_nothing_unchanged_is_written_again(self):
        self.night()
        self.sync.poll_new()
        writes = self.count("ingest_log", "op LIKE 'record_%'")
        self.writer.written.clear()
        self.sync.poll_new()
        self.sync.check_window(NOW)
        self.assertEqual(self.count("ingest_log", "op LIKE 'record_%'"), writes)
        self.assertEqual(self.writer.written, {})

    def test_the_hourly_poll_asks_only_for_what_is_new(self):
        self.night()
        self.sync.poll_new()
        self.api.requests.clear()
        self.sync.poll_new()
        # Four lists from the newest held record on, and nothing fetched by id.
        self.assertEqual(sorted(self.api.requests),
                         ["/v2/activity/sleep", "/v2/activity/workout", "/v2/cycle", "/v2/recovery"])

    def test_a_rescored_record_replaces_the_old_one(self):
        self.night()
        self.sync.poll_new()
        self.api.add(W.recovery(hrv=40.0, updated="2026-11-27T08:00:00.000Z"))
        self.sync.event({"type": "recovery.updated", "id": "s-1"})
        self.assertEqual(self.db.conn.execute(
            "SELECT heart_rate_variability_millis FROM heart_rate_variability_rmssd").fetchone()[0], 40.0)
        self.assertEqual(self.count("heart_rate_variability_rmssd"), 1)

    def test_a_deleted_workout_goes_with_its_original(self):
        self.night()
        self.sync.poll_new()
        self.sync.event({"type": "workout.deleted", "id": "w-1"})
        self.assertEqual((self.count("exercise_session"),
                          self.count("source_records", "kind = 'workout'")), (0, 0))

    def test_the_daily_check_deletes_what_whoop_no_longer_has(self):
        self.night()
        self.sync.poll_new()
        del self.api.workouts["w-1"]
        self.sync.check_window(NOW)
        self.assertEqual(self.count("exercise_session"), 0)
        self.assertEqual(self.count("sleep_session"), 1)

    def test_the_open_cycle_is_polled_until_it_ends(self):
        self.api.add(W.cycle(end=None))
        self.sync.poll_new()
        self.assertEqual(self.count("total_calories_burned"), 0)
        self.api.add(W.cycle())
        self.sync.poll_new()
        self.assertEqual(self.count("total_calories_burned"), 1)

    def test_the_body_measurement_is_written_only_when_it_changes(self):
        self.sync.body(NOW, "+05:30")
        self.sync.body(NOW + dt.timedelta(days=1), "+05:30")
        self.assertEqual((self.count("weight"), self.count("height")), (1, 1))
        self.api.body_record["weight_kilogram"] = 76.9
        self.sync.body(NOW + dt.timedelta(days=2), "+05:30")
        self.assertEqual((self.count("weight"), self.count("height")), (2, 1))
        self.api.body_record["max_heart_rate"] = 188  # not a weigh-in
        self.sync.body(NOW + dt.timedelta(days=3), "+05:30")
        self.assertEqual((self.count("weight"), self.count("height")), (2, 1))

    def test_workout_energy_is_one_join_away(self):
        self.night()
        self.sync.poll_new()
        kcal = self.db.conn.execute(
            "SELECT json_extract(o.body, '$.score.kilojoule') / 4.184 FROM exercise_session e"
            " JOIN source_records o ON o.source = e.source AND o.kind = e.original_kind"
            " AND o.source_id = e.original_id").fetchone()[0]
        self.assertAlmostEqual(kcal, 1500 / 4.184)

    def test_the_queue_is_emptied_first_and_a_failing_event_waits(self):
        with tempfile.TemporaryDirectory() as d:
            queue, waiting = Path(d) / "queue", Path(d) / "waiting"
            queue.mkdir()
            (queue / "1.json").write_text(json.dumps({"type": "sleep.updated", "id": "x"}))
            take_queue(queue, waiting)
            self.assertEqual(list(queue.iterdir()), [])

            def fail(_event):
                raise FitbotError("down")
            done, errors = drain(waiting, fail)
            self.assertEqual((done, len(errors)), (0, 1))
            self.assertEqual([p.name for p in waiting.iterdir()], ["1.json"])


class WebhookTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        base = Path(self.dir.name)
        self.queue = base / "queue"
        self.receiver = Receiver(b"secret", self.queue, base / "seen")

    def tearDown(self):
        self.dir.cleanup()

    def deliver(self, event, secret=b"secret"):
        body = json.dumps(event).encode()
        return self.receiver.receive("1764000000000", signature(secret, "1764000000000", body), body)

    def test_a_signed_event_is_queued_once(self):
        event = {"user_id": 7, "id": "s-1", "type": "sleep.updated", "trace_id": "t-1"}
        self.assertEqual(self.deliver(event), 204)
        self.assertEqual(self.deliver(event), 204)
        queued = list(self.queue.glob("*.json"))
        self.assertEqual(len(queued), 1)
        self.assertEqual(json.loads(queued[0].read_text())["id"], "s-1")

    def test_an_event_is_never_half_written_into_the_queue(self):
        self.deliver({"id": "s-1", "type": "sleep.updated", "trace_id": "t-2"})
        self.assertEqual([p.suffix for p in self.queue.iterdir()], [".json"])
        self.assertEqual(list((self.queue.parent / "incoming").iterdir()), [])

    def test_events_without_a_trace_id_are_told_apart_by_content(self):
        self.deliver({"id": "s-1", "type": "sleep.updated"})
        self.deliver({"id": "s-2", "type": "sleep.updated"})
        self.assertEqual(len(list(self.queue.glob("*.json"))), 2)

    def test_a_bad_signature_is_refused(self):
        self.assertEqual(self.deliver({"trace_id": "t"}, secret=b"wrong"), 401)
        self.assertEqual(list(self.queue.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
