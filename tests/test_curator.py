"""Synthetic regression tests. Run with python3 -m unittest discover -s tests."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "x-repost-curator" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import curator
import legacy


class Collector(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.lib = Path(temp.name)
        self.sample = curator.load(ROOT / "tests" / "sample.json")
        self.db = self.lib / "index.json"

    def cli(self, *args, code=0):
        cmd = [sys.executable, str(SCRIPTS / "curator.py"), args[0], str(self.db), *args[1:]]
        p = subprocess.run(cmd, text=True, capture_output=True, check=False)
        self.assertEqual(p.returncode, code, p.stderr or p.stdout)
        return json.loads(p.stdout) if p.stdout else {}

    def add(self, batch, *args, code=0):
        path = self.lib / "input.json"
        path.write_text(json.dumps(batch), encoding="utf-8")
        return self.cli("ingest", str(path), *args, code=code)

    def test_replay_and_same_url_different_designs(self):
        result = self.add(self.sample, "--timezone", "Asia/Tokyo")
        self.assertEqual(result["months"], {"2025-03": 1, "2025-04": 1})
        self.assertEqual(result["pending"], [])
        self.assertEqual((result["items"], result["posts"]), (2, 2))
        self.assertEqual(result, self.add(self.sample))
        self.assertEqual(len(curator.load(self.db)["items"][0]["posts"]), 2)
        self.cli("status", "--strict")

    def test_overlap_resume_and_unknown_dates(self):
        self.sample["gaps"] = ["page 2"]
        r = self.add(self.sample, "--basis", "reposted")
        self.assertEqual(r["months"], {"unknown": 1, "2025-05": 1})
        self.cli("status", "--strict", code=1)
        batch = {
            "key": "second",
            "posts": [dict(self.sample["posts"][0], reposted="2025-05-04")],
            "items": [{"id": "ink-press", "posts": ["101"]}],
            "resolved": ["page 2"],
            "next": "done",
        }
        r = self.add(batch)
        self.assertEqual(r["months"], {"2025-05": 2})
        self.assertEqual(r["gaps"], [])
        self.assertEqual(r["next"], "done")
        self.assertEqual(self.add(self.sample)["next"], "done")
        self.cli("status", "--strict")

    def test_conflict_does_not_change_db(self):
        self.add(self.sample)
        old = self.db.read_bytes()
        self.add(dict(self.sample, next="modified"), code=1)
        update = {"key": "correction", "items": [{"id": "ink-press", "title": "修订"}]}
        self.add(update, code=1)
        self.add({"key": "invalid", "items": [{"id": "ink-press", "posts": ["404"]}]}, code=1)
        self.assertEqual(self.db.read_bytes(), old)
        self.add(update, "--update")
        self.assertEqual(curator.load(self.db)["items"][0]["title"], "修订")

    def test_sources_and_link_cache(self):
        self.sample["checks"] = []
        self.sample["posts"][0]["text"] = "https://example.org/ui?utm_medium=test"
        self.assertEqual(len(self.add(self.sample)["pending"]), 1)
        self.cli("status", "--strict", code=1)
        self.assertEqual(self.cli("status")["queue"][0]["posts"], ["101", "202"])
        r = self.add(
            {
                "key": "source",
                "checks": [
                    {
                        "url": "https://example.org/short",
                        "final": "https://example.org/ui",
                        "status": "ok",
                        "note": "模拟短链",
                    }
                ],
            }
        )
        self.assertFalse(r["pending"])
        self.assertEqual(
            curator.link_key("https://github.com/Example/Ink.git/"),
            curator.link_key("https://github.com/example/ink"),
        )
        self.assertNotEqual(
            curator.link_key("https://example.org/x?id=1"),
            curator.link_key("https://example.org/x?id=2"),
        )

    def test_publication_estimate_never_supplies_repost_date(self):
        day = curator.datetime(2025, 3, 31, 23, 30, tzinfo=curator.timezone.utc)
        sid = str((int(day.timestamp() * 1000) - 1288834974657) << 22)
        item = {"url": "https://x.com/fixture/status/" + sid, "id": sid}
        zone = curator.ZoneInfo("Asia/Tokyo")
        self.assertEqual(curator.date_post(item, zone, "published")["date"], "2025-04-01")
        self.assertTrue(item["estimated"])
        self.assertEqual(curator.date_post(item, zone, "reposted")["date"], "")

    def test_require_evidence_and_report_partial_list(self):
        post = self.sample["posts"][0]
        text = post.pop("evidence")
        self.add(self.sample, code=1)
        self.assertFalse(self.db.exists())
        post.update(evidence=text, expected=3)
        self.assertTrue(self.add(self.sample)["warnings"])

    def test_missing_and_outside_files(self):
        item = self.sample["items"][0]
        for path in ("../cover.png", "https://example.org/cover.jpg", "/cover.jpg"):
            item["cover"] = path
            self.add(self.sample, code=1)
        item["cover"] = "blank.png"
        (self.lib / "blank.png").touch()
        self.assertEqual(self.add(self.sample)["missing"], ["blank.png"])
        self.cli("build", str(self.lib / "missing.html"), code=1)
        self.assertFalse((self.lib / "missing.html").exists())

    def test_unsafe_links_and_chapters(self):
        item = self.sample["items"][0]
        old = item["link"]
        for url in ("javascript:alert(1)", "https://account:word@example.org/"):
            item["link"] = url
            self.add(self.sample, code=1)
        item["link"] = old
        item["media"] = [
            dict(kind="video", src="clip.mp4", chapters=[[2, "later"], [1, "earlier"]])
        ]
        self.add(self.sample, code=1)

    def test_escape_and_deduplicate_files(self):
        self.sample["items"][0]["title"] = "</script><script>window.injected=1</script>"
        for index, item in enumerate(self.sample["items"]):
            path = "same" + str(index) + ".fragment"
            (self.lib / path).write_text("<button>示例</button>", encoding="utf-8")
            item["media"] = [dict(src=path, kind="demo")]
        self.add(self.sample)
        out = self.lib / "gallery.html"
        self.cli("build", str(out), "--strict")
        content = out.read_text(encoding="utf-8")
        self.assertNotIn("<script>window.injected", content)
        self.assertEqual(content.count('type="application/octet-stream"'), 1)
        self.assertNotIn("<!--XRC_DATA-->", content)
        self.cli("build", str(out), code=1)

    def test_keep_zero_id_and_all_legacy_videos(self):
        entry = {
            "id": 0,
            "title": "sample",
            "category": "test",
            "posts": [0],
            "video": "one.mp4",
            "extra": "two.mp4",
            "third": "three.mp4",
        }
        source = {"posts": [{"post": "https://x.com/fixture/status/101"}], "items": [entry]}
        converted = legacy.convert(source, "old")["items"][0]
        self.assertEqual(converted["id"], "legacy-0")
        self.assertEqual(converted["posts"], ["101"])
        self.assertEqual(len(converted["media"]), 3)
        entry["posts"] = [-1]
        with self.assertRaises(ValueError):
            legacy.convert(source, "old")
