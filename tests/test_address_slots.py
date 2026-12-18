import unittest
from unittest.mock import Mock

from app.services.address_slots import AddressTurn, collect
from app.schemas.candidate import Status
from tests import test_hive


class TestAddressSlots(unittest.TestCase):
    setUp = test_hive.TestHiVe.setUp
    send = test_hive.TestHiVe.send
    history = test_hive.TestHiVe.history

    def prepare(self):
        for answer in ("rahul@example.com", True, "+12025550123", True):
            self.send(answer)
        self.assertEqual(self.s["prompt"]["field"], "address")

    def test_partial_refresh_edit_and_save(self):
        self.prepare()
        self.send("I live in Kerala, India.")
        self.assertIn("city", self.s["messages"][-1]["text"])
        self.s = self.c.get("/api/chat", headers=self.headers).json()
        self.send("Chalakudy")
        self.assertIn("locality", self.s["messages"][-1]["text"])
        self.send("North Chalakudy")
        self.assertEqual(self.s["prompt"]["kind"], "confirm")
        self.assertIn("North Chalakudy, Chalakudy, Kerala, India", self.s["messages"][-1]["text"])
        self.assertEqual(len(self.history()), 2)
        self.send(False)
        self.send("locality: South Chalakudy")
        self.assertIn("South Chalakudy, Chalakudy, Kerala, India", self.s["messages"][-1]["text"])
        self.assertEqual(len(self.history()), 2)
        self.send(True)
        self.assertEqual(self.s["stage"], "HR")
        self.assertEqual(len(self.history()), 3)

    def test_reset_and_review(self):
        self.prepare()
        self.send("Kochi")
        self.send("start over")
        self.send("Chalakudy")
        self.assertIn("Chalakudy", self.s["messages"][-1]["text"])
        self.send("Can I speak to HR?")
        self.assertEqual(self.s["stage"], "REVIEW")
        self.assertEqual(len(self.history()), 2)

    def test_retry_budget(self):
        self.prepare()
        self.send("India")
        self.send("???!!!")
        self.send("Chalakudy")
        self.send("!!!")
        self.assertEqual(self.s["stage"], "VERIFYING")
        self.send("!!!")
        self.assertEqual(self.s["stage"], "REVIEW")

    def test_unstated_value(self):
        validator = Mock()
        validator.address_client.responses.parse.return_value.output_parsed = AddressTurn(
            intent="provide", country="India", city="Invented", region=None, locality=None)
        result = collect({"attempts": 0}, "India", validator)
        self.assertEqual(result["address_parts"], {})
        validator.check_field.assert_not_called()

    def test_structured_turns(self):
        validator = Mock()
        validator.check_field.return_value.status = Status.VALID
        state = {"attempts": 0}
        for text, fields in [
            ("Kerala, India", {"region":"Kerala", "country":"India"}),
            ("Chalakudy", {"city":"Chalakudy"}),
            ("North Chalakudy", {"locality":"North Chalakudy"}),
        ]:
            payload = dict(locality=None, city=None, region=None, country=None)
            payload.update(fields)
            validator.address_client.responses.parse.return_value.output_parsed = AddressTurn(
                intent="provide", **payload)
            state.update(collect(state, text, validator))
        self.assertEqual(state["attempts"], 0)
        validator.check_field.assert_called_once_with("address", "North Chalakudy, Chalakudy, Kerala, India")
