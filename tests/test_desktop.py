import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import App, migrate_settings
from credentials import PasswordStore
import updates


class Passwords(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows DPAPI integration")
    def test_encrypted_round_trip_is_scoped_to_obs_endpoint_and_can_be_forgotten(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PasswordStore(directory)
            secret = "Synthetic OBS test password: \u00e9"
            store.write("LOCALHOST", 4455, secret)
            path = store.path("localhost", 4455)
            self.assertNotIn(secret.encode(), path.read_bytes())
            self.assertEqual(store.read("localhost", 4455), secret)
            self.assertIsNone(store.read("localhost", 4456))
            store.forget("localhost", 4455)
            self.assertIsNone(store.read("localhost", 4455))
            store.write("localhost", 4455, "")
            self.assertEqual(store.read("localhost", 4455), "")

    @unittest.skipIf(os.name == "nt", "Non-Windows fallback")
    def test_non_windows_never_falls_back_to_plaintext(self):
        with tempfile.TemporaryDirectory() as directory:
            store = PasswordStore(directory)
            with self.assertRaises(OSError):
                store.write("localhost", 4455, "synthetic")
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_settings_keep_hotkeys_and_never_import_plaintext_password_fields(self):
        settings = migrate_settings({"password": "synthetic-secret", "settings_version": 6,
                                     "potg_delay": 17, "auto_connect": False, "auto_update": False})
        self.assertNotIn("password", settings)
        self.assertEqual(settings["potg_delay"], 17)
        self.assertFalse(settings["auto_connect"])
        self.assertFalse(settings["auto_update"])


class Updates(unittest.TestCase):
    def release(self, number="0.8.0", blob=b"MZ-synthetic-not-an-executable"):
        name = f"RadDadClipBot-Setup-{number}.exe"
        return {"tag_name": f"v{number}", "draft": False, "prerelease": True, "assets": [{
            "name": name, "digest": "sha256:" + hashlib.sha256(blob).hexdigest(), "size": len(blob),
            "browser_download_url": f"https://github.com/{updates.REPOSITORY}/releases/download/v{number}/{name}"}]}

    def test_only_newer_official_installers_with_digest_are_selected(self):
        for mutation in [lambda a: a.update(digest=None), lambda a: a.update(size=updates.MAX_INSTALLER + 1),
                         lambda a: a.update(browser_download_url="https://example.com/untrusted.exe"),
                         lambda a: a.update(browser_download_url=a["browser_download_url"] + "?other=1")]:
            bad = self.release()
            mutation(bad["assets"][0])
            self.assertIsNone(updates.select_release([bad], "0.7.0"))
        self.assertIsNone(updates.select_release([self.release("0.6.0")], "0.7.0"))
        draft = self.release(); draft["draft"] = True
        self.assertIsNone(updates.select_release([draft], "0.7.0"))
        self.assertEqual(updates.select_release([self.release("0.9.0"), self.release()], "0.7.0")["version"], "0.9.0")

    def test_download_verifies_bytes_and_caches_only_complete_installer(self):
        blob = b"MZ-synthetic-not-an-executable"
        expected = updates.select_release([self.release(blob=blob)], "0.7.0")
        response = io.BytesIO(blob); response.url = expected["url"]
        with tempfile.TemporaryDirectory() as directory, patch("updates.urllib.request.urlopen", return_value=response):
            path = updates.download(expected, directory)
            self.assertEqual(path.read_bytes(), blob)
            self.assertTrue(updates.verified(path, expected))
            self.assertEqual(json.loads(path.with_suffix(".json").read_text()), expected)
            self.assertEqual(updates.download(expected, directory), path)
            self.assertFalse(path.with_suffix(".part").exists())

    def test_bad_or_interrupted_download_never_leaves_installable_file(self):
        expected = updates.select_release([self.release()], "0.7.0")
        for blob, cancelled in [(b"wrong bytes", lambda: False), (b"MZ-data", lambda: True)]:
            response = io.BytesIO(blob); response.url = expected["url"]
            with tempfile.TemporaryDirectory() as directory, patch("updates.urllib.request.urlopen", return_value=response):
                with self.assertRaises((ValueError, InterruptedError)):
                    updates.download(expected, directory, cancelled)
                self.assertEqual(list(Path(directory).iterdir()), [])


class Reconnection(unittest.TestCase):
    def app(self):
        app = App.__new__(App)
        app.closing = False
        app.auto_retry = True
        app.auto_connect = SimpleNamespace(get=lambda: True)
        app.engine = None
        app.retry_at = 0
        app.retry_delay = 10
        app.log = lambda text: None
        app.after_calls = []
        app.after = lambda *args: app.after_calls.append(args)
        app.start_calls = []
        app.start_bot = lambda: app.start_calls.append(1)
        return app

    def test_retries_back_off_without_creating_duplicate_timers(self):
        app = self.app()
        with patch("app.time.monotonic", return_value=100):
            app.auto_connect_tick()
            app.auto_connect_tick()
        self.assertEqual(app.start_calls, [1])
        self.assertEqual(app.retry_at, 110)
        self.assertEqual(app.retry_delay, 20)
        self.assertEqual(len(app.after_calls), 2)

    def test_disconnect_suppresses_retry_and_close_stops_timer(self):
        app = self.app(); app.auto_retry = False
        app.auto_connect_tick()
        self.assertEqual(app.start_calls, [])
        app.closing = True
        app.auto_connect_tick()
        self.assertEqual(len(app.after_calls), 1)


if __name__ == "__main__":
    unittest.main()
