import os
import queue
import sys
import tempfile
import time
import json
import logging
from logging.handlers import RotatingFileHandler
import threading
import ctypes
from ctypes import wintypes
from urllib.parse import urlparse
import tkinter as tk
import pyperclip
import requests
from dotenv import load_dotenv

try:
    import pyautogui
except Exception:  # pragma: no cover - headless Linux CI
    pyautogui = None

try:
    import keyboard
except Exception:  # pragma: no cover - non-Windows/CI
    keyboard = None

# ─── Configuration & Logging (deferred until runtime start) ──────────
MAX_PROMPT_LENGTH = 4000
_REPO_ROOT = os.path.dirname(os.path.abspath(__file__))


def _validate_api_url(url: str) -> str:
    """Allow HTTPS anywhere or HTTP strictly on loopback hosts."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https":
        return url
    if parsed.scheme == "http" and host in ("127.0.0.1", "localhost", "::1"):
        return url
    raise ValueError(f"Refusing insecure non-loopback ENHANCER_API_URL: {url}")


API_URL = os.environ.get("ENHANCER_API_URL", "http://127.0.0.1:8000/api/enhance")
API_TOKEN = os.environ.get("ENHANCER_API_TOKEN", "").strip()

_log_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PromptEnhancer")
_config_file = os.path.join(_log_dir, "config.json")
_pid_file = os.path.join(_REPO_ROOT, ".pid")

log = logging.getLogger("enhancer")


def init_widget_runtime() -> None:
    """Load env, configure rotating logs, and write PID once at startup.

    Import must stay side-effect free so headless CI can import the module and
    test the clipboard/hotkey logic without a display, writable profile, or
    Windows-only APIs.
    """
    global API_URL, API_TOKEN, _log_dir, _config_file, _pid_file
    load_dotenv(os.path.join(_REPO_ROOT, ".env"), override=False)
    load_dotenv(os.path.join(_REPO_ROOT, ".env.local"), override=True)
    port_raw = (os.environ.get("API_PORT") or "8000").strip()
    port = port_raw if port_raw.isdigit() and 1 <= int(port_raw) <= 65535 else "8000"
    API_URL = _validate_api_url(
        (os.environ.get("ENHANCER_API_URL") or f"http://127.0.0.1:{port}/api/enhance").strip()
    )
    API_TOKEN = (os.environ.get("ENHANCER_API_TOKEN") or "").strip()

    _log_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PromptEnhancer")
    os.makedirs(_log_dir, exist_ok=True)
    _config_file = os.path.join(_log_dir, "config.json")
    _pid_file = os.path.join(_REPO_ROOT, ".pid")
    if not log.handlers:
        handler = RotatingFileHandler(
            os.path.join(_log_dir, "widget.log"),
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    log.info("Prompt Enhancer widget initializing...")
    try:
        with open(_pid_file, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception as exc:
        log.warning(f"Could not write .pid file: {exc}")

BTN_SIZE   = 52   # diameter of the main circle
SHADOW_OFF = 4    # shadow offset
CANVAS_PAD = 12   # extra space around circle for pulse ring + shadow
CANVAS_SIZE = BTN_SIZE + (CANVAS_PAD * 2)

# Colors
BLUE   = "#4f86f7"   # Architect
YELLOW = "#f59e0b"   # Razor
PURPLE = "#8b5cf6"   # Maverick
RED    = "#ef4444"   # Error
SHADOW = "#1e293b"
WHITE  = "#ffffff"
BG     = "#010101"   # treated as transparent by Windows

POSTURE_COLORS = {
    "architect": BLUE,
    "razor": YELLOW,
    "maverick": PURPLE,
}


class FloatingButton:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.overrideredirect(True)
        self.root.wm_attributes("-topmost", True)
        if sys.platform == "win32":
            self.root.wm_attributes("-transparentcolor", BG)  # makes BG see-through
        self.root.configure(bg=BG)

        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        self.root.geometry(f"{CANVAS_SIZE}x{CANVAS_SIZE}+{sw - 120}+{sh - 180}")

        # Load persisted posture
        self.posture = "architect"
        try:
            if os.path.exists(_config_file):
                with open(_config_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if data.get("posture") in POSTURE_COLORS:
                        self.posture = data["posture"]
        except Exception as exc:
            log.warning(f"Failed to load config: {exc}")

        # Prevent the window from stealing keyboard focus on click (64-bit safe HWND types)
        try:
            user32 = ctypes.windll.user32
            user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongW.restype = ctypes.c_long
            user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
            user32.SetWindowLongW.restype = ctypes.c_long
            hwnd = int(self.root.frame(), 16)
            style = user32.GetWindowLongW(hwnd, -20)
            user32.SetWindowLongW(hwnd, -20, style | 0x08000000)
        except Exception as exc:
            log.warning(f"Could not set WS_EX_NOACTIVATE; widget may steal focus: {exc}")

        self.canvas = tk.Canvas(
            root, width=CANVAS_SIZE, height=CANVAS_SIZE,
            bg=BG, highlightthickness=0
        )
        self.canvas.pack()

        self._lock = threading.Lock()
        self._ui_queue: queue.Queue[str] = queue.Queue()
        self._dragged   = False
        self._drag_start_x = 0
        self._drag_start_y = 0
        self._busy      = False
        self._pulse_r   = 0
        self._pulse_dir = 1   # 1 = growing, -1 = shrinking
        self._pulse_job = None
        self._error_job = None
        self._ui_poll_job = None
        self._current_state = "idle"

        self._draw("idle")
        self._animate_pulse()
        self._poll_ui_queue()

        self.canvas.bind("<ButtonPress-1>",   self._on_press)
        self.canvas.bind("<B1-Motion>",       self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>",        self._show_context_menu)

        try:
            if keyboard is not None:
                keyboard.add_hotkey(
                    "ctrl+shift+e",
                    lambda: threading.Thread(target=self._hotkey_process, daemon=True).start()
                )
                log.info("Registered global hotkey: Ctrl+Shift+E")
            else:
                log.warning("keyboard module unavailable; global hotkey disabled")
        except Exception as exc:
            log.error(f"Hotkey registration failed: {exc}")

    # ─── Posture Switching & Persistence ────────────────────────────

    def _set_posture(self, posture: str) -> None:
        if posture in POSTURE_COLORS:
            with self._lock:
                self.posture = posture
            log.info(f"Switched active posture to: {posture}")
            try:
                os.makedirs(os.path.dirname(_config_file), exist_ok=True)
                fd, tmp_path = tempfile.mkstemp(dir=os.path.dirname(_config_file), suffix=".tmp")
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump({"posture": posture}, f)
                    os.replace(tmp_path, _config_file)
                except Exception:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                    raise
            except Exception as exc:
                log.warning(f"Could not save config: {exc}")
            self._set_state(self._current_state)

    # ─── Thread-Safe State Dispatcher ───────────────────────────────

    def _poll_ui_queue(self) -> None:
        """Drain worker-thread UI state updates safely on the Tk main thread."""
        try:
            while True:
                state = self._ui_queue.get_nowait()
                if self._error_job is not None:
                    try:
                        self.root.after_cancel(self._error_job)
                    except Exception:
                        pass
                    self._error_job = None
                self._current_state = state
                self._draw(state)
                if state == "error":
                    self._error_job = self.root.after(1500, lambda: self._set_state("idle"))
        except queue.Empty:
            pass
        self._ui_poll_job = self.root.after(30, self._poll_ui_queue)

    def _set_state(self, state: str) -> None:
        """Enqueue drawing updates so worker threads never call Tk APIs directly."""
        self._ui_queue.put(state)

    def _flash_error(self) -> None:
        """Flash red for 1.5 seconds, then return to idle."""
        self._set_state("error")

    _NON_TEXT_FORMATS = frozenset({2, 3, 4, 5, 8, 9, 15, 16, 17})

    def _clipboard_has_non_text(self) -> bool:
        """Return True when the Windows clipboard carries images/files/RTF.

        Clearing such a clipboard with pyperclip.copy("") destroys content the
        user may have copied intentionally, so the hotkey refuses to run.
        """
        if sys.platform != "win32":
            return False
        try:
            user32 = ctypes.windll.user32
            if not user32.OpenClipboard(None):
                return False
            try:
                return any(user32.IsClipboardFormatAvailable(fmt) for fmt in self._NON_TEXT_FORMATS)
            finally:
                user32.CloseClipboard()
        except Exception:
            return False

    def _wait_for_modifier_release(self, timeout: float = 0.5) -> None:
        """Wait briefly until Ctrl/Shift are physically released."""
        if sys.platform != "win32":
            time.sleep(0.02)
            return
        try:
            user32 = ctypes.windll.user32
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if not (user32.GetAsyncKeyState(0x11) or user32.GetAsyncKeyState(0x10) or user32.GetAsyncKeyState(0x5E)):
                    return
                time.sleep(0.01)
        except Exception:
            time.sleep(0.02)

    def _wait_for_clipboard_change(self, timeout: float = 0.5) -> None:
        """Poll the clipboard sequence number instead of sleeping blindly."""
        if sys.platform != "win32":
            time.sleep(0.05)
            return
        try:
            user32 = ctypes.windll.user32
            start = int(user32.GetClipboardSequenceNumber())
            if start == 0:
                time.sleep(0.05)
                return
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if int(user32.GetClipboardSequenceNumber()) != start:
                    return
                time.sleep(0.01)
        except Exception:
            time.sleep(0.05)

    # ─── Context Menu & Quit ────────────────────────────────────────

    def _show_context_menu(self, event: tk.Event) -> None:
        with self._lock:
            current_posture = self.posture
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(
            label=f"{'✓ ' if current_posture == 'architect' else '   '}Posture: Architect (Blue)",
            command=lambda: self._set_posture("architect")
        )
        menu.add_command(
            label=f"{'✓ ' if current_posture == 'razor' else '   '}Posture: Razor (Amber)",
            command=lambda: self._set_posture("razor")
        )
        menu.add_command(
            label=f"{'✓ ' if current_posture == 'maverick' else '   '}Posture: Maverick (Purple)",
            command=lambda: self._set_posture("maverick")
        )
        menu.add_separator()
        menu.add_command(label="Stop / Exit Enhancer", command=self._quit)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass

    def _quit(self) -> None:
        log.info("Widget shutting down cleanly...")
        if keyboard is not None:
            try:
                keyboard.unhook_all_hotkeys()
            except Exception:
                pass
        for job in (self._pulse_job, self._error_job, self._ui_poll_job):
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
        try:
            if os.path.exists(_pid_file):
                with open(_pid_file, "r", encoding="utf-8") as f:
                    if f.read().strip() == str(os.getpid()):
                        os.remove(_pid_file)
        except Exception:
            pass
        self.root.quit()
        self.root.destroy()

    # ─── Drawing ────────────────────────────────────────────────────

    def _draw(self, state: str) -> None:
        self.canvas.delete("all")
        cx = cy = CANVAS_SIZE // 2
        r  = BTN_SIZE // 2

        # Drop shadow  (slightly offset, darker circle)
        self.canvas.create_oval(
            cx - r + SHADOW_OFF, cy - r + SHADOW_OFF,
            cx + r + SHADOW_OFF, cy + r + SHADOW_OFF,
            fill=SHADOW, outline=""
        )

        # Main circle color reflects posture when idle
        active_color = POSTURE_COLORS.get(self.posture, BLUE)
        color = {
            "idle":   active_color,
            "busy":   YELLOW,
            "hotkey": PURPLE,
            "error":  RED,
        }.get(state, active_color)

        self.canvas.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            fill=color, outline=""
        )

        # Icon
        icon = {
            "idle":   "✦",
            "busy":   "◌",
            "hotkey": "⚡",
            "error":  "!",
        }.get(state, "✦")

        self.canvas.create_text(
            cx, cy, text=icon,
            font=("Segoe UI", 20, "bold"),
            fill=WHITE
        )

    # ─── Pulse animation ────────────────────────────────────────────

    def _animate_pulse(self) -> None:
        if not self._busy and self._current_state != "error":
            self.canvas.delete("pulse")
            if self._pulse_r > 0:
                cx = cy = CANVAS_SIZE // 2
                r  = BTN_SIZE // 2
                pr = self._pulse_r
                ring_color = POSTURE_COLORS.get(self.posture, BLUE)
                try:
                    self.canvas.create_oval(
                        cx - r - pr, cy - r - pr,
                        cx + r + pr, cy + r + pr,
                        outline=ring_color, width=1, tags="pulse"
                    )
                except Exception:
                    pass

            self._pulse_r += self._pulse_dir * 0.6
            if self._pulse_r >= 9:
                self._pulse_dir = -1
            elif self._pulse_r <= 0:
                self._pulse_dir = 1
        else:
            self.canvas.delete("pulse")

        self._pulse_job = self.root.after(45, self._animate_pulse)

    # ─── Drag support ───────────────────────────────────────────────

    def _on_press(self, event: tk.Event) -> None:
        self._drag_start_x = event.x
        self._drag_start_y = event.y
        self._dragged = False

    def _on_drag(self, event: tk.Event) -> None:
        if not self._dragged:
            dx = event.x - self._drag_start_x
            dy = event.y - self._drag_start_y
            # 4 px threshold: small jitter must not start a drag/click.
            if abs(dx) < 4 and abs(dy) < 4:
                return
            self._dragged = True
        dx = event.x - self._drag_start_x
        dy = event.y - self._drag_start_y
        self.root.geometry(f"+{self.root.winfo_x() + dx}+{self.root.winfo_y() + dy}")

    def _on_release(self, event: tk.Event) -> None:
        if not self._dragged and not self._busy:
            threading.Thread(target=self._click_process, daemon=True).start()

    # ─── Click — enhance whatever is already on clipboard ───────────

    def _click_process(self) -> None:
        with self._lock:
            if self._busy:
                return
            self._busy = True
        self._set_state("busy")

        try:
            text = (pyperclip.paste() or "").strip()
        except Exception as exc:
            log.error(f"Clipboard read failed on click: {exc}")
            text = ""

        if not text:
            with self._lock:
                self._busy = False
            self._set_state("idle")
            return

        self._enhance_and_paste(text, original=text)

    # ─── Hotkey — auto-copy highlighted text, then enhance ──────────

    def _hotkey_process(self) -> None:
        with self._lock:
            if self._busy:
                return
            self._busy = True
        self._set_state("hotkey")

        original = ""
        text = ""
        try:
            # Always back up the real clipboard before clearing it, so an
            # empty selection restores the user's previous clipboard instead
            # of pasting the old text over the active window.
            try:
                original = pyperclip.paste() or ""
            except Exception as exc:
                log.warning(f"Could not backup clipboard: {exc}")

            try:
                if pyautogui is None:
                    raise RuntimeError("pyautogui is unavailable")
                if self._clipboard_has_non_text():
                    log.warning("Clipboard contains non-text data; skipping hotkey to avoid wiping it.")
                    with self._lock:
                        self._busy = False
                    self._set_state("idle")
                    return
                automation = pyautogui
                # Release modifiers and poll the clipboard sequence instead of
                # using fixed sleeps that race slow clipboard owners.
                self._wait_for_modifier_release()
                automation.keyUp("shift")
                automation.keyUp("ctrl")
                pyperclip.copy("")  # clear AFTER backup so empty selection is detectable
                automation.hotkey("ctrl", "c")
                self._wait_for_clipboard_change()
                text = (pyperclip.paste() or "").strip()
            except Exception as exc:
                log.error(f"Hotkey copy sequence failed: {exc}")
                text = ""

            if not text:
                if original:
                    try:
                        pyperclip.copy(original)
                    except Exception:
                        pass
                with self._lock:
                    self._busy = False
                self._set_state("idle")
                return

            self._enhance_and_paste(text, original=original)
        except Exception as exc:
            log.error(f"Hotkey processing failed: {exc}")
            if original:
                try:
                    pyperclip.copy(original)
                except Exception:
                    pass
            with self._lock:
                self._busy = False
            self._set_state("idle")

    # ─── Shared API call & Safe Clipboard Restoration ───────────────

    def _foreground_hwnd(self) -> int:
        try:
            return int(ctypes.windll.user32.GetForegroundWindow() or 0)
        except Exception:
            return 0

    def _enhance_and_paste(self, text: str, original: str | None = None) -> None:
        if original is None:
            try:
                original = pyperclip.paste() or ""
            except Exception as exc:
                log.warning(f"Could not backup clipboard: {exc}")

        if len(text) > MAX_PROMPT_LENGTH:
            log.warning(f"Selection exceeds {MAX_PROMPT_LENGTH} characters ({len(text)}); skipping request.")
            with self._lock:
                self._busy = False
            self._flash_error()
            return

        if pyautogui is None:
            log.error("pyautogui is unavailable; cannot paste enhanced prompt.")
            with self._lock:
                self._busy = False
            self._flash_error()
            return

        with self._lock:
            active_posture = self.posture

        initial_hwnd = self._foreground_hwnd()
        success = False
        try:
            headers = {"Authorization": f"Bearer {API_TOKEN}"} if API_TOKEN else {}
            resp = requests.post(
                API_URL,
                json={
                    "prompt": text,
                    "posture": active_posture,
                    "mode": "fast",
                },
                timeout=(5, 45),
                headers=headers,
                allow_redirects=False,
            )
            if resp.status_code in (301, 302, 303, 307, 308):
                log.error("API returned a redirect; refusing to follow it.")
                self._flash_error()
            elif resp.status_code == 200:
                ctype = (resp.headers.get("content-type") or "").lower()
                if "application/json" not in ctype:
                    log.error("API returned a non-JSON 200 response.")
                    self._flash_error()
                else:
                    data = resp.json()
                    result = str(data.get("result", data.get("enhanced_prompt", ""))).strip()
                    if result:
                        pyperclip.copy(result)
                        time.sleep(0.1)
                        current_hwnd = self._foreground_hwnd()
                        if initial_hwnd and current_hwnd and current_hwnd != initial_hwnd:
                            log.info("Foreground window changed during enhancement; kept result on clipboard without auto-paste.")
                        else:
                            pyautogui.hotkey("ctrl", "v")
                            time.sleep(0.2)
                        success = True
                        log.info(f"Successfully enhanced prompt using posture {active_posture}.")
                    else:
                        log.error("API returned 200 with empty result.")
                        self._flash_error()
            else:
                ctype = (resp.headers.get("content-type") or "").lower()
                if "application/json" in ctype:
                    payload = resp.json()
                    error_msg = str(payload.get("detail", payload.get("error", "Request failed")))[:200]
                else:
                    error_msg = f"HTTP {resp.status_code} non-JSON response"
                log.error(f"API error ({resp.status_code}): {error_msg}")
                self._flash_error()
        except requests.exceptions.Timeout:
            log.error("Enhancement timed out.")
            self._flash_error()
        except Exception as exc:
            log.error(f"Enhancement error: {type(exc).__name__}")
            self._flash_error()
        finally:
            # Restore original clipboard only on failure and only if the user hasn't copied something newer.
            if not success and original:
                try:
                    current_clip = pyperclip.paste() or ""
                    if current_clip in ("", text):
                        time.sleep(0.1)
                        pyperclip.copy(original)
                except Exception as exc:
                    log.warning(f"Could not restore clipboard: {exc}")
            with self._lock:
                self._busy = False
            if success:
                self._set_state("idle")


if __name__ == "__main__":
    init_widget_runtime()
    root = tk.Tk()
    FloatingButton(root)
    root.attributes("-topmost", True)
    root.mainloop()
