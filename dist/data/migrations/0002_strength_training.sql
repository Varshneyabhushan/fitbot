-- Strength training: programs, workouts and exercises, and the sets planned and done
-- (docs/domain.md, Strength training; lib/fitbot/domain/strength_training.py).
--
-- These rows have no source: the person or the agent writes them, and ingest_log
-- records who. Sets are flat: each names its exercise and its position.

-- A training program: a rotation of workouts over a period.
CREATE TABLE program (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    goal        TEXT,
    starts_on   TEXT,
    ends_on     TEXT,
    notes       TEXT,
    written_by  TEXT NOT NULL,
    written_at  TEXT NOT NULL
);

-- A planned day of a program ("Push", "Day A"), or a workout standing alone.
CREATE TABLE workout (
    id          INTEGER PRIMARY KEY,
    program_id  INTEGER REFERENCES program(id) ON DELETE SET NULL,
    position    INTEGER,
    name        TEXT NOT NULL,
    notes       TEXT,
    written_by  TEXT NOT NULL,
    written_at  TEXT NOT NULL
);
CREATE INDEX idx_workout_program ON workout(program_id, position);

-- An exercise, in the person's words, one row per name ignoring case.
CREATE TABLE exercise (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    unilateral  INTEGER,
    notes       TEXT,
    written_by  TEXT NOT NULL,
    written_at  TEXT NOT NULL
);

-- A session actually trained; no end while it is in progress.
-- (Health Connect ExerciseSessionRecord)
CREATE TABLE training_session (
    id                   INTEGER PRIMARY KEY,
    start_time           TEXT NOT NULL,
    start_offset         TEXT,
    start_local          TEXT,
    end_time             TEXT,
    end_offset           TEXT,
    end_local            TEXT,
    workout_id           INTEGER REFERENCES workout(id) ON DELETE SET NULL,
    exercise_session_id  INTEGER REFERENCES exercise_session(id) ON DELETE SET NULL,
    rpe                  REAL,
    notes                TEXT,
    written_by           TEXT NOT NULL,
    written_at           TEXT NOT NULL
);
CREATE INDEX idx_training_session_time ON training_session(start_time DESC);

-- One planned set of a workout, or of a session: a session started from a workout keeps
-- its own copy of the plan, which may be changed for that day. (Health Connect
-- PlannedExerciseStep)
CREATE TABLE prescribed_set (
    id                   INTEGER PRIMARY KEY,
    workout_id           INTEGER REFERENCES workout(id) ON DELETE CASCADE,
    training_session_id  INTEGER REFERENCES training_session(id) ON DELETE CASCADE,
    exercise_id          INTEGER NOT NULL REFERENCES exercise(id),
    position             INTEGER NOT NULL,
    set_type             TEXT,
    amrap                INTEGER,
    repetitions_min      INTEGER,
    repetitions_max      INTEGER,
    load_min             REAL,
    load_max             REAL,
    intensity_pct_1rm    REAL,
    rpe_min              REAL,
    rpe_max              REAL,
    rir_min              REAL,
    rir_max              REAL,
    duration_ms          INTEGER,
    distance             REAL,
    rest_ms              INTEGER,
    superset             INTEGER,
    notes                TEXT,
    written_by           TEXT NOT NULL,
    written_at           TEXT NOT NULL,
    CHECK ((workout_id IS NULL) <> (training_session_id IS NULL))
);
CREATE INDEX idx_prescribed_set_workout ON prescribed_set(workout_id, position);
CREATE INDEX idx_prescribed_set_session ON prescribed_set(training_session_id, position);
CREATE INDEX idx_prescribed_set_exercise ON prescribed_set(exercise_id);

-- One set actually done. (Health Connect ExerciseSegment)
CREATE TABLE performed_set (
    id                   INTEGER PRIMARY KEY,
    training_session_id  INTEGER NOT NULL REFERENCES training_session(id) ON DELETE CASCADE,
    exercise_id          INTEGER NOT NULL REFERENCES exercise(id),
    position             INTEGER NOT NULL,
    set_type             TEXT,
    repetitions          INTEGER,
    load                 REAL,
    rpe                  REAL,
    rir                  REAL,
    to_failure           INTEGER,
    side                 TEXT,
    duration_ms          INTEGER,
    distance             REAL,
    superset             INTEGER,
    notes                TEXT,
    time                 TEXT,
    written_by           TEXT NOT NULL,
    written_at           TEXT NOT NULL
);
CREATE INDEX idx_performed_set_session ON performed_set(training_session_id, position);
CREATE INDEX idx_performed_set_exercise ON performed_set(exercise_id);
