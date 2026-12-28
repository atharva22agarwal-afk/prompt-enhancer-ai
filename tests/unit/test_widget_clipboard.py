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
    monkeypatch.setattr(widget.time, "sleep", lambda _s: None)
    mock_ctypes = MagicMock()
    mock_ctypes.windll.user32.GetForegroundWindow.return_value = 100
    mock_ctypes.windll.user32.IsClipboardFormatAvailable.return_value = 0
    mock_ctypes.windll.user32.GetClipboardSequenceNumber.return_value = 1
    mock_ctypes.windll.user32.GetAsyncKeyState.return_value = 0
    monkeypatch.setattr(widget, "ctypes", mock_ctypes)

    with patch("tkinter.Canvas"):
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


def test_hotkey_skips_non_text_clipboard_without_wiping_it(btn):
    btn._busy = False
    btn._lock = threading.Lock()
    widget.pyperclip.paste.return_value = "old clipboard"
    widget.pyperclip.copy.reset_mock()
    widget.ctypes.windll.user32.IsClipboardFormatAvailable.return_value = 2  # CF_BITMAP

    btn._hotkey_process()

    widget.pyperclip.copy.assert_not_called()
    btn._flash_error.assert_not_called()
    assert btn._busy is False


def test_hotkey_restores_original_clipboard_when_api_fails(btn):
    btn._busy = False
    btn._lock = threading.Lock()
    widget.pyperclip.paste.side_effect = ["old clipboard", "selected text", "selected text"]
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
    resp.headers = {"content-type": "application/json"}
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
        pytest.skip("Live widget .pid exists; avoid mutating running state")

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


def test_overlong_selection_flashes_error_without_request(btn):
    btn._enhance_and_paste("x" * (widget.MAX_PROMPT_LENGTH + 1), original="old")
    widget.requests.post.assert_not_called()
    btn._flash_error.assert_called_once()
    assert btn._busy is False


def test_json_error_with_charset_is_parsed(btn):
    resp = MagicMock()
    resp.status_code = 422
    resp.headers = {"content-type": "application/json; charset=utf-8"}
    resp.json.return_value = {"detail": "Too many skills"}
    widget.requests.post.return_value = resp
    widget.pyperclip.paste.return_value = "hello"

    btn._enhance_and_paste("hello", original="hello")
    resp.json.assert_called_once()
    btn._flash_error.assert_called_once()
    assert btn._busy is False
