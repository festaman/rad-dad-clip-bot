import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import launch_bot
from app import migrate_settings
from hotkey import DEFAULT_HOTKEYS


class SettingsUpgrade(unittest.TestCase):
    def test_previous_default_timer_and_potg_rule_gain_five_seconds(self):
        old = {"potg_delay": 20, "device_name": "Focusrite Solo", "rules": [
            {"name": "COD Best Play", "delay": 20},
            {"name": "Fortnite Victory Royale", "delay": 0}]}
        upgraded = migrate_settings(old)
        self.assertEqual(upgraded["potg_delay"], 25)
        self.assertEqual(upgraded["rules"][0]["delay"], 25)
        self.assertEqual(upgraded["rules"][1]["delay"], 0)
        self.assertEqual(upgraded["device_name"], "Focusrite Solo")
        self.assertEqual(old["rules"][0]["delay"], 20)

    def test_custom_timing_survives_an_upgrade(self):
        upgraded = migrate_settings({"potg_delay": 17, "rules": [{"name": "POTG", "delay": 16}]})
        self.assertEqual(upgraded["potg_delay"], 17)
        self.assertEqual(upgraded["rules"][0]["delay"], 16)

    def test_new_version_user_choice_is_not_reset_on_next_launch(self):
        self.assertEqual(migrate_settings({"settings_version": 5, "potg_delay": 20})["potg_delay"], 20)

    def test_invalid_settings_root_is_rejected(self):
        with self.assertRaises(ValueError):
            migrate_settings([])

    def test_existing_settings_gain_the_same_three_default_hotkeys(self):
        old = {"settings_version": 5, "host": "192.168.1.20", "potg_delay": 17}
        result = migrate_settings(old)
        self.assertEqual(result["settings_version"], 8)
        self.assertEqual(result["hotkeys"], DEFAULT_HOTKEYS)
        self.assertEqual(result["host"], old["host"])
        self.assertEqual(result["potg_delay"], 17)
        self.assertNotIn("hotkeys", old)

    def test_custom_hotkeys_round_trip_through_saved_json(self):
        saved = {"settings_version": 6, "hotkeys": {
            "clip": "Alt+Ctrl+K", "potg": "Ctrl+Shift+F8", "victory": "F14"}}
        upgraded = migrate_settings(json.loads(json.dumps(saved)))
        self.assertEqual(upgraded["hotkeys"], {
            "clip": "Ctrl+Alt+K", "potg": "Ctrl+Shift+F8", "victory": "F14", "teach": "F13"})
        self.assertEqual(migrate_settings(upgraded), upgraded)

    def test_bad_hotkeys_reset_only_hotkeys_and_preserve_user_settings(self):
        warnings = []
        saved = {"host": "192.168.1.20", "device_name": "Focusrite Solo", "rules": [],
                 "hotkeys": {"clip": "Ctrl+Alt+F9"}}
        result = migrate_settings(saved, warnings)
        self.assertEqual(result["hotkeys"], DEFAULT_HOTKEYS)
        self.assertEqual(result["host"], saved["host"])
        self.assertEqual(result["device_name"], saved["device_name"])
        self.assertEqual(len(warnings), 1)


class RuntimeSelection(unittest.TestCase):
    def test_real_runtime_probe_checks_version_and_preserves_executable_path(self):
        result = launch_bot.probe_runtime([sys.executable])
        if sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32:
            self.assertEqual(result, str(Path(sys.executable).absolute()))
        else:
            self.assertIsNone(result)

    def test_negative_windows_exit_is_failure_even_with_plausible_output(self):
        output = json.dumps({"executable": sys.executable, "version": [3, 12], "bits": 64})
        failed = subprocess.CompletedProcess([], -1073741515, stdout=output, stderr="")
        with patch("launch_bot.subprocess.run", return_value=failed):
            self.assertIsNone(launch_bot.probe_runtime(["py", "-3.12"]))

    def test_newer_or_32_bit_python_is_not_used_for_pinned_packages(self):
        for version, bits in [([3, 15], 64), ([3, 12], 32)]:
            output = json.dumps({"executable": sys.executable, "version": version, "bits": bits})
            response = subprocess.CompletedProcess([], 0, stdout=output, stderr="")
            with patch("launch_bot.subprocess.run", return_value=response):
                self.assertIsNone(launch_bot.probe_runtime(["python"]))

    def test_existing_compatible_python_does_not_install_another_runtime(self):
        with patch("launch_bot.find_runtime", return_value=sys.executable), \
                patch("launch_bot.find_manager") as manager:
            self.assertEqual(launch_bot.compatible_python(), sys.executable)
            manager.assert_not_called()

    def test_install_manager_adds_312_after_newer_python_is_detected(self):
        with patch("launch_bot.find_runtime", return_value=None), \
                patch("launch_bot.find_manager", return_value="pymanager"), \
                patch("launch_bot.subprocess.run") as run, \
                patch("launch_bot.probe_runtime", return_value="python312.exe"), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(launch_bot.compatible_python(), "python312.exe")
            run.assert_called_once_with(["pymanager", "install", "3.12"], check=True)

    def test_failed_manager_install_stops_before_environment_creation(self):
        with patch("launch_bot.find_runtime", return_value=None), \
                patch("launch_bot.find_manager", return_value="pymanager"), \
                patch("launch_bot.subprocess.run", side_effect=subprocess.CalledProcessError(1, ["pymanager"])), \
                patch("launch_bot.probe_runtime") as probe, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                launch_bot.compatible_python()
            probe.assert_not_called()

    def test_old_launcher_is_not_mistaken_for_install_manager(self):
        failed = subprocess.CompletedProcess([], 2, stdout="", stderr="can't open file help")
        with patch("launch_bot.shutil.which", side_effect=lambda name: "py" if name == "py" else None), \
                patch("launch_bot.subprocess.run", return_value=failed):
            self.assertIsNone(launch_bot.find_manager())

    def test_missing_runtime_reports_specific_setup_help(self):
        with patch("launch_bot.find_runtime", return_value=None), \
                patch("launch_bot.find_manager", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "py install 3.12"):
                launch_bot.compatible_python()


class SetupFailures(unittest.TestCase):
    def test_failed_venv_does_not_continue_to_bootstrap_or_app(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch("launch_bot.probe_runtime", return_value=None), \
                patch("launch_bot.compatible_python", return_value=sys.executable), \
                patch("launch_bot.subprocess.run", side_effect=subprocess.CalledProcessError(-1, ["venv"])) as run, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError):
                launch_bot.prepare_runtime(Path(directory))
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][1:3], ["-m", "venv"])

    def test_missing_interpreter_after_venv_creation_stops_setup(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch("launch_bot.probe_runtime", return_value=None), \
                patch("launch_bot.compatible_python", return_value=sys.executable), \
                patch("launch_bot.subprocess.run") as run, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "not created correctly"):
                launch_bot.prepare_runtime(Path(directory))
            self.assertEqual(run.call_count, 1)

    def test_dependency_install_failure_never_opens_app(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch("launch_bot.prepare_runtime", return_value=sys.executable), \
                patch("launch_bot.subprocess.run", side_effect=subprocess.CalledProcessError(1, ["pip"])) as run, \
                patch("launch_bot.check_dependencies") as check:
            with self.assertRaises(subprocess.CalledProcessError):
                launch_bot.run("setup", Path(directory))
            self.assertEqual(run.call_count, 1)
            self.assertTrue(run.call_args.args[0][-1].endswith("bootstrap.py"))
            check.assert_not_called()

    def test_normal_start_does_not_try_network_install_when_setup_is_missing(self):
        with patch("launch_bot.probe_runtime", return_value=None), \
                patch("launch_bot.compatible_python") as install:
            with self.assertRaisesRegex(RuntimeError, "SETUP_AND_START.bat"):
                launch_bot.run("start")
            install.assert_not_called()

    def test_unusable_old_runtime_is_preserved_with_data_and_model_untouched(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / launch_bot.RUNTIME_NAME).mkdir()
            (root / launch_bot.RUNTIME_NAME / "old.txt").write_text("preserve me")
            (root / "data").mkdir()
            (root / "data/settings.json").write_text('{"phrase":"computer clip that"}')
            (root / "models").mkdir()
            (root / "models/keep.txt").write_text("model data")
            with patch("launch_bot.probe_runtime", side_effect=[None, "new-python"]), \
                    patch("launch_bot.compatible_python", return_value=sys.executable), \
                    patch("launch_bot.subprocess.run"), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(launch_bot.prepare_runtime(root), "new-python")
            backups = list(root.glob(".bot_runtime-backup-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual((backups[0] / "old.txt").read_text(), "preserve me")
            self.assertIn("computer clip that", (root / "data/settings.json").read_text())
            self.assertEqual((root / "models/keep.txt").read_text(), "model data")

    @unittest.skipUnless(sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32, "needs Python 3.12")
    def test_creates_and_uses_a_real_private_runtime(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory)
            executable = launch_bot.prepare_runtime(root)
            result = subprocess.run([executable, "-c", "import sys; print(sys.prefix)"],
                                    check=True, capture_output=True, text=True)
            self.assertEqual(Path(result.stdout.strip()), root / launch_bot.RUNTIME_NAME)
            self.assertEqual(launch_bot.probe_runtime([executable]), executable)


if __name__ == "__main__":
    unittest.main()
