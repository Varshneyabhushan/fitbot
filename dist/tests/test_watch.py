"""The check-in monitors: facts only, stable output, quiet when there is nothing new."""

import datetime as dt
import unittest

import support_db
import support_whoop as W
from support_db import AGENT, WHOOP

from fitbot.apps import watch
from fitbot.integrations.whoop.sync import Held, Sync, Writer


class WatchTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()
        self.db.call(WHOOP, "register_source", source="whoop")
        self.api = W.FakeApi()
        held = Held(self.db.path)
        self.writer = Writer(lambda op, **f: self.db.call(WHOOP, op, **f), held)
        self.sync = Sync(self.api, self.writer, held, dt.timedelta(hours=48))

    def tearDown(self):
        self.db.close()

    def test_the_morning_waits_for_the_night_s_readings(self):
        self.api.add(W.sleep(), W.cycle())
        self.sync.poll_new()
        self.assertIsNone(watch.morning(self.db.conn))  # its breathing rate does not count
        self.api.add(W.recovery())
        self.sync.event({"type": "recovery.updated", "id": "s-1"})
        self.assertEqual(watch.morning(self.db.conn),
                         {"night": {"source": "whoop", "source_id": "s-1"}})

    def test_a_rescore_does_not_change_the_output(self):
        self.api.add(W.sleep(), W.cycle(), W.recovery(), W.workout())
        self.sync.poll_new()
        before = (watch.morning(self.db.conn), watch.workout(self.db.conn))
        self.api.add(W.recovery(hrv=40.0, updated="2026-11-27T08:00:00.000Z"))
        self.sync.event({"type": "recovery.updated", "id": "s-1"})
        self.assertEqual((watch.morning(self.db.conn), watch.workout(self.db.conn)), before)
        self.assertIsNone(watch.nap(self.db.conn))

    def test_sources_in_trouble(self):
        now = dt.datetime(2026, 11, 26, 18, 0, tzinfo=dt.timezone.utc)
        self.db.call(AGENT, "register_source", source="chat")  # never syncs: never stale
        self.assertIsNone(watch.sources(self.db.conn, 6, now))  # nothing has synced yet
        self.db.call(WHOOP, "report_sync", source="whoop", status="ok",
                     last_sync_at="2026-11-26T15:00:00Z")
        self.assertIsNone(watch.sources(self.db.conn, 6, now))
        self.assertEqual(watch.sources(self.db.conn, 2, now)["sources_in_trouble"][0]["problem"],
                         "no sync for over 2 hours")
        self.db.call(WHOOP, "report_sync", source="whoop", status="error", details="token expired")
        trouble = watch.sources(self.db.conn, 6, now)["sources_in_trouble"]
        self.assertEqual(trouble[0]["problem"], "last sync failed")


if __name__ == "__main__":
    unittest.main()
