"""Widget clipboard/hotkey regression tests (no display or OS input required)."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from unittest.mock import MagicMock, call, patch

import pytest

import widget

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def btn(monkeypatch):
    monkeypatch.setattr(widget, "keyboard", MagicMock())
    monkeypatch.setattr(widget, "pyautogui", MagicMock())
    monkeypatch.setattr(widget, "pyperclip", MagicMock())
    monkeypatch.setattr(widget, "requests", MagicMock())

    with patch("tkinter.Canvas"), patch(
        "ctypes.windll.user32.GetWindowLongW"
    ), patch("ctypes.windll.user32.SetWindowLongW"):
        root = MagicMock()
        root.winfo_screenwidth.return_value = 1920
        root.winfo_screenheight.return_value = 1080
        root.frame.return_value = "0x1234"
        button = widget.FloatingButton(root)

    button._set_state = MagicMock()
    button._flash_error = MagicMock()
    return button


def test_hotkey_backups_before_clear_and_restores_on_empty_selection(btn):
    btn._busy = False
    btn._lock = threading.Lock()
    widget.pyperclip.paste.side_effect = ["old clipboard", ""]
    widget.pyperclip.copy.reset_mock()
    widget.pyautogui.reset_mock()
    btn._enhance_and_paste = MagicMock()

    btn._hotkey_process()

    # Clear happens after the backup read, and the old clipboard is restored.
    assert widget.pyperclip.copy.call_args_list[0] == call("")
    assert widget.pyperclip.copy.call_args_list[-1] == call("old clipboard")
    widget.pyautogui.hotkey.assert_called_once_with("ctrl", "c")
    btn._enhance_and_paste.assert_not_called()


def test_hotkey_restores_original_clipboard_when_api_fails(btn):
    btn._busy = False
    btn._lock = threading.Lock()
    widget.pyperclip.paste.side_effect = ["old clipboard", "selected text"]
    widget.pyperclip.copy.reset_mock()
    widget.pyautogui.reset_mock()
    widget.requests.post.side_effect = RuntimeError("network down")

    btn._hotkey_process()

    assert widget.pyperclip.copy.call_args_list[-1] == call("old clipboard")
    assert btn._busy is False


def test_hotkey_keeps_enhanced_result_on_success(btn):
    btn._busy = False
    btn._lock = threading.Lock()
    widget.pyperclip.paste.side_effect = ["old clipboard", "selected text"]
    widget.pyperclip.copy.reset_mock()
    widget.pyautogui.reset_mock()
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"result": "enhanced prompt"}
    widget.requests.post.return_value = resp

    btn._hotkey_process()

    assert widget.pyperclip.copy.call_args_list[-1] == call("enhanced prompt")
    assert btn._busy is False
    widget.pyautogui.hotkey.assert_called_with("ctrl", "v")


def test_hotkey_is_blocked_while_busy(btn):
    btn._busy = True
    btn._lock = threading.Lock()
    widget.pyautogui.reset_mock()
    widget.pyperclip.reset_mock()

    btn._hotkey_process()

    widget.pyautogui.keyUp.assert_not_called()
    widget.pyperclip.copy.assert_not_called()


def test_drag_requires_four_pixel_threshold(btn):
    btn._drag_start_x = 0
    btn._drag_start_y = 0
    btn._dragged = False
    btn.root.geometry.reset_mock()

    jitter = type("Event", (), {"x": 2, "y": 2})()
    btn._on_drag(jitter)
    btn.root.geometry.assert_not_called()

    drag = type("Event", (), {"x": 6, "y": 0})()
    btn._on_drag(drag)
    btn.root.geometry.assert_called_once()


def test_import_is_side_effect_free_headless():
    pid_file = os.path.join(REPO, ".pid")
    if os.path.exists(pid_file):
        os.remove(pid_file)

    env = os.environ.copy()
    env.pop("LOCALAPPDATA", None)
    env["DISPLAY"] = ""

    result = subprocess.run(
        [sys.executable, "-c", "import widget; print('IMPORT_OK')"],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "IMPORT_OK" in result.stdout
    assert not os.path.exists(pid_file)
