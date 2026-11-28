"""The strength-training operations, against a real migrated database."""

import unittest

import support_db
from support_db import AGENT, WHOOP

from fitbot.errors import FitbotError

PUSH = [
    {"exercise": "Bench press", "set_type": "warmup", "repetitions_min": 10,
     "repetitions_max": 10, "load_min": 40, "load_max": 40},
    {"exercise": "Bench press", "repetitions_min": 5, "repetitions_max": 5, "load_min": 80,
     "load_max": 80, "rest_ms": 180_000, "amrap": True},
    {"exercise": "Overhead press", "repetitions_min": 8, "repetitions_max": 12,
     "rpe_min": 7, "rpe_max": 8},
]


class OpsTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()

    def tearDown(self):
        self.db.close()

    def call(self, op, **fields):
        return self.db.call(AGENT, op, **fields)

    def error(self, op, **fields):
        with self.assertRaises(FitbotError) as caught:
            self.call(op, **fields)
        return caught.exception

    def rows(self, sql, *args):
        return [tuple(r) for r in self.db.conn.execute(sql, args)]


class ProgramAndWorkoutTest(OpsTest):
    def test_a_program_with_a_rotation_of_workouts(self):
        program = self.call("create_program", name="PPL", starts_on="2026-12-01")["id"]
        push = self.call("create_workout", program_id=program, name="Push", sets=PUSH)
        pull = self.call("create_workout", program_id=program, name="Pull")
        self.assertEqual((push["position"], pull["position"]), (1, 2))
        self.assertEqual(len(push["set_ids"]), 3)
        self.assertEqual(self.rows(
            "SELECT e.name, p.position, p.repetitions_min, p.load_min, p.amrap"
            " FROM prescribed_set p JOIN exercise e ON e.id = p.exercise_id"
            " ORDER BY p.position"),
            [("Bench press", 1, 10, 40.0, None), ("Bench press", 2, 5, 80.0, 1),
             ("Overhead press", 3, 8, None, None)])

    def test_exercises_are_one_per_name_ignoring_case(self):
        self.call("create_workout", name="A", sets=[{"exercise": "Squat"},
                                                    {"exercise": " squat "}])
        self.assertEqual(self.rows("SELECT name FROM exercise"), [("Squat",)])

    def test_updating_a_workout_changes_only_what_is_given(self):
        rid = self.call("create_workout", name="Push", notes="heavy", sets=PUSH)["id"]
        self.call("update_workout", id=rid, name="Push A")
        self.assertEqual(self.rows("SELECT name, notes FROM workout"), [("Push A", "heavy")])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM prescribed_set"), [(3,)])
        self.call("update_workout", id=rid, notes=None, sets=PUSH[:1])
        self.assertEqual(self.rows("SELECT name, notes FROM workout"), [("Push A", None)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM prescribed_set"), [(1,)])

    def test_moving_a_workout_into_a_program_puts_it_at_the_end(self):
        program = self.call("create_program", name="PPL")["id"]
        self.call("create_workout", program_id=program, name="Push")
        legs = self.call("create_workout", name="Legs")["id"]
        self.assertEqual(self.call("update_workout", id=legs, program_id=program)["position"], 2)

    def test_leaving_a_program_leaves_its_place(self):
        program = self.call("create_program", name="PPL")["id"]
        push = self.call("create_workout", program_id=program, name="Push")["id"]
        self.assertIsNone(self.call("update_workout", id=push, program_id=None)["position"])

    def test_references_must_exist(self):
        self.assertEqual(self.error("create_workout", name="Push", program_id=99).code,
                         "not_found")
        self.assertEqual(self.error("update_program", id=99, name="x").code, "not_found")

    def test_one_bad_set_writes_nothing(self):
        err = self.error("create_workout", name="Push",
                         sets=[{"exercise": "Bench press"}, {"exercise": "Row", "load": -1}])
        self.assertEqual(err.field, "sets[1].load")
        self.assertEqual(self.rows("SELECT COUNT(*) FROM workout"), [(0,)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM exercise"), [(0,)])

    def test_deleting_a_program_leaves_its_workouts(self):
        program = self.call("create_program", name="PPL")["id"]
        self.call("create_workout", program_id=program, name="Push")
        self.call("delete_program", id=program)
        self.assertEqual(self.rows("SELECT name, program_id FROM workout"), [("Push", None)])

    def test_an_exercise_cannot_be_renamed_onto_another(self):
        self.call("create_workout", name="A", sets=[{"exercise": "Squat"},
                                                    {"exercise": "Back squat"}])
        squat = self.rows("SELECT id FROM exercise WHERE name = 'Squat'")[0][0]
        self.assertEqual(self.error("update_exercise", id=squat, name="back squat").field,
                         "name")
        self.assertEqual(self.call("update_exercise", id=squat, name="Low-bar squat")["name"],
                         "Low-bar squat")

    def test_an_exercise_on_its_own(self):
        made = self.call("create_exercise", name=" Dumbbell row ", unilateral=True)
        self.assertEqual(made["name"], "Dumbbell row")
        self.assertEqual(self.rows("SELECT name, unilateral FROM exercise"),
                         [("Dumbbell row", 1)])
        self.assertEqual(self.error("create_exercise", name="dumbbell ROW").field, "name")
        self.call("create_workout", name="Pull", sets=[{"exercise": "Dumbbell row"}])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM exercise"), [(1,)])

    def test_only_an_exercise_no_set_names_can_be_deleted(self):
        unused = self.call("create_exercise", name="Typo")["id"]
        self.call("create_workout", name="A", sets=[{"exercise": "Squat"}])
        squat = self.rows("SELECT id FROM exercise WHERE name = 'Squat'")[0][0]
        refused = self.error("delete_exercise", id=squat)
        self.assertEqual((refused.code, refused.details["sets"]), ("in_use", 1))
        self.assertEqual(self.call("delete_exercise", id=unused)["deleted"], 1)
        self.assertEqual(self.rows("SELECT name FROM exercise"), [("Squat",)])
        self.assertEqual(self.error("delete_exercise", id=unused).code, "not_found")


class SessionTest(OpsTest):
    def test_a_session_as_it_happens(self):
        workout = self.call("create_workout", name="Push", sets=PUSH)["id"]
        session = self.call("start_session", workout_id=workout, start_offset="+05:30")
        sid = session["id"]
        first = self.call("log_set", session_id=sid, exercise="Bench press",
                          set_type="warmup", repetitions=10, load=40)
        second = self.call("log_set", session_id=sid, exercise="bench press",
                           repetitions=5, load=80, rpe=8)
        self.assertEqual((first["position"], second["position"]), (1, 2))
        self.assertEqual(first["exercise_id"], second["exercise_id"])
        self.call("update_set", id=second["id"], repetitions=4)
        self.call("update_session", id=sid, end_time="2099-01-01T00:00:00Z", rpe=7)
        self.assertEqual(self.rows("SELECT repetitions, load, rpe FROM performed_set"
                                   " ORDER BY position"), [(10, 40.0, None), (4, 80.0, 8.0)])
        end, rpe, local = self.rows("SELECT end_time, rpe, start_local FROM training_session")[0]
        self.assertEqual((end, rpe), ("2099-01-01T00:00:00.000Z", 7.0))
        self.assertTrue(local.endswith("+05:30"))

    def test_assisted_and_weighted_on_one_scale(self):
        sid = self.call("start_session")["id"]
        for load in (-30, 0, 10):
            self.call("log_set", session_id=sid, exercise="Pull-up", repetitions=5,
                      load=load, to_failure=load == 10)
        self.assertEqual(self.rows("SELECT load, to_failure FROM performed_set"
                                   " ORDER BY position"),
                         [(-30.0, 0), (0.0, 0), (10.0, 1)])

    def plan(self, session_id):
        return self.rows("SELECT e.name, p.position, p.load_max FROM prescribed_set p"
                         " JOIN exercise e ON e.id = p.exercise_id"
                         " WHERE p.training_session_id = ? ORDER BY p.position", session_id)

    def test_a_session_keeps_the_plan_it_started_with(self):
        workout = self.call("create_workout", name="Push", sets=PUSH)["id"]
        sid = self.call("start_session", workout_id=workout)
        self.assertEqual(sid["prescribed_sets"], 3)
        self.call("update_workout", id=workout, sets=[{"exercise": "Bench press",
                                                       "load_min": 85, "load_max": 85}])
        self.assertEqual(self.plan(sid["id"]), [("Bench press", 1, 40.0),
                                                ("Bench press", 2, 80.0),
                                                ("Overhead press", 3, None)])
        self.call("delete_workout", id=workout)
        self.assertEqual(len(self.plan(sid["id"])), 3)

    def test_the_plan_for_the_day_can_be_changed(self):
        workout = self.call("create_workout", name="Push", sets=PUSH)["id"]
        sid = self.call("start_session", workout_id=workout)["id"]
        self.call("update_session", id=sid, prescribed_sets=[
            {"exercise": "Bench press", "load_min": 70, "load_max": 70}])
        self.assertEqual(self.plan(sid), [("Bench press", 1, 70.0)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM prescribed_set WHERE workout_id = ?",
                                   workout), [(3,)])
        err = self.error("update_session", id=sid, prescribed_sets=[{"exercise": "Row",
                                                                     "load_min": 5000}])
        self.assertEqual(err.field, "prescribed_sets[0].load_min")
        self.assertEqual(self.plan(sid), [("Bench press", 1, 70.0)])

    def test_a_session_given_its_own_plan_does_not_copy_the_workout(self):
        workout = self.call("create_workout", name="Push", sets=PUSH)["id"]
        sid = self.call("start_session", workout_id=workout, prescribed_sets=[
            {"exercise": "Dips"}])["id"]
        self.assertEqual(self.plan(sid), [("Dips", 1, None)])

    def test_linking_a_workout_later_copies_its_plan_once(self):
        workout = self.call("create_workout", name="Push", sets=PUSH)["id"]
        sid = self.call("start_session")["id"]
        self.assertEqual(self.call("update_session", id=sid,
                                   workout_id=workout)["prescribed_sets"], 3)
        other = self.call("create_workout", name="Legs", sets=[{"exercise": "Squat"}])["id"]
        self.assertNotIn("prescribed_sets", self.call("update_session", id=sid,
                                                      workout_id=other))
        self.assertEqual(len(self.plan(sid)), 3)

    def test_each_side_is_its_own_set(self):
        sid = self.call("start_session")["id"]
        for side, reps in (("left", 10), ("right", 9)):
            self.call("log_set", session_id=sid, exercise="Bulgarian split squat",
                      side=side, repetitions=reps, load=12, duration_ms=45_000)
        exercise = self.rows("SELECT id FROM exercise")[0][0]
        self.call("update_exercise", id=exercise, unilateral=True)
        self.assertEqual(self.rows("SELECT unilateral FROM exercise"), [(1,)])
        self.assertEqual(self.rows("SELECT side, repetitions FROM performed_set"
                                   " ORDER BY position"), [("left", 10), ("right", 9)])
        self.assertEqual(self.error("log_set", session_id=sid, exercise="Lunge",
                                    side="both").field, "side")

    def test_a_session_logged_afterwards(self):
        result = self.call("log_session", start_time="2026-11-27T12:30:00Z",
                           end_time="2026-11-27T13:30:00Z",
                           sets=[{"exercise": "Squat", "repetitions": 5, "load": 100}] * 3)
        self.assertEqual(len(result["set_ids"]), 3)
        self.assertEqual(self.rows("SELECT position FROM performed_set ORDER BY position"),
                         [(1,), (2,), (3,)])

    def test_a_session_links_to_the_device_session(self):
        self.db.call(WHOOP, "register_source", source="whoop")
        device = self.db.call(WHOOP, "record_exercise_session", source="whoop", records=[{
            "source_id": "w1", "start_time": "2026-11-27T12:30:00Z",
            "end_time": "2026-11-27T13:30:00Z", "activity_name": "Weightlifting"}])["ids"][0]
        sid = self.call("log_session", start_time="2026-11-27T12:30:00Z",
                        exercise_session_id=device, sets=[])["id"]
        self.assertEqual(self.error("update_session", id=sid, exercise_session_id=999).code,
                         "not_found")
        self.db.call(WHOOP, "delete_exercise_session", source="whoop", ids=[device])
        self.assertEqual(self.rows("SELECT exercise_session_id FROM training_session"),
                         [(None,)])

    def test_deleting_a_session_deletes_its_sets_and_a_workout_keeps_them(self):
        workout = self.call("create_workout", name="Push", sets=PUSH)["id"]
        sid = self.call("start_session", workout_id=workout)["id"]
        self.call("log_set", session_id=sid, exercise="Bench press", repetitions=5)
        self.call("delete_workout", id=workout)
        self.assertEqual(self.rows("SELECT workout_id FROM training_session"), [(None,)])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM performed_set"), [(1,)])
        self.call("delete_session", id=sid)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM performed_set"), [(0,)])

    def test_a_session_can_be_reopened(self):
        sid = self.call("start_session", start_time="2026-11-28T12:00:00Z")["id"]
        self.call("update_session", id=sid, end_time="2026-11-28T13:00:00Z",
                  end_offset="+05:30")
        self.call("update_session", id=sid, end_time=None)
        self.assertEqual(self.rows("SELECT end_time, end_offset, end_local FROM"
                                   " training_session"), [(None, None, None)])

    def test_the_log_keeps_what_an_edit_or_delete_replaced(self):
        sid = self.call("start_session")["id"]
        set_id = self.call("log_set", session_id=sid, exercise="Squat", repetitions=5,
                           load=100)["id"]
        self.call("update_set", id=set_id, load=105)
        self.call("delete_session", id=sid)
        import json
        edit, delete = [json.loads(r[0]) for r in self.rows(
            "SELECT detail FROM ingest_log WHERE op IN ('update_set', 'delete_session')"
            " ORDER BY id")]
        self.assertEqual(edit["before"]["load"], 100)
        self.assertEqual(delete["before"]["id"], sid)
        self.assertEqual([s["load"] for s in delete["before_sets"]], [105])

    def test_a_set_needs_a_session_that_exists(self):
        self.assertEqual(self.error("log_set", session_id=5, exercise="Squat").code,
                         "not_found")
        self.assertEqual(self.error("log_set", exercise="Squat").field, "session_id")

    def test_every_write_is_logged_with_who_made_it(self):
        sid = self.call("start_session")["id"]
        self.call("log_set", session_id=sid, exercise="Squat")
        self.error("log_set", session_id=sid, exercise="Squat", load=5000)
        self.assertEqual(self.rows("SELECT op, user, measure, ok FROM ingest_log ORDER BY id"),
                         [("start_session", "fitbot", "training_session", 1),
                          ("log_set", "fitbot", "performed_set", 1),
                          ("log_set", "fitbot", None, 0)])


if __name__ == "__main__":
    unittest.main()
