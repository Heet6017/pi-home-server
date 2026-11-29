"""Run: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path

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


class Throttle(unittest.TestCase):
    def test_decode(self):
        self.assertEqual(server.decode_throttled("throttled=0x0"), {"now": [], "since_boot": []})
        r = server.decode_throttled("throttled=0x50005")
        self.assertEqual(r["now"], ["under_voltage", "throttled"])
        self.assertEqual(r["since_boot"], ["under_voltage", "throttled"])
        self.assertIsNone(server.decode_throttled(""))


if __name__ == "__main__":
    unittest.main()
