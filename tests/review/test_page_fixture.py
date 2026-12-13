"""The page's tests run on page-src/harness/review-desk.json: the payloads this worker sends for
made-up cards. A change to what the worker sends the page changes them; write them again with
`python3 -m tests.review.page_fixture`."""
import unittest

from tests.review import page_fixture


class PageFixture(unittest.TestCase):
    def test_the_page_tests_run_on_what_the_worker_sends(self):
        self.assertEqual(page_fixture.OUT.read_text(), page_fixture.text(),
                         "page-src/harness/review-desk.json is out of date: run python3 -m tests.review.page_fixture")


if __name__ == "__main__":
    unittest.main()
