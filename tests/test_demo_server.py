import os
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from fastapi.testclient import TestClient
from serve_demo import build


class DemoServerTests(TestCase):
    def test_key_required(self):
        with patch.dict(os.environ, {"HIVE_HR_KEY":""}):
            with self.assertRaises(SystemExit):
                build()

    def test_access(self):
        with TemporaryDirectory() as data, patch.dict(os.environ, {
            "HIVE_HR_KEY":"x"*40, "HIVE_HOST":"hive.example.org",
            "HIVE_DATA_DIR":data, "HIVE_LIVE":"false"
        }):
            app = build()
            try:
                with TestClient(app,base_url="https://hive.example.org") as client:
                    self.assertEqual(client.get("/healthz").status_code,200)
                    self.assertEqual(client.get("/healthz",headers={"Host":"bad.example"}).status_code,400)
                    for _ in range(20):
                        self.assertEqual(client.get("/api/hr").status_code,401)
                    self.assertEqual(client.get("/api/hr").status_code,429)
                    r=client.get("/api/hr",headers={"Authorization":"Bearer "+"x"*40})
                    self.assertEqual(r.status_code,200)
                    self.assertFalse(r.json()["live"])
            finally:
                app.state.engine.dispose()
