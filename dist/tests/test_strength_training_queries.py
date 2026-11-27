"""The read-only strength-training queries, over data written by the operations."""

import unittest

import support_db
from support_db import AGENT

from fitbot.persistence import strength_training_queries as q
from fitbot.persistence.connection import connect_read_only


class QueriesTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()
        call = lambda op, **f: self.db.call(AGENT, op, **f)  # noqa: E731
        self.program = call("create_program", name="PPL", starts_on="2026-12-01")["id"]
        self.push = call("create_workout", program_id=self.program, name="Push", sets=[
            {"exercise": "Bench press", "repetitions_min": 5, "repetitions_max": 5,
             "load_min": 80, "load_max": 80},
            {"exercise": "Dips", "repetitions_min": 8, "repetitions_max": 12}])["id"]
        call("create_workout", name="Mobility")
        self.older = call("log_session", start_time="2026-12-01T12:00:00Z",
                          workout_id=self.push, sets=[
                              {"exercise": "Bench press", "repetitions": 5, "load": 77.5},
                              {"exercise": "Dips", "repetitions": 10}])["id"]
        self.newer = call("log_session", start_time="2026-12-03T12:00:00Z",
                          workout_id=self.push, sets=[
                              {"exercise": "bench press", "repetitions": 5, "load": 80}])["id"]
        self.read = connect_read_only(self.db.path)

    def tearDown(self):
        self.read.close()
        self.db.close()

    def test_programs_list_their_rotation_then_lone_workouts(self):
        programs = q.list_programs(self.read)
        self.assertEqual([(p["name"], [w["name"] for w in p["workouts"]]) for p in programs],
                         [("PPL", ["Push"]), (None, ["Mobility"])])

    def test_a_program_with_its_prescription(self):
        program = q.get_program(self.read, self.program)
        sets = program["workouts"][0]["sets"]
        self.assertEqual([(s["exercise"], s["repetitions_max"]) for s in sets],
                         [("Bench press", 5), ("Dips", 12)])
        self.assertIsNone(q.get_program(self.read, 999))

    def test_sessions_newest_first_within_a_period(self):
        self.assertEqual([(s["id"], s["workout"], s["sets"])
                          for s in q.list_sessions(self.read)],
                         [(self.newer, "Push", 1), (self.older, "Push", 2)])
        self.assertEqual([s["id"] for s in q.list_sessions(
            self.read, since="2026-12-02T00:00:00Z")], [self.newer])
        # 17:00 at +05:30 is 11:30 UTC: before the newer session's 12:00 start.
        self.assertEqual([s["id"] for s in q.list_sessions(
            self.read, since="2026-12-03T17:00:00+05:30")], [self.newer])
        self.assertEqual(q.list_sessions(self.read, since="2026-12-03T18:00:00+05:30"), [])

    def test_a_session_beside_its_plan(self):
        self.db.call(AGENT, "update_workout", id=self.push, sets=[{"exercise": "Row"}])
        session = q.get_session(self.read, self.older)
        self.assertEqual([s["repetitions"] for s in session["performed_sets"]], [5, 10])
        self.assertEqual([s["exercise"] for s in session["prescribed_sets"]],
                         ["Bench press", "Dips"])

    def test_an_exercise_history_newest_first(self):
        history = q.exercise_history(self.read, "BENCH PRESS")
        self.assertEqual([[s["load"] for s in t["sets"]] for t in history["sessions"]],
                         [[80.0], [77.5]])
        self.assertIsNone(q.exercise_history(self.read, "Deadlift"))

    def test_exercises_with_their_use(self):
        self.assertEqual([(e["name"], e["performed_sets"]) for e in q.list_exercises(self.read)],
                         [("Bench press", 2), ("Dips", 1)])


if __name__ == "__main__":
    unittest.main()
