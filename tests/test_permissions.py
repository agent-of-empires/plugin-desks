import unittest

from desk_core import permissions


class TestPermissionsSmoke(unittest.TestCase):
    def test_import(self):
        self.assertTrue(hasattr(permissions, "clean"))


if __name__ == "__main__":
    unittest.main()