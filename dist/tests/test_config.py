"""The data service's limits, from the build's settings file."""

import copy
import unittest

import support_db

from fitbot.config import ingest_limits
from fitbot.errors import InvalidInput


class LimitsTest(unittest.TestCase):
    def test_the_build_file_is_valid(self):
        self.assertEqual(ingest_limits(support_db.BUILD_SETTINGS).max_records_per_request, 5000)

    def test_bad_settings_are_refused(self):
        for section, name, value in (("ingest", "max_records_per_request", "5"),
                                     ("ingest", "max_records_per_request", 0),
                                     ("ingest", "max_record_per_request", 5),
                                     ("sleep", "target_hours", 7)):
            with self.subTest(name=name, value=value):
                broken = copy.deepcopy(support_db.BUILD_SETTINGS)
                broken.setdefault(section, {})[name] = value
                with self.assertRaises(InvalidInput):
                    ingest_limits(broken)


if __name__ == "__main__":
    unittest.main()
