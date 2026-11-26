import unittest

import support  # noqa: F401  (sets the path)

from fitbot.errors import InvalidInput


class ErrorTest(unittest.TestCase):
    def test_details_never_overwrite_the_code_or_message(self):
        error = InvalidInput("bad", "f", code="x", record=3).to_dict()
        self.assertEqual((error["code"], error["message"], error["field"], error["record"]),
                         ("invalid", "bad", "f", 3))


if __name__ == "__main__":
    unittest.main()
