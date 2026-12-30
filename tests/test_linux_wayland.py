import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from carthage import chrome, secretstore


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux-only desktop animation test")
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


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux-only AppArmor script test")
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

    def test_escapes_apparmor_glob_chars_and_warns_for_venv(self):
        with tempfile.TemporaryDirectory(prefix="carthage_[1]_{a}_") as td:
            wep = Path(td) / "QtWebEngineProcess"
            wep.write_bytes(b"")
            os.chmod(wep, 0o755)
            r = subprocess.run(
                ["sh", "packaging/install_apparmor.sh", "--print", td],
                capture_output=True, text=True, check=True,
            )
            self.assertIn(r"\[1\]_\{a\}", r.stdout)
            self.assertIn("QtWebEngineProcess", r.stderr)
            self.assertIn("userns", r.stderr)


class RedTeamLinuxMintFixesTests(unittest.TestCase):
    def test_child_env_strips_carthage_tags_and_preserves_user_env(self):
        from carthage import launcher_linux

        fake_env = {
            "HOME": "/home/test",
            "APPIMAGE": "/home/test/.local/bin/carthage",
            "APPDIR": "/tmp/.mount_Cartha123",
            "OWD": "/home/test",
            "ARGV0": "carthage",
            "PIPEWIRE_PROPS": '{ media.role = "Game" application.name = "Carthage" }',
            "SSL_CERT_FILE": "/tmp/.mount_Cartha123/usr/lib/_internal/certifi/cacert.pem",
            "CUSTOM_GAME_VAR": "1",
        }
        with patch.dict(os.environ, fake_env, clear=True):
            cleaned = launcher_linux._child_env()
        for k in ("APPIMAGE", "APPDIR", "OWD", "ARGV0", "PIPEWIRE_PROPS", "SSL_CERT_FILE"):
            self.assertNotIn(k, cleaned)
        self.assertEqual(cleaned["CUSTOM_GAME_VAR"], "1")

        # User-defined PIPEWIRE_PROPS and system SSL_CERT_FILE are preserved.
        user_env = {
            "PIPEWIRE_PROPS": '{ node.latency = "128/48000" }',
            "SSL_CERT_FILE": "/etc/ssl/certs/ca-certificates.crt",
            "APPDIR": "/tmp/.mount_Cartha123",
        }
        with patch.dict(os.environ, user_env, clear=True):
            cleaned = launcher_linux._child_env()
        self.assertEqual(cleaned["PIPEWIRE_PROPS"], user_env["PIPEWIRE_PROPS"])
        self.assertEqual(cleaned["SSL_CERT_FILE"], user_env["SSL_CERT_FILE"])

    def test_steam_appinfo_truncated_and_wide_string_guard(self):
        from carthage.sources import steam, steam_appinfo

        # Truncated 0x05 wide string must raise ValueError instead of looping forever.
        bad_kv = b"\x05k\x00A\x00B"
        with self.assertRaises(ValueError):
            steam_appinfo._parse_kv(bad_kv, 0, None)

        # Truncated appinfo.vdf (struct.error) must not wipe the Steam library.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "appcache").mkdir()
            (root / "appcache" / "appinfo.vdf").write_bytes(b"\x29\x44\x56")
            (root / "steamapps").mkdir()
            (root / "steamapps" / "appmanifest_420.acf").write_text(
                '"AppState"\n{\n"appid" "420"\n"name" "Half-Life 2"\n"installdir" "HL2"\n}\n',
                encoding="utf-8",
            )
            games = steam.load(root=root)
            self.assertEqual(len(games), 1)
            self.assertEqual(games[0]["name"], "Half-Life 2")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux-only Flatpak Steam test")
    def test_steam_find_root_prefers_populated_flatpak_over_empty_native(self):
        from carthage.sources import steam

        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            empty_native = home / ".steam" / "steam"
            (empty_native / "steamapps").mkdir(parents=True)
            flatpak = home / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam"
            (flatpak / "steamapps").mkdir(parents=True)
            (flatpak / "steamapps" / "appmanifest_620.acf").write_text("", encoding="utf-8")
            with patch.object(Path, "home", return_value=home):
                self.assertEqual(steam.find_root(), flatpak.resolve())

            # When only the empty native install exists, it is still returned.
            (flatpak / "steamapps" / "appmanifest_620.acf").unlink()
            with patch.object(Path, "home", return_value=home):
                self.assertEqual(steam.find_root(), empty_native.resolve())

    def test_clean_exec_flatpak_id_and_install_matching(self):
        from carthage import launcher_linux
        from carthage.library import Game

        self.assertEqual(launcher_linux.clean_exec("game %%f"), "game %f")
        self.assertEqual(launcher_linux.clean_exec("game %U --fullscreen"), "game  --fullscreen")
        self.assertEqual(
            launcher_linux.flatpak_id("flatpak run --branch=stable --arch=x86_64 com.example.Game"),
            "com.example.Game",
        )
        # Unclosed quote must not raise ValueError.
        self.assertEqual(launcher_linux.flatpak_id('flatpak run "com.example.Broken'), '"com.example.Broken')

        launched = []
        g = Game("steam_620", "Portal 2", "steam", "620", installed=False)
        with (
            patch.object(launcher_linux, "_which", return_value=True),
            patch.object(launcher_linux, "_detach", side_effect=lambda args, **_k: launched.append(args)),
        ):
            self.assertTrue(launcher_linux.install(g))
        self.assertEqual(launched, [["steam", "steam://install/620"]])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux-only .desktop entry test")
    def test_desktop_filters_and_work_dir(self):
        from carthage.sources import desktop

        with tempfile.TemporaryDirectory() as td:
            apps = Path(td) / "applications"
            work = Path(td) / "gamedir"
            apps.mkdir()
            work.mkdir()
            (apps / "good.desktop").write_text(
                f"[Desktop Entry]\nType=Application\nName=Good Game\nCategories=Game;\n"
                f"Exec=/bin/true %u\nPath={work}\nTryExec=/bin/true\n",
                encoding="utf-8",
            )
            (apps / "term.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Term Game\nCategories=Game;\n"
                "Exec=/bin/true\nTerminal=true\n",
                encoding="utf-8",
            )
            (apps / "dead.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Dead Game\nCategories=Game;\n"
                "Exec=/bin/true\nTryExec=/nonexistent/bin/carthage-nope\n",
                encoding="utf-8",
            )
            (apps / "hidden.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Hidden Game\nCategories=Game;\n"
                "Exec=/bin/true\nNoDisplay=True\n",
                encoding="utf-8",
            )
            with patch.object(desktop, "app_dirs", return_value=[apps]):
                found = desktop.load()
            self.assertEqual([g["id"] for g in found], ["desktop_good"])
            self.assertEqual(found[0]["work_dir"], str(work))
            self.assertNotIn("install_dir", found[0])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux-only Lutris/Heroic XDG test")
    def test_lutris_special_chars_and_heroic_xdg_config(self):
        import sqlite3

        from carthage.sources import heroic, lutris

        with tempfile.TemporaryDirectory(prefix="xdg_#1_?q_") as td:
            lutris_dir = Path(td) / "lutris"
            lutris_dir.mkdir()
            con = sqlite3.connect(lutris_dir / "pga.db")
            con.executescript(
                "CREATE TABLE games (id INTEGER, name TEXT, slug TEXT, runner TEXT, installed INTEGER,"
                " directory TEXT, lastplayed INTEGER, playtime REAL, installed_at INTEGER);"
                "CREATE TABLE categories (id INTEGER, name TEXT);"
                "CREATE TABLE games_categories (game_id INTEGER, category_id INTEGER);"
                "INSERT INTO games VALUES (1, 'Celeste', 'celeste', 'linux', 1, '/tmp', 0, 1.5, 0);"
            )
            con.close()
            with patch.dict(os.environ, {"XDG_DATA_HOME": td, "XDG_CONFIG_HOME": td}, clear=False):
                games = lutris.load()
                self.assertEqual(len(games), 1)
                self.assertEqual(games[0]["name"], "Celeste")
                self.assertEqual(heroic.config_dirs()[0], Path(td) / "heroic")

    def test_art_manager_does_not_block_ui_thread_on_keyring(self):
        import time

        from carthage import art
        from carthage.library import Game, GameModel

        def slow_key(_name):
            time.sleep(0.25)
            return ""

        games = GameModel([Game("g1", "Test Game", "desktop", "1", executable="/bin/true")])
        mgr = art.ArtManager(games)
        with patch("carthage.art.keys.get", side_effect=slow_key):
            t0 = time.monotonic()
            mgr.searchGames("portal")
            t1 = time.monotonic()
            mgr.loadCandidates("g1")
            t2 = time.monotonic()
        self.assertLess(t1 - t0, 0.1)
        self.assertLess(t2 - t1, 0.1)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux-only XDG_RUNTIME_DIR socket test")
    def test_instance_socket_name_uses_xdg_runtime_dir_within_bounds(self):
        from carthage import app as carthage_app

        with tempfile.TemporaryDirectory(prefix="rt_") as td:
            with patch.dict(os.environ, {"XDG_RUNTIME_DIR": td}, clear=False):
                self.assertEqual(carthage_app._instance_socket_name(), os.path.join(td, "carthage.sock"))
        long_rt = "/" + "a" * 110
        with patch.dict(os.environ, {"XDG_RUNTIME_DIR": long_rt}, clear=False):
            self.assertTrue(carthage_app._instance_socket_name().startswith("carthage-"))


if __name__ == "__main__":
    unittest.main()
