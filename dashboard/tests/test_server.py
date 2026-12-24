"""Run: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402


class Auth(unittest.TestCase):
    def test_password_roundtrip(self):
        h = server.hash_password("secret1", rounds=1000)
        self.assertTrue(server.check_password("secret1", h))
        self.assertFalse(server.check_password("secret2", h))
        self.assertFalse(server.check_password("x", "garbage"))

    def test_token(self):
        key = b"k" * 32
        tok = server.make_token(key, now=1000)
        self.assertTrue(server.token_valid(key, tok, now=1001))
        self.assertFalse(server.token_valid(key, tok, now=1000 + 31 * 86400))  # expired
        self.assertFalse(server.token_valid(b"x" * 32, tok, now=1001))         # other key
        self.assertFalse(server.token_valid(key, "999999999999.bad", now=1))
        self.assertFalse(server.token_valid(key, None))

    def test_limiter_locks_then_unlocks(self):
        lim = server.LoginLimiter(limit=3, lock=60)
        for _ in range(3):
            lim.record("1.2.3.4", False, now=100)
        self.assertTrue(lim.blocked("1.2.3.4", now=110))
        self.assertFalse(lim.blocked("5.6.7.8", now=110))
        self.assertFalse(lim.blocked("1.2.3.4", now=200))
        lim.record("1.2.3.4", False, now=200)  # counting restarts after the lock
        self.assertFalse(lim.blocked("1.2.3.4", now=201))


class Upload(unittest.TestCase):
    def test_safe_filename(self):
        self.assertEqual(server.safe_filename("IMG_0001.HEIC"), "IMG_0001.HEIC")
        self.assertEqual(server.safe_filename("../../etc/passwd"), "passwd")
        self.assertEqual(server.safe_filename("..\\..\\x.jpg"), "x.jpg")
        self.assertEqual(server.safe_filename("..."), "file")
        self.assertNotIn("/", server.safe_filename("a/b<c>.mov"))

    def test_target_path_dedupe_and_rename(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            mtime = 1_700_000_000  # Nov 2023
            p, exists = server.target_path("a.jpg", mtime, 3, root)
            self.assertFalse(exists)
            self.assertEqual(p.parent.relative_to(root).parts[0], "2023")
            p.parent.mkdir(parents=True)
            p.write_bytes(b"abc")
            self.assertEqual(server.target_path("a.jpg", mtime, 3, root), (p, True))  # same size: skip
            p2, exists = server.target_path("a.jpg", mtime, 5, root)                  # different: keep both
            self.assertFalse(exists)
            self.assertEqual(p2.name, "a (1).jpg")


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = server.DISK
        server.DISK = self.tmp.name
        (Path(self.tmp.name) / "a").mkdir()
        (Path(self.tmp.name) / "a" / "x.jpg").write_bytes(b"12345")

    def tearDown(self):
        server.DISK = self.old
        self.tmp.cleanup()

    def test_safe_path_blocks_escape(self):
        self.assertEqual(server.safe_path("a/x.jpg").name, "x.jpg")
        for bad in ("../etc", "a/../../etc", "/../../x"):
            with self.assertRaises(ValueError):
                server.safe_path(bad)

    def test_docker_image_is_protected(self):
        (Path(server.DISK) / server.DOCKER_IMG).write_bytes(b"x")
        self.assertNotIn(server.DOCKER_IMG, [i["name"] for i in server.list_dir("")["items"]])
        for path in ("docker-data.img", "/a/../Docker-Data.IMG"):
            with self.assertRaises(ValueError):
                server.safe_path(path)
        with self.assertRaises(ValueError):
            server.fs_op("trash", "docker-data.img")

    def test_list_and_ops(self):
        self.assertEqual([i["name"] for i in server.list_dir("")["items"]], ["a"])
        self.assertEqual(server.fs_op("rename", "a/x.jpg", "y.jpg"), "a/y.jpg")
        server.fs_op("mkdir", "a", "new")
        trashed = server.fs_op("trash", "a/y.jpg")
        self.assertTrue(trashed.startswith(server.TRASH + "/"))
        self.assertEqual([i["name"] for i in server.list_dir("a")["items"]], ["new"])
        self.assertNotIn(server.TRASH, [i["name"] for i in server.list_dir("")["items"]])  # trash stays hidden
        with self.assertRaises(ValueError):
            server.fs_op("trash", "")  # never the whole disk

    def test_parse_range(self):
        self.assertIsNone(server.parse_range(None, 100))
        self.assertEqual(server.parse_range("bytes=0-", 100), (0, 99))
        self.assertEqual(server.parse_range("bytes=10-19", 100), (10, 19))
        self.assertEqual(server.parse_range("bytes=-10", 100), (90, 99))
        self.assertEqual(server.parse_range("bytes=50-500", 100), (50, 99))
        self.assertEqual(server.parse_range("bytes=200-", 100), "bad")


class Health(unittest.TestCase):
    def test_parse_smart(self):
        j = {"smart_status": {"passed": True}, "model_name": "WD", "temperature": {"current": 35},
             "power_on_time": {"hours": 100}, "ata_smart_attributes": {"table": [{"id": 5, "raw": {"value": 0}}]}}
        self.assertEqual(server.parse_smart(j)["verdict"], "healthy")
        j["ata_smart_attributes"]["table"][0]["raw"]["value"] = 8
        self.assertEqual(server.parse_smart(j)["verdict"], "warning")
        j["smart_status"]["passed"] = False
        self.assertEqual(server.parse_smart(j)["verdict"], "failing")


class Ads(unittest.TestCase):
    def test_stats_and_relogin(self):
        replies = {
            "/stats/summary": {"queries": {"total": 100, "blocked": 25, "percent_blocked": 25.0},
                               "clients": {"active": 4}, "gravity": {"domains_being_blocked": 9000}},
            "/dns/blocking": {"blocking": "enabled", "timer": None},
            "/stats/top_domains?blocked=true&count=5": {"domains": [{"domain": "ads.x", "count": 7}]},
        }
        calls = []

        class Fake(server.PiHole):
            installed = staticmethod(lambda: True)

            def _req(self, method, path, body=None):
                calls.append(path)
                if path == "/auth":
                    return {"session": {"valid": True, "sid": "s1"}}
                return replies[path]

        with tempfile.TemporaryDirectory() as d:
            old = server.PIHOLE_KEY
            server.PIHOLE_KEY = Path(d) / "k"
            try:
                self.assertEqual(Fake().stats(), {"installed": True, "linked": False})
                server.PIHOLE_KEY.write_text("pw")
                s = Fake().stats()
            finally:
                server.PIHOLE_KEY = old
        self.assertEqual((s["blocked"], s["percent"], s["clients"], s["enabled"]), (25, 25.0, 4, True))
        self.assertEqual(s["top"], [{"domain": "ads.x", "count": 7}])
        self.assertEqual(calls.count("/auth"), 1)  # one login, then the session is reused


class Throttle(unittest.TestCase):
    def test_decode(self):
        self.assertEqual(server.decode_throttled("throttled=0x0"), {"now": [], "since_boot": []})
        r = server.decode_throttled("throttled=0x50005")
        self.assertEqual(r["now"], ["under_voltage", "throttled"])
        self.assertEqual(r["since_boot"], ["under_voltage", "throttled"])
        self.assertIsNone(server.decode_throttled(""))


class SleepTimer(unittest.TestCase):
    def test_window_crosses_midnight(self):
        off, on = server.parse_hhmm("23:00"), server.parse_hhmm("07:00")
        self.assertTrue(server.in_sleep_window(server.parse_hhmm("23:00"), off, on))
        self.assertTrue(server.in_sleep_window(server.parse_hhmm("02:30"), off, on))
        self.assertFalse(server.in_sleep_window(server.parse_hhmm("07:00"), off, on))
        self.assertFalse(server.in_sleep_window(server.parse_hhmm("12:00"), off, on))
        for bad in ("24:00", "9", "12:60", "", "1:2:3"):
            self.assertRaises(ValueError, server.parse_hhmm, bad)

    def test_timer_never_on_runs_no_commands(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server.subprocess, "run") as run:
            s = server.Schedule(Path(d) / "schedule.json")
            s.tick()
            run.assert_not_called()
            self.assertEqual(s.status()["state"], "awake")
            self.assertIsNone(s.status()["error"])
            self.assertRaises(ValueError, s.set, True, "07:00", "7:00")


class Monitoring(unittest.TestCase):
    def test_without_prometheus(self):
        with mock.patch.object(server, "service_http_ok", return_value=False):
            m = server.monitoring_snapshot("not-an-ip")
        self.assertFalse(m["available"])
        self.assertIsNone(m["immich_url"])

    def test_nan_becomes_none(self):
        self.assertIsNone(server.monitor_number("NaN"))
        self.assertEqual(server.monitor_number("1.5"), 1.5)


if __name__ == "__main__":
    unittest.main()
