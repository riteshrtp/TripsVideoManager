import json
import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch
from starlette.requests import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import main


class PersistenceAndAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "test.db"
        self.db_patch = patch.object(main, "DB_PATH", self.db_path)
        self.db_patch.start()
        main.init_db()

    def tearDown(self):
        self.db_patch.stop()
        self.temp.cleanup()

    def test_trip_profiles_upsert_by_name(self):
        settings = main.SettingsRequest(source="/trip/source", destination="/trip/output")
        first = main.save_profile(main.TripProfileRequest(name="Summer trip", settings=settings))
        second = main.save_profile(main.TripProfileRequest(name="Summer trip", settings=settings.model_copy(update={"target": "both"})))
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(main.list_profiles()), 1)
        self.assertEqual(main.list_profiles()[0]["settings"]["target"], "both")

    def test_scan_snapshot_round_trips_without_thread_event(self):
        with patch.dict(main.scan_jobs, clear=True):
            main.scan_jobs["scan-1"] = {"id": "scan-1", "status": "completed", "createdAt": 1, "cancel": __import__("threading").Event(), "request": {"source": "/a"}, "result": {"clips": [{"id": "v1"}]}, "summary": {"stats": {"readableVideos": 1}}}
            main.persist_scan("scan-1")
            with main.db() as conn:
                saved = json.loads(conn.execute("SELECT state FROM scan_state WHERE id='scan-1'").fetchone()[0])
            self.assertEqual(saved["summary"]["stats"]["readableVideos"], 1)
            self.assertNotIn("cancel", saved)

    def test_jobs_persist_resume_request_and_progress(self):
        with patch.dict(main.jobs, clear=True):
            main.jobs["job-1"] = {"id": "job-1", "status": "running", "createdAt": 1, "request": {"runFolder": "/output/run"}, "progress": {"stage": "copy", "filesCopied": 3}}
            main.persist_job("job-1")
            with main.db() as conn:
                saved = json.loads(conn.execute("SELECT state FROM job_state WHERE id='job-1'").fetchone()[0])
            self.assertEqual(saved["request"]["runFolder"], "/output/run")
            self.assertEqual(saved["progress"]["filesCopied"], 3)

    def test_access_pin_is_hashed_and_unlocks(self):
        with patch.object(main, "security_pin_hash", None), patch.dict(main.access_tokens, clear=True):
            scope = {"type": "http", "http_version": "1.1", "method": "POST", "scheme": "http", "path": "/api/security/set-pin", "raw_path": b"/api/security/set-pin", "query_string": b"", "root_path": "", "headers": [(b"x-client-ip", b"127.0.0.1")], "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8000)}
            result = main.set_access_pin(main.SecurityPinRequest(pin="4826"), Request(scope))
            self.assertNotEqual(main.security_pin_hash, "4826")
            self.assertTrue(main.valid_access_pin("4826"))
            self.assertFalse(main.valid_access_pin("0000"))
            unlocked = main.security_unlock(main.SecurityPinRequest(pin="4826"))
            self.assertIn(unlocked["token"], main.access_tokens)
            self.assertIn(result["token"], main.access_tokens)


if __name__ == "__main__":
    unittest.main()
