"""The data service's operations, over a real database."""

import copy
import json
import sqlite3
import unittest

import support_db
from support_db import AGENT, ROOT, WHOOP

from fitbot.apps.data_service import build_refresh_facts
from fitbot.errors import FitbotError
from fitbot.persistence.connection import connect_read_only

H = 3_600_000
SLEEP = {"source_id": "s1", "start_time": "2026-11-25T17:30:00Z", "start_offset": "+05:30",
         "end_time": "2026-11-26T01:30:00Z", "end_offset": "+05:30",
         "reported_awake_ms": H // 2, "reported_light_ms": 4 * H, "reported_deep_ms": 2 * H,
         "reported_rem_ms": int(1.5 * H), "original_kind": "sleep", "original_id": "abc"}


class IngestTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()

    def tearDown(self):
        self.db.close()

    def error(self, caller, op, **fields):
        with self.assertRaises(FitbotError) as ctx:
            self.db.call(caller, op, **fields)
        return ctx.exception

    def row(self, sql, *args):
        return self.db.conn.execute(sql, args).fetchone()


class SourcesTest(IngestTest):
    def test_registering_is_idempotent_for_the_owner(self):
        self.assertTrue(self.db.call(WHOOP, "register_source", source="whoop")["registered"])
        self.assertFalse(self.db.call(WHOOP, "register_source", source="whoop")["registered"])

    def test_another_identity_cannot_take_or_write_a_source(self):
        self.db.call(WHOOP, "register_source", source="whoop")
        self.assertEqual(self.error(AGENT, "register_source", source="whoop").code, "source_taken")
        self.assertEqual(self.error(AGENT, "record_sleep_session", source="whoop",
                                    records=[SLEEP]).code, "not_owner")
        self.assertEqual(self.error(AGENT, "delete_sleep_session", source="whoop",
                                    source_ids=["s1"]).code, "not_owner")

    def test_an_unregistered_source(self):
        self.assertEqual(self.error(AGENT, "record_steps", source="nobody", records=[{}]).code,
                         "unknown_source")

    def test_only_root_hands_a_source_over(self):
        self.db.call(AGENT, "register_source", source="chat")
        self.assertEqual(self.error(AGENT, "adopt_source", source="chat", to_uid=1003,
                                    to_user="x").code, "forbidden")
        self.db.call(ROOT, "adopt_source", source="chat", to_uid=1003, to_user="x")
        self.assertEqual(self.error(AGENT, "record_steps", source="chat", records=[{}]).code,
                         "not_owner")


class RecordTest(IngestTest):
    def setUp(self):
        super().setUp()
        self.db.call(WHOOP, "register_source", source="whoop")

    def test_a_record_and_its_facts_are_stored(self):
        result = self.db.call(WHOOP, "record_sleep_session", source="whoop", records=[SLEEP])
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["ids"], [self.row("SELECT id FROM sleep_session")[0]])
        row = self.row("SELECT * FROM sleep_session")
        self.assertEqual((row["duration_ms"], row["total_sleep_ms"], row["unclassified_ms"]),
                         (8 * H, int(7.5 * H), 0))
        self.assertEqual((row["start_local"], row["original_id"], row["written_by"]),
                         ("2026-11-25T23:00:00.000+05:30", "abc", "fitbot_whoop"))

    def test_sending_a_record_again_replaces_it_and_its_parts(self):
        stages = [{"start_time": "2026-11-25T17:30:00Z", "end_time": "2026-11-25T21:30:00Z",
                   "stage": "light"},
                  {"start_time": "2026-11-25T21:30:00Z", "end_time": "2026-11-26T01:30:00Z",
                   "stage": "deep"}]
        first = {"source_id": "s2", "start_time": SLEEP["start_time"],
                 "end_time": SLEEP["end_time"], "stages": stages}
        self.db.call(WHOOP, "record_sleep_session", source="whoop", records=[first])
        again = {**first, "stages": stages[:1]}
        result = self.db.call(WHOOP, "record_sleep_session", source="whoop", records=[again])
        self.assertEqual((result["inserted"], result["updated"]), (0, 1))
        self.assertEqual(self.row("SELECT COUNT(*) FROM sleep_session_stages")[0], 1)
        self.assertEqual(self.row("SELECT total_sleep_ms FROM sleep_session")[0], 4 * H)

    def test_a_record_without_a_source_id_keeps_none_and_can_be_deleted_by_its_id(self):
        weighing = {"time": "2026-11-26T01:00:00Z", "weight": 72.4}
        first = self.db.call(WHOOP, "record_weight", source="whoop", records=[weighing])
        self.db.call(WHOOP, "record_weight", source="whoop", records=[weighing])
        self.assertEqual(self.row("SELECT COUNT(*), MAX(source_id) FROM weight")[:], (2, None))
        self.assertEqual(self.db.call(WHOOP, "delete_weight", source="whoop",
                                      ids=first["ids"])["deleted"], 1)
        self.assertEqual(self.error(AGENT, "delete_weight", source="whoop", ids=[1],
                                    source_ids=["a"]).code, "not_owner")
        self.assertEqual(self.error(WHOOP, "delete_weight", source="whoop", ids=[1],
                                    source_ids=["a"]).code, "invalid")

    def test_a_long_read_makes_a_write_busy_never_stuck(self):
        self.db.conn.execute("PRAGMA busy_timeout=50")
        reader = connect_read_only(self.db.path)
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM sources").fetchone()  # holds the read lock
        weighing = {"time": "2026-11-26T01:00:00Z", "weight": 72}
        self.assertEqual(self.error(WHOOP, "record_weight", source="whoop",
                                    records=[weighing]).code, "busy")
        self.assertFalse(self.db.conn.in_transaction)
        reader.execute("COMMIT")
        reader.close()
        self.assertEqual(self.db.call(WHOOP, "record_weight", source="whoop",
                                      records=[weighing])["inserted"], 1)

    def test_one_bad_record_rejects_the_whole_request(self):
        error = self.error(WHOOP, "record_weight", source="whoop", records=[
            {"source_id": "a", "time": "2026-11-26T01:00:00Z", "weight": 72},
            {"source_id": "b", "time": "2026-11-26T01:00:00Z", "weight": 2000}])
        self.assertEqual((error.code, error.details["record"], error.field), ("invalid", 1, "weight"))
        self.assertEqual(self.row("SELECT COUNT(*) FROM weight")[0], 0)

    def test_delete_takes_the_parts_with_it(self):
        self.db.call(WHOOP, "record_sleep_session", source="whoop", records=[{
            "source_id": "s3", "start_time": SLEEP["start_time"], "end_time": SLEEP["end_time"],
            "stages": [{"start_time": SLEEP["start_time"], "end_time": SLEEP["end_time"],
                        "stage": "light"}]}])
        self.assertEqual(self.db.call(WHOOP, "delete_sleep_session", source="whoop",
                                      source_ids=["s3", "nope"])["deleted"], 1)
        self.assertEqual(self.row("SELECT COUNT(*) FROM sleep_session_stages")[0], 0)

    def test_the_limits_come_from_the_settings(self):
        settings = copy.deepcopy(support_db.BUILD_SETTINGS)
        settings["ingest"]["max_records_per_request"] = 1
        small = support_db.TempDatabase(settings)
        try:
            small.call(WHOOP, "register_source", source="whoop")
            with self.assertRaises(FitbotError) as ctx:
                small.call(WHOOP, "record_weight", source="whoop", records=[
                    {"time": "2026-11-26T01:00:00Z", "weight": 1},
                    {"time": "2026-11-26T02:00:00Z", "weight": 1}])
            self.assertIn("at most 1", ctx.exception.message)
        finally:
            small.close()

    def test_every_operation_is_logged_with_the_os_identity(self):
        self.db.call(WHOOP, "record_weight", source="whoop",
                     records=[{"time": "2026-11-26T01:00:00Z", "weight": 72}])
        self.error(AGENT, "record_weight", source="whoop",
                   records=[{"time": "2026-11-26T01:00:00Z", "weight": 72}])
        log = [tuple(r) for r in self.db.conn.execute(
            "SELECT op, user, ok FROM ingest_log ORDER BY id")]
        self.assertEqual(log, [("register_source", "fitbot_whoop", 1),
                               ("record_weight", "fitbot_whoop", 1),
                               ("record_weight", "fitbot", 0)])


class OriginalsTest(IngestTest):
    def setUp(self):
        super().setUp()
        self.db.call(WHOOP, "register_source", source="whoop")

    def test_originals_are_kept_verbatim_and_replaced_when_resent(self):
        body = {"cycle_id": 9, "score": {"recovery_score": 61.0, "strain": 12.3}}
        self.db.call(WHOOP, "record_originals", source="whoop",
                     originals=[{"kind": "recovery", "source_id": 9, "body": body}])
        result = self.db.call(WHOOP, "record_originals", source="whoop",
                              originals=[{"kind": "recovery", "source_id": "9",
                                          "body": {**body, "v": 2}}])
        self.assertEqual((result["inserted"], result["updated"]), (0, 1))
        stored = json.loads(self.row("SELECT body FROM source_records")[0])
        self.assertEqual((stored["score"]["recovery_score"], stored["v"]), (61.0, 2))

    def test_an_original_can_be_deleted_when_the_source_deletes_it(self):
        self.db.call(WHOOP, "record_originals", source="whoop", originals=[
            {"kind": "workout", "source_id": "w1", "body": {}},
            {"kind": "sleep", "source_id": "w1", "body": {}}])
        self.assertEqual(self.db.call(WHOOP, "delete_originals", source="whoop",
                                      kind="workout", source_ids=["w1"])["deleted"], 1)
        self.assertEqual(self.row("SELECT kind FROM source_records")[0], "sleep")
        self.assertEqual(self.error(AGENT, "delete_originals", source="whoop", kind="sleep",
                                    source_ids=["w1"]).code, "not_owner")

    def test_an_original_needs_its_kind_id_and_body(self):
        for bad in ({"kind": "x", "source_id": "1"}, {"kind": "", "source_id": "1", "body": {}},
                    {"kind": "x", "source_id": "1", "body": [1]}):
            with self.subTest(bad=bad):
                self.assertEqual(self.error(WHOOP, "record_originals", source="whoop",
                                            originals=[bad]).code, "invalid")


class DescribeTest(IngestTest):
    def test_describe_lists_the_names_in_use(self):
        self.db.call(AGENT, "register_source", source="chat")
        session = {"start_time": "2026-11-26T12:00:00Z", "end_time": "2026-11-26T13:00:00Z"}
        self.db.call(AGENT, "record_exercise_session", source="chat", records=[
            {**session, "activity_name": "weightlifting"},
            {**session, "activity_name": "weightlifting"},
            {**session, "activity_name": "walk"}])
        described = self.db.call(AGENT, "describe")
        exercise = next(m for m in described["measures"] if m["name"] == "exercise_session")
        self.assertEqual(exercise["text_values"]["activity_name"][0],
                         {"source": "chat", "value": "weightlifting", "records": 2})
        self.assertEqual(exercise["records"], 3)
        self.assertIn("record_sleep_session", described["ops"])
        sleep = next(m for m in described["measures"] if m["name"] == "sleep_session")
        self.assertIn("total_sleep_ms", [f["name"] for f in sleep["facts"]])
        self.assertNotIn("original_id", exercise["text_values"])
        self.assertIn("never read from a timestamp", exercise["times"]["start_offset"])
        self.assertIn("original_kind", exercise["text_values"])


class RefreshFactsTest(IngestTest):
    def test_stored_facts_follow_the_current_definition(self):
        self.db.call(WHOOP, "register_source", source="whoop")
        self.db.call(WHOOP, "record_sleep_session", source="whoop", records=[SLEEP])
        refresh = build_refresh_facts(self.db.conn)
        self.assertEqual(refresh.execute(ROOT, {})["changed"], {})
        # As if an older release had stored a different value.
        self.db.conn.execute("UPDATE sleep_session SET total_sleep_ms = 1, duration_ms = 2")
        self.assertEqual(refresh.execute(ROOT, {})["changed"], {"sleep_session": 1})
        self.assertEqual(self.row("SELECT total_sleep_ms, duration_ms FROM sleep_session")[:],
                         (int(7.5 * H), 8 * H))


class ReadOnlyTest(IngestTest):
    def test_readers_can_query_but_never_write(self):
        self.db.call(WHOOP, "register_source", source="whoop")
        reader = connect_read_only(self.db.path)
        self.assertEqual(reader.execute("SELECT COUNT(*) FROM sources").fetchone()[0], 1)
        for sql in ("DELETE FROM sources", "CREATE TABLE mine (x)"):
            with self.subTest(sql=sql):
                with self.assertRaises(sqlite3.OperationalError):
                    reader.execute(sql)
        reader.close()


if __name__ == "__main__":
    unittest.main()
