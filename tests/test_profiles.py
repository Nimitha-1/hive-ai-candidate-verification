from tests import test_hive
from unittest import TestCase

class TestProfiles(TestCase):
    setUp=test_hive.TestHiVe.setUp

    def test_add_invite_and_edit(self):
        url="/api/hr/profiles"
        data={"name":"New Demo","email":"invalid","phone":None,"address":""}
        self.assertEqual(self.c.post(url,json=data).status_code,401)
        r=self.c.post(url,json=data,headers=self.admin)
        self.assertEqual(r.status_code,200,r.text)
        cid=r.json()["id"]
        self.assertEqual(self.c.post("/api/hr/"+cid+"/invite",headers=self.admin).status_code,200)
        people=self.c.get("/api/hr",headers=self.admin).json()["people"]
        self.assertTrue(any(p["id"]==cid for p in people))
        data["version"]=people[0]["version"]
        self.assertEqual(self.c.post(url+"/C001",headers=self.headers,json=data).status_code,403)
        self.assertEqual(self.c.post(url+"/C001",headers=self.admin,json=data).status_code,200)
        self.assertEqual(self.c.get("/api/chat",headers=self.headers).status_code,401)
        self.assertEqual(self.c.post(url+"/C001",headers=self.admin,json=data).status_code,409)
        self.assertEqual(self.c.get("/api/hr",headers=self.admin).json()["people"][0]["name"],"New Demo")
