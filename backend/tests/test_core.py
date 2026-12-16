import tempfile
import unittest
from pathlib import Path
import sys
from unittest.mock import patch

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import main


class FolderSafetyTests(unittest.TestCase):
    def test_empty_paths_are_rejected(self):
        with self.assertRaises(HTTPException):
            main.safe_directory("", "Source")

    def test_scan_rejects_equal_or_nested_folders(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / "source"
            source.mkdir()
            nested = source / "destination"
            nested.mkdir()
            for destination in (source, nested, Path(root)):
                with self.subTest(destination=destination), self.assertRaises(HTTPException):
                    main.scan_folder(str(source), str(destination))

    def test_inspection_only_counts_immediate_children(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / "source"
            destination = Path(root) / "destination"
            source.mkdir()
            destination.mkdir()
            folder = destination / "nested"
            folder.mkdir()
            (folder / "deep.dat").write_bytes(b"data")
            result = main.inspect_destination(str(destination), str(source))
            self.assertTrue(result["hasContent"])
            self.assertEqual(result["entryCount"], 1)
            self.assertTrue(result["canCleanup"])


class PlanningAndCleanupTests(unittest.TestCase):
    def test_planner_respects_limit_and_keeps_over_limit_clip_alone(self):
        clips = [
            {"id": "a", "duration": 700, "name": "a"},
            {"id": "b", "duration": 600, "name": "b"},
            {"id": "c", "duration": 1300, "name": "c"},
        ]
        plans = main.plan_sets(clips, "main")
        self.assertEqual([plan["clips"] for plan in plans], [["a"], ["b"], ["c"]])
        self.assertTrue(plans[-1]["overLimit"])

    def test_summary_preserves_unreadable_count_when_details_are_capped(self):
        clip = {"id": "v", "duration": 20, "name": "clip.mp4", "path": "/source/clip.mp4", "relativePath": "clip.mp4", "size": 4, "timestamp": 1, "timestampSource": "metadata", "width": 1920, "height": 1080, "fps": 30, "videoCodec": "h264", "audioCodec": "aac", "warning": None}
        warnings = [{"path": f"/source/bad-{index}.mp4", "name": f"bad-{index}.mp4", "message": "invalid"} for index in range(100)]
        data = {"clips": [clip], "warnings": warnings, "unreadableCount": 125, "source": "/source", "destination": "/destination", "scannedAt": 1, "fileCount": 126, "sourceSize": 500, "videoSize": 4, "freeSpace": 1000}
        summary = main.summarize_scan(data, main.plan_sets([clip], "main"), "main")
        self.assertEqual(summary["stats"]["unreadableVideos"], 125)
        self.assertEqual(summary["exceptionCount"], 125)
        self.assertTrue(summary["exceptionsTruncated"])

    def test_archive_moves_children_under_timestamped_directory(self):
        with tempfile.TemporaryDirectory() as root:
            root_path = Path(root)
            src = root_path / "source"
            dst = root_path / "destination"
            src.mkdir(); dst.mkdir()
            (dst / "old.txt").write_text("old")
            job = "test-archive"
            main.cleanup_jobs[job] = {"status": "queued", "progress": {}}
            main.cleanup_worker(job, {"path": str(dst), "source": str(src), "mode": "archive"})
            state = main.cleanup_jobs.pop(job)
            self.assertEqual(state["status"], "completed")
            archived = Path(state["result"]["archivePath"])
            self.assertRegex(archived.name, r"^Archived_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}$")
            self.assertEqual((archived / "old.txt").read_text(), "old")

    def test_clear_uses_recoverable_trash_operation(self):
        with tempfile.TemporaryDirectory() as root:
            root_path = Path(root)
            src = root_path / "source"
            dst = root_path / "destination"
            src.mkdir(); dst.mkdir()
            item = dst / "old.txt"
            item.write_text("old")
            job = "test-clear"
            main.cleanup_jobs[job] = {"status": "queued", "progress": {}}
            with patch.object(main, "send2trash") as trash:
                main.cleanup_worker(job, {"path": str(dst), "source": str(src), "mode": "clear"})
            state = main.cleanup_jobs.pop(job)
            self.assertEqual(state["status"], "completed")
            trash.assert_called_once_with(str(item.resolve()))


if __name__ == "__main__":
    unittest.main()
