"""The migrated schema has exactly the columns the measure definitions say."""

import unittest

import support_db

from fitbot.domain.measures import MEASURES
from fitbot.persistence.connection import migrate
from fitbot.persistence.records import part_columns, record_columns


class SchemaTest(unittest.TestCase):
    def setUp(self):
        self.db = support_db.TempDatabase()

    def tearDown(self):
        self.db.close()

    def columns(self, table):
        return [r[1] for r in self.db.conn.execute(f"PRAGMA table_info({table})")]

    def test_every_measure_has_its_table_with_its_columns(self):
        for m in MEASURES.values():
            with self.subTest(measure=m.name):
                self.assertEqual(set(self.columns(m.name)), {"id", *record_columns(m)})

    def test_column_types_follow_the_field_kinds(self):
        sql_type = {"number": "REAL", "integer": "INTEGER", "boolean": "INTEGER",
                    "text": "TEXT", "choice": "TEXT"}
        for m in MEASURES.values():
            declared = {r[1]: r[2] for r in self.db.conn.execute(f"PRAGMA table_info({m.name})")}
            for f in m.stored_fields:
                with self.subTest(column=f"{m.name}.{f.name}"):
                    self.assertEqual(declared[f.name], sql_type[f.kind])
            for p in m.parts:
                declared = {r[1]: r[2] for r in self.db.conn.execute(
                    f"PRAGMA table_info({m.name}_{p.name})")}
                for f in p.fields:
                    with self.subTest(column=f"{m.name}_{p.name}.{f.name}"):
                        self.assertEqual(declared[f.name], sql_type[f.kind])

    def test_every_part_has_its_table(self):
        for m in MEASURES.values():
            for p in m.parts:
                with self.subTest(part=f"{m.name}_{p.name}"):
                    self.assertEqual(set(self.columns(f"{m.name}_{p.name}")),
                                     {"id", *part_columns(p)})

    def test_no_table_without_a_definition(self):
        tables = {r[0] for r in self.db.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        defined = {m.name for m in MEASURES.values()} | {
            f"{m.name}_{p.name}" for m in MEASURES.values() for p in m.parts}
        self.assertEqual(tables - defined,
                         {"sources", "ingest_log", "source_records", "schema_migrations"})

    def test_migrations_apply_once(self):
        self.assertEqual(migrate(self.db.conn, support_db.MIGRATIONS), [])


if __name__ == "__main__":
    unittest.main()
