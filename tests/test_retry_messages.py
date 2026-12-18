from unittest import TestCase
from tests import test_hive


class TestRetryMessages(TestCase):
    setUp = test_hive.TestHiVe.setUp
    send = test_hive.TestHiVe.send
    history = test_hive.TestHiVe.history

    def two_errors(self):
        self.send("invalid")
        self.assertIn("2 attempts left", self.s["messages"][-1]["text"])
        self.send("adi@1234@gmail.com")
        self.assertIn("1 attempt left", self.s["messages"][-1]["text"])

    def test_limit(self):
        self.two_errors()
        self.send("wrong")
        self.assertEqual(self.s["stage"], "REVIEW")
        self.assertIsNone(self.s["prompt"])
        self.assertIn("email address after 3 attempts", self.s["messages"][-1]["text"])
        self.assertFalse(self.history())

    def test_edit_after_two_errors(self):
        self.two_errors()
        self.send("demo@example.com")
        self.assertEqual(self.s["prompt"]["kind"], "confirm")
        self.send(False)
        self.assertEqual(self.s["stage"], "VERIFYING")
        self.assertEqual(self.s["prompt"]["field"], "email")
        self.assertFalse(self.history())
        self.send("alternate@example.com")
        self.send(True)
        self.assertEqual(self.s["prompt"]["field"], "phone")

    def test_hr_request(self):
        self.send("Can I speak to HR?")
        self.assertEqual(self.s["stage"], "REVIEW")
        self.assertNotIn("limit", self.s["messages"][-1]["text"])
