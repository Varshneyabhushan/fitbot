-- The first schema of the shared health database, one table per measure.
--
-- Every column follows a definition in lib/fitbot/domain (tests/test_schema.py checks
-- they agree). Times are UTC ISO 8601 text; each of a record's times may carry its UTC
-- offset and the local time that implies. Only the data service runs migrations.

-- Who writes which data: a source belongs to the OS identity that registered it.
CREATE TABLE sources (
    name          TEXT PRIMARY KEY,
    owner_uid     INTEGER NOT NULL,
    owner_name    TEXT NOT NULL,
    registered_at TEXT NOT NULL,
    last_sync_at  TEXT,
    status        TEXT,
    details       TEXT
);

-- One row per operation, successful or not: who called, what, and the outcome.
CREATE TABLE ingest_log (
    id      INTEGER PRIMARY KEY,
    at      TEXT NOT NULL,
    uid     INTEGER NOT NULL,
    user    TEXT NOT NULL,
    op      TEXT NOT NULL,
    measure TEXT,
    source  TEXT,
    count   INTEGER,
    ok      INTEGER NOT NULL,
    detail  TEXT
);
CREATE INDEX idx_ingest_log_at ON ingest_log(at DESC);

-- A source's original records, kept verbatim (docs/domain.md, Decisions 3). A measure
-- record names the one it was made from by original_kind and original_id.
CREATE TABLE source_records (
    id          INTEGER PRIMARY KEY,
    source      TEXT NOT NULL REFERENCES sources(name),
    kind        TEXT NOT NULL,
    source_id   TEXT NOT NULL,
    body        TEXT NOT NULL CHECK (json_valid(body)),
    written_by  TEXT NOT NULL,
    written_at  TEXT NOT NULL,
    UNIQUE (source, kind, source_id)
);

-- Steps taken over an interval. (Health Connect StepsRecord)
CREATE TABLE steps (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    start_time                  TEXT NOT NULL,
    start_offset                TEXT,
    start_local                 TEXT,
    end_time                    TEXT NOT NULL,
    end_offset                  TEXT,
    end_local                   TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    count                       INTEGER,
    duration_ms                 INTEGER,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_steps_time ON steps(start_time DESC);

-- Distance travelled over an interval. (Health Connect DistanceRecord)
CREATE TABLE distance (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    start_time                  TEXT NOT NULL,
    start_offset                TEXT,
    start_local                 TEXT,
    end_time                    TEXT NOT NULL,
    end_offset                  TEXT,
    end_local                   TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    distance                    REAL,
    duration_ms                 INTEGER,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_distance_time ON distance(start_time DESC);

-- All energy burned over an interval: activity and basal metabolic rate. (Health Connect TotalCaloriesBurnedRecord)
CREATE TABLE total_calories_burned (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    start_time                  TEXT NOT NULL,
    start_offset                TEXT,
    start_local                 TEXT,
    end_time                    TEXT NOT NULL,
    end_offset                  TEXT,
    end_local                   TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    energy                      REAL,
    duration_ms                 INTEGER,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_total_calories_burned_time ON total_calories_burned(start_time DESC);

-- A session of exercise of one type. (Health Connect ExerciseSessionRecord; activity_name from Open mHealth physical activity)
CREATE TABLE exercise_session (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    start_time                  TEXT NOT NULL,
    start_offset                TEXT,
    start_local                 TEXT,
    end_time                    TEXT NOT NULL,
    end_offset                  TEXT,
    end_local                   TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    activity_name               TEXT,
    duration_ms                 INTEGER,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_exercise_session_time ON exercise_session(start_time DESC);

-- Body weight at a point in time. (Health Connect WeightRecord)
CREATE TABLE weight (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    time                        TEXT NOT NULL,
    time_offset                 TEXT,
    time_local                  TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    weight                      REAL,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_weight_time ON weight(time DESC);

-- Height at a point in time. (Health Connect HeightRecord)
CREATE TABLE height (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    time                        TEXT NOT NULL,
    time_offset                 TEXT,
    time_local                  TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    height                      REAL,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_height_time ON height(time DESC);

-- One sleep, a night's or a nap, with its stages. (Health Connect SleepSessionRecord; is_main_sleep from IEEE 1752.1 sleep episode)
CREATE TABLE sleep_session (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    start_time                  TEXT NOT NULL,
    start_offset                TEXT,
    start_local                 TEXT,
    end_time                    TEXT NOT NULL,
    end_offset                  TEXT,
    end_local                   TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    is_main_sleep               INTEGER,
    reported_unknown_ms         INTEGER,
    reported_awake_ms           INTEGER,
    reported_sleeping_ms        INTEGER,
    reported_out_of_bed_ms      INTEGER,
    reported_light_ms           INTEGER,
    reported_deep_ms            INTEGER,
    reported_rem_ms             INTEGER,
    reported_awake_in_bed_ms    INTEGER,
    duration_ms                 INTEGER,
    total_sleep_ms              INTEGER,
    unclassified_ms             INTEGER,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_sleep_session_time ON sleep_session(start_time DESC);
-- the stages of the sleep: parts of a sleep_session record.
CREATE TABLE sleep_session_stages (
    id                          INTEGER PRIMARY KEY,
    record_id                   INTEGER NOT NULL REFERENCES sleep_session(id) ON DELETE CASCADE,
    start_time                  TEXT NOT NULL,
    end_time                    TEXT NOT NULL,
    stage                       TEXT
);
CREATE INDEX idx_sleep_session_stages_record ON sleep_session_stages(record_id);

-- Resting heart rate at a point in time. (Health Connect RestingHeartRateRecord)
CREATE TABLE resting_heart_rate (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    time                        TEXT NOT NULL,
    time_offset                 TEXT,
    time_local                  TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    beats_per_minute            INTEGER,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_resting_heart_rate_time ON resting_heart_rate(time DESC);

-- Heart-rate variability at a point in time, as the root mean square of successive differences between beats. (Health Connect HeartRateVariabilityRmssdRecord)
CREATE TABLE heart_rate_variability_rmssd (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    time                        TEXT NOT NULL,
    time_offset                 TEXT,
    time_local                  TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    heart_rate_variability_millis REAL,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_heart_rate_variability_rmssd_time ON heart_rate_variability_rmssd(time DESC);

-- Blood oxygen saturation at a point in time. (Health Connect OxygenSaturationRecord)
CREATE TABLE oxygen_saturation (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    time                        TEXT NOT NULL,
    time_offset                 TEXT,
    time_local                  TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    percentage                  REAL,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_oxygen_saturation_time ON oxygen_saturation(time DESC);

-- Breathing rate at a point in time. (Health Connect RespiratoryRateRecord)
CREATE TABLE respiratory_rate (
    id                          INTEGER PRIMARY KEY,
    source                      TEXT NOT NULL REFERENCES sources(name),
    source_id                   TEXT NOT NULL,
    time                        TEXT NOT NULL,
    time_offset                 TEXT,
    time_local                  TEXT,
    device_type                 TEXT,
    device_manufacturer         TEXT,
    device_model                TEXT,
    recording_method            TEXT,
    original_kind               TEXT,
    original_id                 TEXT,
    rate                        REAL,
    extra                       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(extra) AND json_type(extra) = 'object'),
    written_by                  TEXT NOT NULL,
    written_at                  TEXT NOT NULL,
    UNIQUE (source, source_id)
);
CREATE INDEX idx_respiratory_rate_time ON respiratory_rate(time DESC);

