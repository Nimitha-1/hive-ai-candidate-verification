from unittest import TestCase
from unittest.mock import Mock
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from app.api.hive import create_room
from app.services.hive_extract import extract,Extraction


class TestHiVe(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.admin={"Authorization":"Bearer local-admin-12345678"}
        app=create_room("local-admin-12345678",temp.name)
        self.addCleanup(app.state.engine.dispose)
        self.c=TestClient(app)
        self.addCleanup(self.c.close)
        key=self.c.post("/api/hr/C001/invite",headers=self.admin).json()["invite"]
        self.s=self.c.post("/api/join",headers={"Authorization":"Bearer "+key}).json()
        self.headers={"Authorization":"Bearer "+self.s["access"]}

    def send(self,answer):
        result=self.c.post("/api/chat",headers=self.headers,json={"turn":self.s["turn"],"answer":answer})
        self.assertEqual(result.status_code,200,result.text)
        self.s=result.json()

    def history(self):
        return self.c.get("/api/hr",headers=self.admin).json()["people"][0]["history"]

    def test_multiple(self):
        self.send("My email is rahul@example.com, phone +12025550123 and I live in Kakkanad, Kochi, India.")
        for index,field in enumerate(["email","phone","address"]):
            self.assertEqual(self.s["prompt"]["field"],field)
            self.assertEqual(self.s["prompt"]["kind"],"confirm")
            self.assertEqual(len(self.history()),index)
            self.send(True)
        self.assertEqual(self.s["stage"],"HR")
        self.assertEqual(len(self.history()),3)

    def test_decline(self):
        self.send("My email is rahul@example.com and my number is +12025550123")
        self.send(False)
        self.assertEqual(self.history(),[])
        self.send("other@example.com")
        self.send(True)
        self.assertEqual(self.s["prompt"]["kind"],"answer")

    def test_multiple_at(self):
        self.send("rahul@12@gmail.com")
        self.assertIn("more than one @",self.s["messages"][-1]["text"])
        self.assertFalse(self.history())

    def test_request_hr(self):
        self.send("Can I speak to HR?")
        self.assertEqual(self.s["stage"],"REVIEW")

    def test_clarification(self):
        self.send("Which email?")
        self.assertEqual(self.s["prompt"]["field"],"email")
        self.assertFalse(self.history())

    def test_invented_value(self):
        client=Mock()
        client.responses.parse.return_value.output_parsed=Extraction(
            intent="provide",email="invented@example.com",phone=None,name=None,address=None)
        self.assertEqual(extract("a@example.com","email",{"email"},client,"demo")[2],"rejected")

    def test_failure(self):
        client=Mock()
        client.responses.parse.side_effect=TimeoutError()
        self.assertEqual(extract("a@example.com","email",{"email"},client,"demo"),
                         ("provide",{"email":"a@example.com"},"fallback"))

    def test_pending_only(self):
        client=Mock()
        client.responses.parse.return_value.output_parsed=Extraction(
            intent="provide",email="a@example.com",phone="+12025550123",name=None,address=None)
        self.assertEqual(extract("a@example.com +12025550123","email",{"email"},client,"demo"),
                         ("provide",{"email":"a@example.com"},"model"))
