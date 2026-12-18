import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.api.interview_web import create_app


class TestAccessCleanup(unittest.TestCase):
    def test_access_connections_close_before_directory_cleanup(self):
        connect = sqlite3.connect
        handles = []

        class TrackedConnection(sqlite3.Connection):
            closed = False

            def close(self):
                super().close()
                self.closed = True

        def track(path, *args, **kwargs):
            if not str(path).endswith("access.db"):
                return connect(path, *args, **kwargs)
            conn = connect(path, *args, factory=TrackedConnection, **kwargs)
            handles.append(conn)
            return conn

        with tempfile.TemporaryDirectory() as folder:
            with patch("app.api.interview_web.sqlite3.connect", side_effect=track):
                app = create_app(folder)
                try:
                    with TestClient(app, headers={"X-Demo": "1"}) as client:
                        self.assertEqual(client.post("/api/start").status_code, 200)
                        self.assertEqual(client.get("/api/current").status_code, 200)
                        self.assertGreaterEqual(len(handles), 3)
                        for conn in handles:
                            self.assertTrue(conn.closed)
                        Path(folder, "access.db").rename(Path(folder, "released.db"))
                finally:
                    app.state.engine.dispose()
