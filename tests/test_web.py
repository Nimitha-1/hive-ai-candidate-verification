import tempfile
import unittest

from fastapi.testclient import TestClient
from app.api.interview_web import create_app


class TestInterviewWeb(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app(self.temp.name)
        self.addCleanup(self.app.state.engine.dispose)
        self.client = TestClient(self.app, headers={"X-Demo":"1"})
        self.addCleanup(self.client.close)
        self.state = self.client.post("/api/start").json()

    def answer(self, value):
        r = self.client.post("/api/turn",json={"turn_id":self.state["turn_id"],"answer":value})
        self.assertEqual(r.status_code,200,r.text)
        self.state = r.json()

    def test_finish(self):
        self.assertEqual(self.state["pending"],["email","phone","address"])
        for v in ["rahul@example.com",True,"+12025550123",True,"Kakkanad,Kochi,India"]:
            self.answer(v)
        self.assertEqual(self.state["prompt"]["kind"],"confirm")
        self.assertEqual(self.state["details"]["address"],"Kochi")
        self.answer(True)
        self.assertEqual(self.state["stage"],"HR")
        self.assertEqual(self.state["details"]["address"],"Kakkanad,Kochi,India")

    def test_stale(self):
        old = self.state["turn_id"]
        self.answer("rahul@example.com")
        r = self.client.post("/api/turn",json={"turn_id":old,"answer":True})
        self.assertEqual(r.status_code,409)

    def test_isolation(self):
        with TestClient(self.app) as other:
            self.assertEqual(other.get("/api/current").status_code,401)
            self.assertEqual(other.post("/api/start").status_code,403)

    def test_reject(self):
        self.answer("rahul@example.com")
        self.answer(False)
        self.assertEqual(self.client.get("/api/current").json()["details"]["email"],"hiii")

    def test_string_confirmation(self):
        self.answer("rahul@example.com")
        r = self.client.post("/api/turn",json={"turn_id":self.state["turn_id"],"answer":"yes"})
        self.assertEqual(r.status_code,422)

    def test_review(self):
        for i in range(3):
            self.answer("bad")
        self.assertEqual(self.state["stage"],"REVIEW")
