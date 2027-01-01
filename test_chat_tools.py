"""Chat-only desktop and speech checks with synthetic inputs and mocked OS calls."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

_PROFILE = tempfile.TemporaryDirectory(prefix="gd_chat_tools_")
os.environ["APPDATA"] = _PROFILE.name
import main
from gd_core import local_tools as tools, voice, wakeword


class DesktopTests(unittest.TestCase):
    def test_app_labels_and_aliases(self):
        with patch.object(tools.subprocess, "Popen") as launch:
            for name, (label, executable) in tools.SAFE_APPS.items():
                with self.subTest(name=name):
                    self.assertEqual(tools.open_app(label)["status"], "SUCCESS")
                    launch.assert_called_with([executable])
            self.assertEqual(tools.open_app("  EXPLORER ")["status"], "SUCCESS")
            self.assertEqual(tools._resolve_app("explorer"), tools.SAFE_APPS["file explorer"])
            launch.reset_mock()
            self.assertEqual(tools.open_app("notepad --argument")["status"], "FAILURE")
            launch.assert_not_called()

    def test_focus_checks_windows_result(self):
        with patch.object(tools, "_user32") as api, patch.object(tools, "_window_title", return_value="Sample"):
            api.EnumWindows.side_effect = lambda callback, _: callback(11, 0)
            api.SetForegroundWindow.side_effect = [0, 1]
            self.assertEqual(tools.focus_window("sample")["status"], "FAILURE")
            self.assertEqual(tools.focus_window("sample")["status"], "SUCCESS")

    def test_close_explorer_targets_folder_window_only_after_approval(self):
        with patch.object(tools, "_user32") as api, patch.object(tools.subprocess, "run") as run, \
                patch.object(main, "confirm_action", side_effect=[False, True, True]):
            api.FindWindowW.side_effect = [81, 0]
            api.PostMessageW.return_value = 1
            self.assertEqual(main.execute_tool_call("close_app", {"app_name": "explorer"})["status"], "FAILURE")
            api.FindWindowW.assert_not_called()
            self.assertEqual(main.execute_tool_call("close_app", {"app_name": "explorer"})["status"], "SUCCESS")
            self.assertEqual(main.execute_tool_call("close_app", {"app_name": "File Explorer"})["status"], "FAILURE")
            api.PostMessageW.assert_called_once_with(81, 0x0010, 0, 0)
            run.assert_not_called()

    def test_ordinary_builtin_close_and_custom_open_keep_their_limits(self):
        with patch.object(tools.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run, \
                patch.object(tools.subprocess, "Popen") as launch, \
                patch.object(tools, "load_memory", return_value={"my_app_path": __file__}):
            self.assertEqual(tools.open_app("My App")["status"], "SUCCESS")
            launch.assert_called_once_with([__file__])
            for name in ("My App", "cmd", "notepad /F"):
                self.assertEqual(tools.close_app(name)["status"], "FAILURE")
            run.assert_not_called()
            self.assertEqual(tools.close_app("Notepad")["status"], "SUCCESS")
            self.assertEqual(run.call_args.args[0], ["taskkill", "/IM", "notepad.exe", "/F"])

    def test_screen_edges(self):
        with patch.object(tools, "pyautogui") as mouse:
            mouse.size.return_value = (1920, 1080)
            for pos, pixel in [(0, (0, 0)), (500, (960, 540)), (1000, (1919, 1079))]:
                with self.subTest(pos=pos):
                    self.assertEqual(tools.click_at(pos, pos)["status"], "SUCCESS")
                    mouse.click.assert_called_with(x=pixel[0], y=pixel[1], clicks=1, button="left")
            mouse.click.reset_mock()
            for bad in (-1, 1001):
                self.assertEqual(tools.click_at(bad, bad)["status"], "FAILURE")
            mouse.click.assert_not_called()

    def test_blank_memory_is_rejected(self):
        with patch.object(tools, "save_memory") as save:
            for args in [(" ", "test"), ("test", "\t")]:
                self.assertEqual(tools.remember_info(*args)["status"], "FAILURE")
            save.assert_not_called()

    def test_duplicate_timers_replace_old_callbacks(self):
        with patch.object(tools, "_active_timers", {}), patch.object(tools.threading, "Timer") as timer, \
                patch.object(tools.winsound, "Beep", side_effect=OSError), \
                patch.object(tools._user32, "MessageBoxW") as popup:
            for name in ("tea", ""):
                first, second = MagicMock(), MagicMock()
                timer.side_effect = [first, second]
                tools.set_timer(30, name)
                tools.set_timer(60, name)
                first.cancel.assert_called_once()
                timer.call_args_list[-2].args[1]()
                self.assertEqual(tools.cancel_timer(name or "Timer")["status"], "SUCCESS")
                second.cancel.assert_called_once()
                timer.call_args_list[-1].args[1]()
            popup.assert_not_called()

    def test_popup_survives_beep_failure(self):
        with patch.object(tools, "_active_timers", {}), patch.object(tools.threading, "Timer") as timer, \
                patch.object(tools.winsound, "Beep", side_effect=OSError), \
                patch.object(tools._user32, "MessageBoxW") as popup:
            tools.set_timer(30, "tea")
            timer.call_args.args[1]()
            popup.assert_called_once()
            self.assertFalse(tools._active_timers)

    def test_rebind_failure_keeps_previous_hotkey(self):
        with patch.object(main, "_hotkey_registry", {}), patch("keyboard.add_hotkey", side_effect=["old", ValueError(), "new"]), \
                patch("keyboard.remove_hotkey") as remove:
            self.assertTrue(main.register_hotkey("voice", "ctrl+g", lambda: None))
            self.assertFalse(main.update_hotkey("voice", "invalid"))
            remove.assert_not_called()
            self.assertEqual(main._hotkey_registry["voice"]["keys"], "ctrl+g")
            self.assertTrue(main.update_hotkey("voice", "ctrl+k"))
            remove.assert_called_once_with("old")
            self.assertEqual(main._hotkey_registry["voice"]["handle"], "new")

    def test_initial_failure_can_be_corrected(self):
        with patch.object(main, "_hotkey_registry", {}), patch("keyboard.add_hotkey", side_effect=[ValueError(), "new"]) as add:
            self.assertFalse(main.register_hotkey("voice", "invalid", lambda: None))
            self.assertTrue(main.update_hotkey("voice", "ctrl+k"))
            self.assertEqual(add.call_count, 2)


class SpeechTests(unittest.TestCase):
    def test_preloaded_microphone_uses_saved_device(self):
        instance = SimpleNamespace(device=None)
        with patch.object(voice, "_shared_voice_assistant", instance), patch.object(voice, "_voice_input_device", None):
            self.assertIs(voice.get_voice_assistant(device=7), instance)
            self.assertEqual(voice.get_voice_assistant().device, 7)
            self.assertEqual(voice.get_voice_assistant(device=0).device, 0)
            voice.set_voice_input_device(None)
            self.assertIsNone(instance.device)

    def test_mci_failure_falls_back_to_sapi(self):
        async def save(path):
            Path(path).write_bytes(b"simulated audio")

        assistant = object.__new__(voice.VoiceAssistant)
        assistant.debug = False
        for errors in ([1, 3], [1, 0, 3, 0]):
            with self.subTest(errors=errors), patch.object(voice.edge_tts, "Communicate") as edge, \
                    patch.object(voice.ctypes.windll.winmm, "mciSendStringW", side_effect=errors) as mci, \
                    patch.object(voice.pyttsx3, "init") as sapi:
                edge.return_value.save = save
                assistant.speak("sample")
                sapi.return_value.say.assert_called_once_with("sample")
                self.assertEqual(mci.call_count, len(errors))

    def test_wake_word_boundaries(self):
        self.assertFalse(wakeword.phrase_in_transcript("concatenate", "cat"))
        self.assertFalse(wakeword.phrase_in_transcript("cats", "cat"))
        self.assertTrue(wakeword.phrase_in_transcript("Cat, what time is it?", "cat"))
        self.assertTrue(wakeword.phrase_in_transcript("Pay assistant", "hey assistant"))
        self.assertTrue(wakeword.phrase_in_transcript("hey assistant what time is it", "hey assistant"))

    def test_wake_decoder_does_not_prime_away_the_prefix(self):
        listener = wakeword.WakeWordListener("hey assistant")
        listener._model = MagicMock()
        listener._model.transcribe.return_value = ([SimpleNamespace(text="Hey assistant, hello")], None)
        self.assertEqual(listener._transcribe(b"clip"), "Hey assistant, hello")
        self.assertNotIn("initial_prompt", listener._model.transcribe.call_args.kwargs)

    def test_successful_mci_playback_closes_the_alias(self):
        with patch.object(voice.ctypes.windll.winmm, "mciSendStringW", side_effect=[1, 0, 0, 0]) as mci:
            voice.play_mp3_native("sample.mp3")
            self.assertEqual([c.args[0].split()[0] for c in mci.call_args_list], ["close", "open", "play", "close"])


if __name__ == "__main__":
    unittest.main()
