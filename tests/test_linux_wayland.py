import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from carthage import chrome, secretstore


class ChromeAnimationFactorTests(unittest.TestCase):
    def setUp(self):
        chrome.animation_factor.cache_clear()

    def tearDown(self):
        chrome.animation_factor.cache_clear()

    def test_animation_factor_is_cached(self):
        calls = []

        def fake_run(cmd, **_kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout="true\n", stderr="")

        with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "X-Cinnamon"}, clear=False):
            with patch("carthage.chrome.subprocess.run", side_effect=fake_run):
                self.assertEqual(chrome.animation_factor(), 1.0)
                self.assertEqual(chrome.animation_factor(), 1.0)
                self.assertEqual(chrome.animation_factor(), 1.0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], ["gsettings", "get", "org.cinnamon", "desktop-effects"])

    def test_cinnamon_desktop_effects_false_disables_motion(self):
        def fake_run(cmd, **_kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout="false\n", stderr="")

        with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "X-Cinnamon"}, clear=False):
            with patch("carthage.chrome.subprocess.run", side_effect=fake_run):
                self.assertEqual(chrome.animation_factor(), 0.0)


class SecretStoreCtypesTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux-only libsecret test")
    def test_ctypes_libsecret_loads_and_handles_no_daemon_cleanly(self):
        # Verify the ctypes libsecret loader initializes cleanly when libsecret-1.so.0 is present,
        # and does not crash if no D-Bus keyring daemon is reachable.
        self.assertTrue(callable(secretstore.lookup))
        self.assertTrue(callable(secretstore.store))
        self.assertTrue(callable(secretstore.clear))
        with patch.dict(os.environ, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent-qa-bus"}):
            self.assertEqual(secretstore.lookup("qa-nonexistent-service"), "")
            with self.assertRaises(OSError):
                secretstore.store("qa-nonexistent-service", "QA Test", "secret-val")
            secretstore.clear("qa-nonexistent-service")


class WaylandSessionAndUpdaterTests(unittest.TestCase):
    def test_can_switch_returns_false_on_wayland(self):
        from PySide6.QtGui import QGuiApplication

        from carthage.library import Game, GameModel
        from carthage.sessions import SessionModel

        games = GameModel([Game("g1", "Test Game", "desktop", "1", executable="/bin/true")])
        sessions = SessionModel(games, real=False)
        s = sessions._add(games.game("g1"), "running")
        s.pids = {12345}

        fake_app = MagicMock()
        fake_app.platformName.return_value = "wayland"
        with patch.object(QGuiApplication, "instance", return_value=fake_app):
            self.assertFalse(sessions.canSwitch("g1"))

        fake_app.platformName.return_value = "xcb"
        with patch.object(QGuiApplication, "instance", return_value=fake_app):
            self.assertTrue(sessions.canSwitch("g1"))

    def test_updater_restart_closes_instance_server_before_spawning(self):
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtNetwork import QLocalServer

        from carthage.updater import Updater

        app = QCoreApplication.instance() or QCoreApplication([])
        name = f"carthage-qa-updater-{os.getpid()}"
        QLocalServer.removeServer(name)
        server = QLocalServer(app)
        self.assertTrue(server.listen(name))
        app._instance_server = server

        events = []
        orig_close = server.close

        def tracked_close():
            events.append("close_server")
            return orig_close()

        with tempfile.NamedTemporaryFile(mode="w", suffix=".AppImage", delete=False) as tf:
            tf.write("#!/bin/sh\nexit 0\n")
            fake_img = tf.name
        os.chmod(fake_img, 0o755)
        try:
            u = Updater(enabled=lambda: False)
            u._kind, u._state, u._file = "appimage", "ready", fake_img
            with (
                patch.object(server, "close", side_effect=tracked_close),
                patch("carthage.updater.subprocess.Popen", side_effect=lambda *_a, **_k: events.append("spawn")),
                patch.object(QCoreApplication, "quit", side_effect=lambda: events.append("quit")),
            ):
                u.restartNow()
            self.assertEqual(events, ["close_server", "spawn", "quit"])
            self.assertIsNone(app._instance_server)
        finally:
            Path(fake_img).unlink(missing_ok=True)
            QLocalServer.removeServer(name)


class AppArmorScriptTests(unittest.TestCase):
    def test_print_profile_for_binary(self):
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            target = tf.name
        try:
            r = subprocess.run(
                ["sh", "packaging/install_apparmor.sh", "--print", target],
                capture_output=True, text=True, check=True,
            )
            self.assertIn("abi <abi/4.0>,", r.stdout)
            self.assertIn("userns,", r.stdout)
            self.assertIn(os.path.realpath(target), r.stdout)
        finally:
            Path(target).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
