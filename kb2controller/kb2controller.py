"""
KB2Controller - Full controller emulation from keyboard + mouse.
Keyboard -> buttons/sticks (blocked from Roblox via LL hook)
Mouse movement -> right stick (camera)
Mouse clicks -> controller buttons (blocked via Interception driver)

Requires:
  - ViGEmBus driver (https://github.com/nefarius/ViGEmBus/releases)
  - Interception driver (https://github.com/oblitum/Interception/releases)
  - pip install vgamepad interception-python

Run as admin for keyboard blocking.
"""

import vgamepad as vg
import time
import json
import os
import threading
import ctypes
import ctypes.wintypes
import atexit

# Try to import Interception for kernel-level mouse blocking
try:
    from interception import Interception, MouseStroke
    from interception.constants import FilterMouseButtonFlag, MouseButtonFlag
    HAS_INTERCEPTION = True
except ImportError:
    HAS_INTERCEPTION = False

# ── Windows hook constants ────────────────────────────────────────
WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
HC_ACTION = 0

HOOKPROC = ctypes.WINFUNCTYPE(
    ctypes.wintypes.LPARAM, ctypes.c_int,
    ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM,
)

class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", ctypes.wintypes.DWORD),
        ("scanCode", ctypes.wintypes.DWORD),
        ("flags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]

user32 = ctypes.windll.user32
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.wintypes.HINSTANCE, ctypes.wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.wintypes.LPARAM
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = ctypes.wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(ctypes.wintypes.MSG), ctypes.wintypes.HWND, ctypes.c_uint, ctypes.c_uint]
user32.GetMessageW.restype = ctypes.wintypes.BOOL
user32.PostThreadMessageW.argtypes = [ctypes.wintypes.DWORD, ctypes.c_uint, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
user32.PostThreadMessageW.restype = ctypes.wintypes.BOOL

# ── VK codes ──────────────────────────────────────────────────────
VK = {
    "w": 0x57, "a": 0x41, "s": 0x53, "d": 0x44,
    "q": 0x51, "e": 0x45, "r": 0x52, "f": 0x46,
    "v": 0x56, "c": 0x43, "x": 0x58, "z": 0x5A,
    "g": 0x47, "t": 0x54, "b": 0x42,
    "1": 0x31, "2": 0x32, "3": 0x33, "4": 0x34,
    "space": 0x20, "tab": 0x09, "escape": 0x1B,
    "left shift": 0xA0, "left ctrl": 0xA2,
}
# Generic modifier VKs
GENERIC_MOD = {0x10: 0xA0, 0x11: 0xA2, 0x12: 0xA4}

# Never block these
PASSTHROUGH = {0x76, 0x77, 0x78, 0x79, 0x7A, 0x2C}  # F7-F11, PrintScreen

# ── Controller ────────────────────────────────────────────────────
BTN = {
    "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
    "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
    "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
    "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
    "LB": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
    "RB": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
    "BACK": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
    "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
    "DU": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
    "DD": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
    "DL": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
    "DR": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
    "L3": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
    "R3": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
}

# ── JJS Bindings (from HUD screenshot) ────────────────────────────
# B = Melee, Y = Dash, X = Block, DU = Special, DD = Shift Lock
# L3 = Lock On, LB/LT/RT/RB = Abilities
#
# Mouse clicks blocked via Interception driver (kernel-level)
# Mouse movement = right stick (camera)
DEFAULT_BINDINGS = {
    # Movement (left stick)
    "w": "LS_UP", "s": "LS_DOWN", "a": "LS_LEFT", "d": "LS_RIGHT",
    # Combat
    "mouse_left": "B", # Melee (left click)
    "mouse_right": "X",# Block (right click)
    "r": "DL",         # Special ability (D-pad left)
    "q": "Y",          # Dash
    "f": "X",          # Block (also on F key)
    "g": "DR",         # Awakening (D-pad right)
    "e": "DU",         # Awakening (also on E)
    "left shift": "DD",# Shift Lock
    "v": "L3",         # Lock On (will also open emote wheel, but lock-on fires too)
    # Abilities
    "1": "LB",         # Ability 1
    "2": "LT",         # Ability 2
    "3": "RT",         # Ability 3
    "4": "RB",         # Ability 4
    # General
    "space": "A",      # Jump
    "tab": "BACK",     # Menu
    "escape": "START", # Pause
}

STICKS = {"LS_UP", "LS_DOWN", "LS_LEFT", "LS_RIGHT"}
TRIGGERS = {"LT", "RT"}

CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bindings.json")
SETTINGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")

DEFAULT_SETTINGS = {
    "mouse_sensitivity": 3.0,
    "mouse_deadzone": 2,
    "mouse_decay": 0.85,
    "poll_rate_ms": 8,
}


class App:
    def __init__(self):
        self.pad = vg.VX360Gamepad()
        self.running = True
        self.enabled = True
        self.mouse_enabled = True

        # Load config
        self.bindings = self._load(CONFIG, DEFAULT_BINDINGS)
        self.settings = self._load(SETTINGS, DEFAULT_SETTINGS)

        # Key state tracking (prevents key repeat spam)
        self.key_down = set()

        # Stick state
        self.stick = {"LS_UP": False, "LS_DOWN": False, "LS_LEFT": False, "LS_RIGHT": False}
        self.mouse_rx = 0.0
        self.mouse_ry = 0.0
        self.mouse_init = False

        # VK -> action lookup
        self.vk_map = {}
        for name, action in self.bindings.items():
            vk = VK.get(name)
            if vk:
                self.vk_map[vk] = action
        for gen, spec in GENERIC_MOD.items():
            if spec in self.vk_map:
                self.vk_map[gen] = self.vk_map[spec]

        # Mouse click actions
        self.mouse_left_action = self.bindings.get("mouse_left")
        self.mouse_right_action = self.bindings.get("mouse_right")
        self.mouse_left_down = False
        self.mouse_right_down = False

        # Interception context (for mouse click blocking)
        self._interception_ctx = None

        # Hook state
        self._kb_hook = None
        self._kb_proc = None
        self._tid = 0

    def _load(self, path, default):
        if os.path.exists(path):
            with open(path) as f:
                return json.load(f)
        with open(path, "w") as f:
            json.dump(default, f, indent=2)
        return default.copy()

    # ── Controller output ─────────────────────────────────────────

    def press(self, action):
        if action in STICKS:
            self.stick[action] = True
            self._send_sticks()
        elif action in TRIGGERS:
            if action == "LT":
                self.pad.left_trigger(value=255)
            else:
                self.pad.right_trigger(value=255)
            self.pad.update()
        elif action in BTN:
            self.pad.press_button(button=BTN[action])
            self.pad.update()

    def release(self, action):
        if action in STICKS:
            self.stick[action] = False
            self._send_sticks()
        elif action in TRIGGERS:
            if action == "LT":
                self.pad.left_trigger(value=0)
            else:
                self.pad.right_trigger(value=0)
            self.pad.update()
        elif action in BTN:
            self.pad.release_button(button=BTN[action])
            self.pad.update()

    def _send_sticks(self):
        lx = (-1.0 if self.stick["LS_LEFT"] else 0) + (1.0 if self.stick["LS_RIGHT"] else 0)
        ly = (-1.0 if self.stick["LS_DOWN"] else 0) + (1.0 if self.stick["LS_UP"] else 0)
        self.pad.left_joystick_float(x_value_float=lx, y_value_float=ly)

        rx = max(-1.0, min(1.0, self.mouse_rx))
        ry = max(-1.0, min(1.0, self.mouse_ry))
        self.pad.right_joystick_float(x_value_float=rx, y_value_float=ry)
        self.pad.update()

    # ── Keyboard hook ─────────────────────────────────────────────

    def _kb_proc_fn(self, nCode, wParam, lParam):
        try:
            if nCode == HC_ACTION:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                vk = kb.vkCode

                # Passthrough keys
                if vk in PASSTHROUGH:
                    is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    if is_down:
                        if vk == 0x79:    # F10 master toggle
                            self._toggle_all()
                        elif vk == 0x78:  # F9 mouse toggle
                            self._toggle_mouse()
                        elif vk == 0x7A:  # F11 quit
                            self._quit()
                    return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)

                if self.enabled:
                    is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)

                    # Only process actual press/release, skip key repeats
                    if vk in self.vk_map:
                        action = self.vk_map[vk]
                        if is_down and vk not in self.key_down:
                            self.key_down.add(vk)
                            self.press(action)
                        elif not is_down and vk in self.key_down:
                            self.key_down.discard(vk)
                            self.release(action)

                    # Block ALL keyboard from Roblox
                    return 1
        except:
            pass

        return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)

    # ── Interception mouse loop (kernel-level click blocking) ─────

    def _interception_mouse_loop(self):
        """Block mouse clicks at kernel level using Interception driver.
        Only intercepts clicks - movement passes through normally."""
        ctx = Interception()
        self._interception_ctx = ctx

        # Only filter click events, NOT movement
        # Movement passes through to OS without entering our loop
        mouse_filter = (
            FilterMouseButtonFlag.FILTER_MOUSE_LEFT_BUTTON_DOWN
            | FilterMouseButtonFlag.FILTER_MOUSE_LEFT_BUTTON_UP
            | FilterMouseButtonFlag.FILTER_MOUSE_RIGHT_BUTTON_DOWN
            | FilterMouseButtonFlag.FILTER_MOUSE_RIGHT_BUTTON_UP
        )
        ctx.set_filter(ctx.is_mouse, mouse_filter)

        print("[OK] Interception mouse (kernel-level click blocking)")

        try:
            while self.running:
                device = ctx.await_input(timeout_milliseconds=500)
                if device is None:
                    continue

                stroke = ctx.devices[device].receive()
                if stroke is None:
                    continue

                if not isinstance(stroke, MouseStroke):
                    ctx.send(device, stroke)
                    continue

                # If disabled, pass clicks through
                if not self.enabled:
                    ctx.send(device, stroke)
                    continue

                bf = stroke.button_flags
                consumed = False

                # Left click
                if self.mouse_left_action:
                    if bf & MouseButtonFlag.MOUSE_LEFT_BUTTON_DOWN:
                        if not self.mouse_left_down:
                            self.mouse_left_down = True
                            try: self.press(self.mouse_left_action)
                            except: pass
                        consumed = True
                    if bf & MouseButtonFlag.MOUSE_LEFT_BUTTON_UP:
                        self.mouse_left_down = False
                        try: self.release(self.mouse_left_action)
                        except: pass
                        consumed = True

                # Right click
                if self.mouse_right_action:
                    if bf & MouseButtonFlag.MOUSE_RIGHT_BUTTON_DOWN:
                        if not self.mouse_right_down:
                            self.mouse_right_down = True
                            try: self.press(self.mouse_right_action)
                            except: pass
                        consumed = True
                    if bf & MouseButtonFlag.MOUSE_RIGHT_BUTTON_UP:
                        self.mouse_right_down = False
                        try: self.release(self.mouse_right_action)
                        except: pass
                        consumed = True

                # If we handled the click, consume it (don't send to OS)
                # Otherwise pass through (middle click, etc)
                if not consumed:
                    ctx.send(device, stroke)
        except:
            pass
        finally:
            try: ctx.destroy()
            except: pass

    # ── Mouse movement -> right stick ─────────────────────────────

    def _mouse_loop(self):
        s = self.settings
        sens = s["mouse_sensitivity"]
        dz = s["mouse_deadzone"]
        decay = s["mouse_decay"]
        poll = s["poll_rate_ms"] / 1000.0
        last_x = last_y = 0

        while self.running:
            if not self.enabled or not self.mouse_enabled:
                time.sleep(poll)
                continue

            try:
                pt = ctypes.wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                mx, my = pt.x, pt.y
            except:
                time.sleep(poll)
                continue

            if not self.mouse_init:
                last_x, last_y = mx, my
                self.mouse_init = True
                time.sleep(poll)
                continue

            dx = mx - last_x
            dy = my - last_y
            last_x, last_y = mx, my

            if abs(dx) < dz: dx = 0
            if abs(dy) < dz: dy = 0

            if dx != 0 or dy != 0:
                self.mouse_rx = max(-1.0, min(1.0, dx * sens / 50.0))
                self.mouse_ry = max(-1.0, min(1.0, dy * sens / 50.0))
            else:
                self.mouse_rx *= decay
                self.mouse_ry *= decay
                if abs(self.mouse_rx) < 0.01: self.mouse_rx = 0.0
                if abs(self.mouse_ry) < 0.01: self.mouse_ry = 0.0

            self._send_sticks()
            time.sleep(poll)

    # ── Toggles ───────────────────────────────────────────────────

    def _toggle_all(self):
        self.enabled = not self.enabled
        if not self.enabled:
            self.key_down.clear()
            self.mouse_left_down = False
            self.mouse_right_down = False
            self.mouse_rx = self.mouse_ry = 0.0
            for k in self.stick: self.stick[k] = False
            self.pad.reset()
            self.pad.update()
            print("=== OFF === Press F10 to re-enable")
        else:
            self.mouse_init = False
            print("=== ON === Controller active")

    def _toggle_mouse(self):
        self.mouse_enabled = not self.mouse_enabled
        self.mouse_rx = self.mouse_ry = 0.0
        print(f"Mouse camera: {'ON' if self.mouse_enabled else 'OFF'}")

    def _quit(self):
        self.running = False
        if self._tid:
            user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)

    # ── Main ──────────────────────────────────────────────────────

    def run(self):
        print("=" * 50)
        print("  KB2Controller - JJS Full Controller Mode")
        print("=" * 50)
        print()
        print("Controls:")
        print("  WASD         = Move (left stick)")
        print("  Mouse        = Camera (right stick)")
        print("  Left Click   = Melee (B)")
        print("  Right Click  = Block (X)")
        print("  R            = Special ability (D-pad left)")
        print("  F            = Block (X)")
        print("  G            = Awakening (D-pad right)")
        print("  Q            = Dash (Y)")
        print("  E            = Awakening (D-pad up)")
        print("  Left Shift   = Shift Lock (D-pad down)")
        print("  V            = Lock On (L3)")
        print("  Space        = Jump (A)")
        print("  1/2/3/4      = Abilities (LB/LT/RT/RB)")
        print()
        print("  F9  = Toggle mouse camera")
        print("  F10 = Master ON/OFF")
        print("  F11 = Quit")
        print()

        # Countdown
        print(">>> CLICK INTO YOUR GAME NOW <<<")
        for i in range(5, 0, -1):
            print(f"  {i}...")
            time.sleep(1)

        # Mouse camera thread (movement -> right stick)
        threading.Thread(target=self._mouse_loop, daemon=True).start()

        # Interception mouse click thread (kernel-level blocking)
        if HAS_INTERCEPTION:
            threading.Thread(target=self._interception_mouse_loop, daemon=True).start()
        else:
            print("[SKIP] Interception not installed - mouse clicks won't be blocked")
            print("       Install: pip install interception-python")
            print("       + Interception driver from github.com/oblitum/Interception/releases")

        # Keyboard hook thread
        def hook_thread():
            self._tid = ctypes.windll.kernel32.GetCurrentThreadId()

            self._kb_proc = HOOKPROC(self._kb_proc_fn)
            self._kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, None, 0)
            print(f"[{'OK' if self._kb_hook else 'FAIL'}] Keyboard hook")

            if not self._kb_hook:
                print("    -> Run as admin!")

            msg = ctypes.wintypes.MSG()
            while self.running:
                r = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r <= 0: break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            if self._kb_hook:
                user32.UnhookWindowsHookEx(self._kb_hook)

        threading.Thread(target=hook_thread, daemon=True).start()
        time.sleep(0.3)

        print()
        print("ACTIVE! Use Shift Lock (Left Shift) to fix gamepad cursor.")
        print("Press F10 to toggle off if you need to type.")
        print()

        try:
            while self.running:
                time.sleep(0.1)
        except KeyboardInterrupt:
            pass

        # Cleanup interception context
        if self._interception_ctx:
            try: self._interception_ctx.destroy()
            except: pass

        del self.pad
        print("Goodbye!")


if __name__ == "__main__":
    try:
        is_admin = ctypes.windll.shell32.IsUserAnAdmin()
    except:
        is_admin = False
    if not is_admin:
        print("!!! Run as admin for keyboard blocking !!!")
        print()

    try:
        App().run()
    except Exception as e:
        if "vigem" in str(e).lower():
            print("ViGEmBus not installed! https://github.com/nefarius/ViGEmBus/releases")
        else:
            import traceback; traceback.print_exc()
        input("Press Enter...")
