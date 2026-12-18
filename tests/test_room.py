import tempfile
import unittest
from fastapi.testclient import TestClient
from app.api.room import create_room


class RoomTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.hr={"Authorization":"Bearer demo-admin-123456789"}
        app=create_room("demo-admin-123456789",folder.name)
        self.addCleanup(app.state.engine.dispose)
        self.c=TestClient(app)
        self.addCleanup(self.c.close)

    def start(self,cid):
        key=self.c.post(f"/api/hr/{cid}/invite",headers=self.hr).json()["invite"]
        self.link={"Authorization":"Bearer "+key}
        self.s=self.c.post("/api/join",headers=self.link).json()
        self.h={"Authorization":"Bearer "+self.s["access"]}

    def answer(self,a):
        r=self.c.post("/api/chat",headers=self.h,json={"answer":a,"turn":self.s["turn"]})
        self.assertEqual(r.status_code,200,r.text)
        self.s=r.json()

    def profile(self):
        return self.c.get("/api/hr",headers=self.hr).json()["people"][0]

    def test_separation(self):
        self.start("C001")
        self.assertEqual(self.c.post("/api/join",headers=self.link).status_code,401)
        self.assertEqual(self.c.get("/api/hr",headers=self.h).status_code,403)
        self.assertNotIn("fields",self.s)
        self.assertEqual(self.c.get("/api/chat").status_code,401)

    def test_reopen(self):
        self.start("C001")
        self.answer("rahul@example.com")
        self.assertEqual(self.profile()["fields"][1]["value"],"hiii")
        for a in (True,"+12025550123",True,"Kakkanad,Kochi,India",True):
            self.answer(a)
        self.assertEqual(self.s["stage"],"HR")
        self.assertEqual(len(self.profile()["history"]),3)
        self.start("C001")
        self.assertEqual(self.s["stage"],"HR")

    def test_all_clear(self):
        self.start("C003")
        self.assertEqual(self.s["stage"],"HR")
        self.answer("Practice")
        self.answer("I built a demo")
        self.assertEqual(self.s["stage"],"DONE")
        self.assertEqual(self.c.get("/api/chat",headers=self.h).json(),self.s)

    def test_single_missing(self):
        self.start("C002")
        self.assertEqual(self.s["prompt"]["field"],"phone")
        self.answer("+12025550123")
        self.answer(True)
        self.assertEqual(self.s["stage"],"HR")

    def test_review(self):
        self.start("C001")
        for _ in range(3):
            self.answer("bad")
        self.assertEqual(self.profile()["stage"],"REVIEW")

    def test_edit(self):
        self.start("C001")
        self.answer("no@example.com")
        self.answer(False)
        self.assertFalse(self.profile()["history"])
        self.assertEqual(self.s["prompt"]["field"],"email")

    def test_revoked(self):
        self.start("C001")
        old=self.h
        self.start("C001")
        self.assertEqual(self.c.get("/api/chat",headers=old).status_code,401)
