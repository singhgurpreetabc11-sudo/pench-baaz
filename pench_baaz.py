#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PENCH BAAZ - offline Indian kite fighting game (single file, pygame / pygame-ce).

Run:            python pench_baaz.py
Self test:      python pench_baaz.py --selftest   (or set RUN_SELFTEST = True)

Controls: every flyer has a round joystick. Drag DOWN = khench (pull), UP = dheel
(release), flick sideways = thumka. Keyboard: P1 WASD, P2 arrows, P3 IJKL,
P4 keypad 8456. P or Space pauses.

All "manjha" values are abstract game statistics only.
Real sharp / coated kite string is dangerous and banned in many places.
"""
import os
import sys
import json
import math
import time
import random
import logging
import traceback
from array import array

RUN_SELFTEST = False          # Pydroid 3: set True, press Run, read the console

# These hints must be set BEFORE pygame is initialised.
os.environ.setdefault("SDL_IOS_ORIENTATIONS", "LandscapeLeft LandscapeRight")  # also read by SDL on Android
os.environ.setdefault("SDL_TOUCH_MOUSE_EVENTS", "0")    # no fake mouse events from fingers
os.environ.setdefault("SDL_MOUSE_TOUCH_EVENTS", "0")
os.environ.setdefault("SDL_ANDROID_TRAP_BACK_BUTTON", "1")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

H = 720                       # logical height is fixed
BASE_W, MAX_W = 1280, 1720    # logical width follows the screen: 16:9 up to 21.5:9
W = BASE_W                    # changed only by set_screen_width()
FIXED_DT = 1.0 / 60.0
MAX_STEPS = 5
ANCHOR_Y = 648
KITE_FLOOR = 500              # lowest kite height (the rooftop floor)
KITE_CEIL = 78
PULL_MIN = 0.08               # control above this locks the nose and drives the kite
ROUNDS_TO_WIN = 3
NAME_MAX = 10

IS_ANDROID = ("ANDROID_ARGUMENT" in os.environ or "ANDROID_ROOT" in os.environ
              or hasattr(sys, "getandroidapilevel"))


def _base_dir():
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return os.getcwd()


def _writable_dir():
    for folder in (_base_dir(), os.path.expanduser("~"), os.getcwd()):
        probe = os.path.join(folder, ".pb_probe")
        try:
            with open(probe, "w") as fh:
                fh.write("ok")
            os.remove(probe)
            return folder
        except OSError:
            continue
    return _base_dir()


DATA_DIR = _writable_dir()
LOG_PATH = os.path.join(DATA_DIR, "pench_baaz_error.log")
SAVE_PATH = os.path.join(DATA_DIR, "pench_baaz_save.json")

log = logging.getLogger("pench_baaz")
log.setLevel(logging.INFO)
if not log.handlers:
    try:
        _handler = logging.FileHandler(LOG_PATH, encoding="utf-8", delay=True)
    except OSError:
        _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(_handler)


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def wrap_angle(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def width_for(sw, sh):
    """Logical width for a window. The long edge counts, so portrait windows work too.
    4:3 and other narrow screens stay at 1280 and are letterboxed, never stretched."""
    long_side, short_side = max(sw, sh), max(1, min(sw, sh))
    return int(clamp(round(H * long_side / float(short_side) / 2.0) * 2, BASE_W, MAX_W))


def set_screen_width(width):
    global W
    W = int(width)


def safe_x():
    """Side margin for notches and rounded corners."""
    return int(clamp(24 + (W - BASE_W) // 4, 24, 72))


def column_x():
    """Left edge of the centred 1280-wide menu column."""
    return (W - BASE_W) // 2


def android_activity():
    """The running Android activity through pyjnius, or None."""
    if not IS_ANDROID:
        return None
    try:
        from jnius import autoclass
    except Exception as exc:
        log.info("pyjnius unavailable (%s)", exc)
        return None
    for cls_name, attr in (("org.kivy.android.PythonActivity", "mActivity"),
                           ("org.renpy.android.PythonSDLActivity", "mActivity"),
                           ("org.libsdl.app.SDLActivity", "mSingleton")):
        try:
            activity = getattr(autoclass(cls_name), attr)
            if activity is not None:
                return activity
        except Exception as exc:
            log.info("Android activity %s not usable (%s)", cls_name, exc)
    return None


def request_landscape():
    """Ask Android for landscape. This is only a request: the system may ignore it,
    so the rotate prompt stays as a fallback."""
    activity = android_activity()
    if activity is None:
        return
    try:
        activity.setRequestedOrientation(6)        # SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        log.info("Landscape requested")
    except Exception as exc:
        log.info("Landscape request not accepted (%s)", exc)


# ---------------------------------------------------------------------------
# DATA TABLES
# ---------------------------------------------------------------------------
PALETTE = [(230, 57, 70), (255, 140, 0), (255, 209, 0), (46, 170, 80), (0, 165, 180),
           (37, 99, 235), (124, 58, 237), (236, 72, 153), (250, 250, 250), (30, 30, 40)]
SKINS = [(255, 219, 172), (232, 184, 135), (198, 134, 84), (141, 85, 54)]

# name, speed, spin, toughness
SHAPES = [("Patang", 1.00, 1.00, 1.00), ("Guddi", 0.95, 0.88, 1.08),
          ("Tukkal", 0.90, 0.92, 1.15), ("Pipa", 1.05, 1.08, 0.92), ("Delta", 1.12, 1.15, 0.84)]
PATTERNS = ["Solid", "Half", "Stripes", "Cross", "Dots", "Checker", "Burst"]
TAILS = ["None", "Ribbon", "Chain", "Double", "Tassel"]
DECOS = ["None", "Star", "Moon", "Eyes", "Border"]
FACES = ["Smile", "Grin", "Focus", "Mooch"]
HAIRS = ["Short", "Long", "Spiky", "Bun"]
HEADS = ["None", "Cap", "Pagdi", "Topi", "Shades"]
CLOTHES = ["Kurta", "T-Shirt", "Jacket", "Hoodie"]
BACKGROUNDS = ["Indian Rooftops", "Basant Festival", "Night Sky", "Green Hills", "Sea Coast"]
DIFFICULTY = ["Easy", "Medium", "Hard"]
BOT_NAMES = ["Raju", "Chhotu", "Pinky", "Bittu", "Salim", "Meena", "Guddu", "Sonu"]
PERSONAS = ["Hunter", "Cautious", "Trickster", "Rusher", "Patient"]


# ---------------------------------------------------------------------------
# SAVE SYSTEM
# ---------------------------------------------------------------------------
def default_profile(i):
    return {
        "name": "",
        "kite": {"shape": i % 5, "c1": [0, 5, 3, 6][i % 4], "c2": [2, 8, 2, 8][i % 4],
                 "pattern": [1, 2, 3, 6][i % 4], "tail": 1, "deco": 0},
        "manjha": {"length": 5, "thickness": 5, "strength": 5, "sharpness": 5,
                   "color": [0, 5, 3, 6][i % 4]},
        "char": {"face": i % 4, "skin": (i + 1) % 4, "hair": i % 4, "head": i % 5,
                 "cloth": i % 4, "color": [5, 0, 1, 3][i % 4]},
    }


def default_save():
    return {"mode": "solo", "friends": 2, "solo_bots": 1, "friend_bots": 0, "difficulty": 1,
            "background": 0, "sound": True, "vibrate": True, "tutorial_seen": False, "invert_stick": False,
            "profiles": [default_profile(i) for i in range(4)]}


def clean_name(text):
    if not isinstance(text, str):
        return ""
    return "".join(ch for ch in text if 32 <= ord(ch) < 127)[:NAME_MAX]


def _int(value, lo, hi, fallback):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    if value != value or value in (float("inf"), float("-inf")):
        return fallback
    return int(clamp(int(value), lo, hi))


def sanitize(raw):
    """Turn any loaded object into a valid save dictionary."""
    data = default_save()
    if not isinstance(raw, dict):
        return data
    if raw.get("mode") in ("solo", "friends"):
        data["mode"] = raw["mode"]
    for key, lo, hi in (("friends", 2, 4), ("solo_bots", 1, 5), ("friend_bots", 0, 4),
                        ("difficulty", 0, 2), ("background", 0, len(BACKGROUNDS) - 1)):
        data[key] = _int(raw.get(key), lo, hi, data[key])
    for key in ("sound", "vibrate", "tutorial_seen", "invert_stick"):
        if isinstance(raw.get(key), bool):
            data[key] = raw[key]
    limits = {
        "kite": {"shape": (0, 4), "c1": (0, 9), "c2": (0, 9), "pattern": (0, 6), "tail": (0, 4), "deco": (0, 4)},
        "manjha": {"length": (1, 10), "thickness": (1, 10), "strength": (1, 10), "sharpness": (1, 10), "color": (0, 9)},
        "char": {"face": (0, 3), "skin": (0, 3), "hair": (0, 3), "head": (0, 4), "cloth": (0, 3), "color": (0, 9)},
    }
    profiles = raw.get("profiles")
    if isinstance(profiles, list):
        for i, prof in enumerate(profiles[:4]):
            if not isinstance(prof, dict):
                continue
            data["profiles"][i]["name"] = clean_name(prof.get("name", ""))
            for group, fields in limits.items():
                src = prof.get(group)
                if not isinstance(src, dict):
                    continue
                for field, (lo, hi) in fields.items():
                    data["profiles"][i][group][field] = _int(src.get(field), lo, hi, data["profiles"][i][group][field])
    return data


def load_save(path=SAVE_PATH):
    if not os.path.exists(path):
        return default_save()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return sanitize(json.load(fh))
    except (OSError, ValueError, RecursionError):
        log.exception("Save file unreadable, using defaults")
        try:
            os.replace(path, path + ".bad")
        except OSError:
            log.exception("Could not keep a copy of the bad save")
        return default_save()


def write_save(data, path=SAVE_PATH):
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)
        os.replace(tmp, path)
        return True
    except OSError:
        log.exception("Could not write save file")
        return False


def display_names(data, count):
    """Typed names, 'Guest' as fallback, always unique."""
    names = []
    for i in range(count):
        base = data["profiles"][i]["name"].strip() or "Guest"
        name, n = base, 2
        while name in names:
            name = "%s %d" % (base, n)
            n += 1
        names.append(name)
    return names


# ---------------------------------------------------------------------------
# SOUND (all synthesised) AND HAPTICS
# ---------------------------------------------------------------------------
class Audio:
    def __init__(self, enabled=True):
        self.sounds = {}
        self.ok = False
        self.enabled = enabled
        self.wind_channel = None
        self.last = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(22050, -16, 1, 512)
            freq, size, channels = pygame.mixer.get_init()
            if size != -16:
                raise ValueError("unsupported mixer sample size %s" % size)
            self.rate, self.channels = freq, channels
            pygame.mixer.set_num_channels(16)
            self._build()
            self.ok = True
        except Exception:
            log.exception("Audio unavailable; continuing without sound")

    def _make(self, samples):
        data = array("h")
        for s in samples:
            v = int(clamp(s, -1.0, 1.0) * 32000)
            for _ in range(self.channels):
                data.append(v)
        return pygame.mixer.Sound(buffer=data.tobytes())

    def _tone(self, dur, f0, f1, vol, noise=0.0, decay=3.0):
        n = int(self.rate * dur)
        phase, low, out = 0.0, 0.0, []
        rnd = random.Random(int(f0 * 7 + f1))
        for i in range(n):
            t = i / float(n)
            phase += 2 * math.pi * (f0 + (f1 - f0) * t) / self.rate
            low += (rnd.uniform(-1, 1) - low) * 0.25
            env = min(1.0, i / 120.0) * math.exp(-decay * t) * min(1.0, (n - i) / 120.0)
            out.append((math.sin(phase) * (1 - noise) + low * noise * 2.0) * env * vol)
        return out

    def _build(self):
        rnd = random.Random(7)
        n = int(self.rate * 2.0)
        a, b, raw = 0.0, 0.0, []
        for i in range(n + 2000):
            a += (rnd.uniform(-1, 1) - a) * 0.04
            b += (a - b) * 0.08
            raw.append(b * 2.6 * (0.75 + 0.25 * math.sin(2 * math.pi * i / n * 3)))
        for i in range(2000):                      # crossfade so the loop has no click
            k = i / 2000.0
            raw[i] = raw[i] * k + raw[n + i] * (1 - k)
        self.sounds["wind"] = self._make(raw[:n])
        self.sounds["pull"] = self._make(self._tone(0.18, 260, 620, 0.35, 0.45))
        self.sounds["release"] = self._make(self._tone(0.22, 520, 190, 0.28, 0.5))
        self.sounds["string"] = self._make(self._tone(0.12, 900, 980, 0.16, 0.1, 5))
        reel = []
        for _ in range(5):
            reel += self._tone(0.018, 1500, 700, 0.25, 0.6, 6) + [0.0] * int(self.rate * 0.02)
        self.sounds["reel"] = self._make(reel)
        self.sounds["pench"] = self._make(self._tone(0.10, 2100, 3300, 0.22, 0.6))
        self.sounds["cut"] = self._make(self._tone(0.06, 3000, 300, 0.6, 0.8) + self._tone(0.5, 700, 180, 0.35, 0.1))
        win = []
        for f in (523, 659, 784, 1047):
            win += self._tone(0.14, f, f, 0.35, 0.0, 2)
        self.sounds["win"] = self._make(win)
        self.sounds["click"] = self._make(self._tone(0.05, 700, 900, 0.25))

    def play(self, name, volume=1.0, gap=0.0):
        if not (self.ok and self.enabled):
            return
        now = time.time()
        if now - self.last.get(name, 0) < gap:
            return
        self.last[name] = now
        ch = self.sounds[name].play()
        if ch is not None:
            ch.set_volume(clamp(volume, 0.0, 1.0))

    def wind(self, level):
        if not self.ok:
            return
        if not self.enabled or level <= 0:
            if self.wind_channel is not None:
                self.wind_channel.stop()
                self.wind_channel = None
            return
        if self.wind_channel is None:
            self.wind_channel = self.sounds["wind"].play(-1)
        if self.wind_channel is not None:
            self.wind_channel.set_volume(clamp(level, 0.0, 1.0))


class Haptics:
    """Optional vibration. Any missing library simply disables it."""

    def __init__(self, enabled=True):
        self.enabled = enabled
        self.backend = None
        if not IS_ANDROID:
            return
        try:
            activity = android_activity()
            if activity is not None:
                service = activity.getSystemService("vibrator")
                self.backend = lambda ms: service.vibrate(int(ms))
        except Exception as exc:
            log.info("Vibration: Android service unavailable (%s)", exc)
        if self.backend is None:
            try:
                from plyer import vibrator
                self.backend = lambda ms: vibrator.vibrate(ms / 1000.0)
            except Exception as exc:
                log.info("Vibration: plyer unavailable (%s)", exc)

    def buzz(self, ms):
        if not (self.enabled and self.backend):
            return
        try:
            self.backend(ms)
        except Exception:
            log.exception("Vibration failed; disabled")
            self.backend = None

# ---------------------------------------------------------------------------
# DRAWING HELPERS
# ---------------------------------------------------------------------------
_fonts, _texts = {}, {}


def font(size):
    if size not in _fonts:
        _fonts[size] = pygame.font.Font(None, size)
    return _fonts[size]


def text(surf, msg, size, color, pos, anchor="center", shadow=True):
    key = (msg, size, color)
    pair = _texts.get(key)
    if pair is None:
        if len(_texts) > 500:
            _texts.clear()
        f = font(size)
        pair = _texts[key] = (f.render(msg, True, color), f.render(msg, True, (20, 15, 30)))
    img, shade = pair
    rect = img.get_rect()
    setattr(rect, anchor, (int(pos[0]), int(pos[1])))
    if shadow:
        surf.blit(shade, rect.move(2, 2))
    surf.blit(img, rect)
    return rect


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def panel(surf, rect, color=(20, 18, 40), alpha=190, radius=16):
    layer = pygame.Surface((rect[2], rect[3]), pygame.SRCALPHA)
    pygame.draw.rect(layer, (color[0], color[1], color[2], alpha), (0, 0, rect[2], rect[3]), border_radius=radius)
    surf.blit(layer, (rect[0], rect[1]))


# ---------------------------------------------------------------------------
# KITES
# ---------------------------------------------------------------------------
def shape_points(shape, s):
    """Outline of a kite inside a (2s x 2s) box, nose pointing up."""
    c = s
    if shape == 0:      # Patang
        pts = [(0, -0.95), (0.85, -0.05), (0, 0.95), (-0.85, -0.05)]
    elif shape == 1:    # Guddi with tail paper
        pts = [(0, -0.9), (0.85, -0.15), (0.1, 0.65), (0.38, 0.95), (-0.38, 0.95), (-0.1, 0.65), (-0.85, -0.15)]
    elif shape == 2:    # Tukkal
        pts = [(0, -0.95), (0.45, -0.82), (0.8, -0.45), (0.82, -0.05), (0.5, 0.2), (0.62, 0.55),
               (0, 0.95), (-0.62, 0.55), (-0.5, 0.2), (-0.82, -0.05), (-0.8, -0.45), (-0.45, -0.82)]
    elif shape == 3:    # Pipa
        pts = [(0, -0.95), (0.7, -0.5), (0.7, 0.3), (0, 0.95), (-0.7, 0.3), (-0.7, -0.5)]
    else:               # Delta
        pts = [(0, -0.95), (0.95, 0.6), (0.3, 0.42), (0, 0.8), (-0.3, 0.42), (-0.95, 0.6)]
    return [(c + x * s * 0.98, c + y * s * 0.98) for x, y in pts]


def make_kite(style, s):
    shape, pattern, deco = style["shape"], style["pattern"], style["deco"]
    c1, c2 = PALETTE[style["c1"]], PALETTE[style["c2"]]
    size = int(s * 2) + 2
    art = pygame.Surface((size, size), pygame.SRCALPHA)
    art.fill((c1[0], c1[1], c1[2], 255))
    if pattern == 1:
        pygame.draw.rect(art, c2, (int(s), 0, size, size))
    elif pattern == 2:
        for y in range(0, size, max(2, int(s * 0.5))):
            pygame.draw.rect(art, c2, (0, y, size, max(1, int(s * 0.25))))
    elif pattern == 3:
        pygame.draw.line(art, c2, (0, 0), (size, size), max(2, int(s * 0.3)))
        pygame.draw.line(art, c2, (size, 0), (0, size), max(2, int(s * 0.3)))
    elif pattern == 4:
        step = max(4, int(s * 0.5))
        for y in range(step // 2, size, step):
            for x in range(step // 2, size, step):
                pygame.draw.circle(art, c2, (x, y), max(1, int(s * 0.12)))
    elif pattern == 5:
        step = max(3, int(s * 0.45))
        for iy in range(size // step + 1):
            for ix in range(size // step + 1):
                if (ix + iy) % 2:
                    pygame.draw.rect(art, c2, (ix * step, iy * step, step, step))
    elif pattern == 6:
        for k in range(0, 12, 2):
            a0, a1 = k * math.pi / 6, (k + 1) * math.pi / 6
            pygame.draw.polygon(art, c2, [(s, s), (s + math.cos(a0) * s * 2, s + math.sin(a0) * s * 2),
                                          (s + math.cos(a1) * s * 2, s + math.sin(a1) * s * 2)])
    pts = shape_points(shape, s)
    if deco == 1:
        star = []
        for k in range(10):
            r = s * (0.32 if k % 2 == 0 else 0.14)
            a = -math.pi / 2 + k * math.pi / 5
            star.append((s + math.cos(a) * r, s + math.sin(a) * r))
        pygame.draw.polygon(art, (255, 225, 60), star)
    elif deco == 2:
        pygame.draw.circle(art, (255, 250, 210), (int(s), int(s * 0.85)), int(s * 0.28))
        pygame.draw.circle(art, c1, (int(s * 1.15), int(s * 0.77)), int(s * 0.23))
    elif deco == 3:
        for dx in (-0.25, 0.25):
            pygame.draw.circle(art, (255, 255, 255), (int(s + dx * s), int(s * 0.75)), int(s * 0.18))
            pygame.draw.circle(art, (15, 15, 20), (int(s + dx * s), int(s * 0.79)), max(1, int(s * 0.09)))
    mask = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.polygon(mask, (255, 255, 255, 255), pts)
    art.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    bamboo = (176, 132, 70)
    wide = max(1, int(s * 0.07))
    pygame.draw.line(art, bamboo, (s, s * 0.08), (s, s * 1.88), wide)
    bow = [(s - s * 0.8, s * 0.95), (s - s * 0.42, s * 0.55), (s, s * 0.42), (s + s * 0.42, s * 0.55), (s + s * 0.8, s * 0.95)]
    pygame.draw.lines(art, bamboo, False, bow, wide)
    pygame.draw.polygon(art, (255, 215, 90) if deco == 4 else (40, 25, 30), pts, max(2, int(s * 0.12)) if deco == 4 else 1)
    pygame.draw.circle(art, (255, 250, 235), (int(s), int(s)), max(1, int(s * 0.08)))
    return art


def make_shadow(sprite):
    shadow = sprite.copy()
    shadow.fill((0, 0, 0, 70), special_flags=pygame.BLEND_RGBA_MULT)
    return shadow


def draw_rotated(surf, sprite, pos, angle):
    img = pygame.transform.rotate(sprite, -math.degrees(angle))
    surf.blit(img, img.get_rect(center=(int(pos[0]), int(pos[1]))))


def draw_nose(surf, kite, size):
    """Bright arrow just ahead of the nose, so the heading is easy to read."""
    if not kite.alive:
        return
    nx, ny = math.sin(kite.angle), -math.cos(kite.angle)
    bx, by = kite.x + nx * (size + 5), kite.y + ny * (size + 5)
    pts = [(bx + nx * 11, by + ny * 11), (bx - ny * 7, by + nx * 7), (bx + ny * 7, by - nx * 7)]
    pygame.draw.polygon(surf, (255, 240, 90), pts)
    pygame.draw.polygon(surf, (50, 30, 40), pts, 1)


def draw_tail(surf, style, pts):
    kind = style["tail"]
    if kind == 0 or len(pts) < 3:
        return
    c1, c2 = PALETTE[style["c1"]], PALETTE[style["c2"]]
    if kind == 1:
        pygame.draw.lines(surf, c2, False, pts, 4)
    elif kind == 2:
        pygame.draw.lines(surf, (240, 240, 240), False, pts, 1)
        for i, p in enumerate(pts[1:]):
            pygame.draw.circle(surf, c1 if i % 2 else c2, (int(p[0]), int(p[1])), 4)
    elif kind == 3:
        for off, col in ((-5, c1), (5, c2)):
            pygame.draw.lines(surf, col, False, [(p[0] + off * (i / 6.0), p[1]) for i, p in enumerate(pts)], 3)
    else:
        end = pts[len(pts) // 2]
        pygame.draw.lines(surf, c2, False, pts[:len(pts) // 2 + 1], 2)
        for dx in (-6, -2, 2, 6):
            pygame.draw.line(surf, c1, end, (end[0] + dx, end[1] + 14), 2)


# ---------------------------------------------------------------------------
# CHARACTER AND REEL
# ---------------------------------------------------------------------------
def draw_character(surf, style, x, y, scale=1.0, hand=0.0, reel_angle=0.0, reel_color=(230, 57, 70)):
    """(x, y) is the feet. hand: -1 (dheel) .. 1 (pull). Returns the string hand position."""
    def p(dx, dy):
        return (int(x + dx * scale), int(y + dy * scale))

    def ln(color, a, b, width):
        pygame.draw.line(surf, color, p(*a), p(*b), max(1, int(width * scale)))

    def circ(color, c, r):
        pygame.draw.circle(surf, color, p(*c), max(1, int(r * scale)))

    skin = SKINS[style["skin"]]
    cloth = PALETTE[style["color"]]
    dark = mix(cloth, (0, 0, 0), 0.35)
    hair = (35, 22, 18)
    ln((45, 45, 70), (-9, -36), (-11, 0), 10)
    ln((45, 45, 70), (9, -36), (11, 0), 10)
    kind = style["cloth"]
    hem = -24 if kind == 0 else -34
    pygame.draw.polygon(surf, cloth, [p(-16, -76), p(16, -76), p(19, hem), p(-19, hem)])
    if kind == 0:
        ln((255, 235, 170), (0, -74), (0, -50), 3)
    elif kind == 2:
        pygame.draw.polygon(surf, (245, 245, 245), [p(-6, -76), p(6, -76), p(0, -52)])
        ln(dark, (0, -52), (0, hem), 3)
    elif kind == 3:
        circ(dark, (0, -77), 12)
        ln((245, 245, 245), (-4, -70), (-4, -58), 2)
        ln((245, 245, 245), (4, -70), (4, -58), 2)
    if style["hair"] == 1:
        pygame.draw.ellipse(surf, hair, (p(-17, -112)[0], p(-17, -112)[1], int(34 * scale), int(42 * scale)))
    circ(skin, (0, -94), 15)
    if style["hair"] == 2:
        for i in range(-2, 3):
            pygame.draw.polygon(surf, hair, [p(i * 6 - 5, -105), p(i * 6, -119), p(i * 6 + 5, -105)])
    pygame.draw.ellipse(surf, hair, (p(-15, -111)[0], p(-15, -111)[1], max(1, int(30 * scale)), max(1, int(13 * scale))))
    if style["hair"] == 3:
        circ(hair, (0, -113), 7)
    face = style["face"]
    for ex in (-5, 5):
        circ((20, 15, 15), (ex, -96), 2)
    if face == 0:
        pygame.draw.lines(surf, (120, 40, 40), False, [p(-5, -87), p(0, -85), p(5, -87)], 2)
    elif face == 1:
        pygame.draw.polygon(surf, (255, 255, 255), [p(-6, -89), p(6, -89), p(0, -84)])
    elif face == 2:
        ln((40, 20, 20), (-9, -101), (-2, -99), 2)
        ln((40, 20, 20), (9, -101), (2, -99), 2)
        ln((120, 40, 40), (-4, -86), (4, -86), 2)
    else:
        pygame.draw.lines(surf, hair, False, [p(-10, -86), p(-3, -90), p(0, -88), p(3, -90), p(10, -86)], max(1, int(3 * scale)))
    head = style["head"]
    if head == 1:
        pygame.draw.polygon(surf, dark, [p(-14, -103), p(-10, -112), p(10, -112), p(14, -103), p(24, -101), p(14, -100)])
    elif head == 2:
        for i, col in enumerate(((255, 140, 0), (230, 57, 70), (255, 185, 0))):
            pygame.draw.ellipse(surf, col, (p(-17 + i * 2, -115 - i * 5)[0], p(-17 + i * 2, -115 - i * 5)[1],
                                            max(1, int((34 - i * 4) * scale)), max(1, int(12 * scale))))
    elif head == 3:
        pygame.draw.polygon(surf, (245, 245, 245), [p(-13, -104), p(-8, -115), p(8, -115), p(13, -104)])
    elif head == 4:
        ln((15, 15, 20), (-12, -97), (12, -97), 2)
        circ((15, 15, 20), (-5, -96), 4)
        circ((15, 15, 20), (5, -96), 4)
    # reel hand (left) and string hand (right)
    ln(skin, (-14, -70), (-28, -52), 7)
    hx, hy = 28, -76 + 20 * clamp(hand, -1.0, 1.0)
    ln(cloth, (14, -70), (22, -62), 8)
    ln(skin, (22, -62), (hx, hy), 6)
    circ(skin, (hx, hy), 4)
    cx, cy = -32, -48
    circ((160, 110, 60), (cx, cy), 13)
    circ(reel_color, (cx, cy), 9)
    for k in range(3):
        a = reel_angle + k * math.pi / 3
        ln((245, 235, 210), (cx - math.cos(a) * 12, cy - math.sin(a) * 12), (cx + math.cos(a) * 12, cy + math.sin(a) * 12), 2)
    return (x + hx * scale, y + hy * scale)


# ---------------------------------------------------------------------------
# BACKGROUNDS
# ---------------------------------------------------------------------------
SKY = [((62, 140, 230), (255, 212, 165)), ((70, 172, 250), (255, 236, 140)), ((6, 8, 30), (58, 44, 98)),
       ((86, 162, 244), (222, 244, 255)), ((34, 118, 208), (255, 188, 135))]


class Scenery:
    """Layers, back to front: sky (cached) - clouds, far kites, birds (moving) -
    land: far, middle and near layers plus terrace (cached) - small animations."""
    LAND_Y = 340                               # nothing in the land layer is higher than this

    def __init__(self, theme):
        self.theme = theme
        self.width = W
        rnd = random.Random(100 + theme)
        scale = W / float(BASE_W)
        self.clouds = []                       # [x, y, depth 0 (far) or 1 (near)]
        for i in range(int(8 * scale)):
            depth = i % 2
            self.clouds.append([rnd.uniform(-100, W), rnd.uniform(30, 200) + (0 if depth else 130), depth])
        self.clouds.sort(key=lambda c: c[2])
        self.birds = []                        # [x, y, speed, phase, size]
        for _ in range(int(3 * scale)):
            fx, fy, sp = rnd.uniform(0, W), rnd.uniform(80, 300), rnd.uniform(22, 55)
            size = rnd.uniform(6, 11)
            for j in range(rnd.randrange(2, 5)):
                self.birds.append([fx - j * 26, fy + (j % 2) * 16 + j * 4, sp, rnd.uniform(0, 6), size])
        self.stars = [(rnd.randrange(W), rnd.randrange(470), rnd.uniform(0, 6)) for _ in range(int(130 * scale))]
        count = int((16 if theme == 1 else 4) * scale)
        self.far = [[(i + rnd.random()) * W / count, rnd.uniform(90, 380), rnd.choice(PALETTE[:8]), rnd.uniform(0, 6)]
                    for i in range(count)]
        self.waves = [(rnd.uniform(0, W), rnd.randrange(508, 596), rnd.uniform(10, 34)) for _ in range(int(60 * scale))]
        self.t = 0.0
        self.static = self._build_sky()
        self.tint = pygame.Surface((W, 200), pygame.SRCALPHA)
        self.land = self._build_land(rnd)
        self.cloud_art = [self._build_cloud(0.6, 85 if theme != 2 else 45),
                          self._build_cloud(1.15, 165 if theme != 2 else 75)]

    # ----- cached layers -----
    def _build_cloud(self, scale, alpha):
        surf = pygame.Surface((int(220 * scale), int(96 * scale)), pygame.SRCALPHA)
        col = (130, 125, 175) if self.theme == 2 else (255, 255, 255)
        for cx, cy, r in ((55, 58, 30), (95, 42, 40), (140, 52, 34), (175, 62, 25), (110, 62, 32)):
            pygame.draw.circle(surf, (col[0], col[1], col[2], alpha), (int(cx * scale), int(cy * scale)), int(r * scale))
        return surf.convert_alpha()

    def _build_sky(self):
        surf = pygame.Surface((W, H))
        top, bottom = SKY[self.theme]
        for y in range(0, H, 3):
            pygame.draw.rect(surf, mix(top, bottom, min(1.0, y / 600.0) ** 1.3), (0, y, W, 3))
        if self.theme == 2:
            mx = W - 210
            pygame.draw.circle(surf, (245, 240, 205), (mx, 140), 46)
            pygame.draw.circle(surf, mix(top, bottom, 0.14), (mx + 18, 128), 40)
        else:
            sx, sy = (W - 260, 440) if self.theme == 4 else (W - 190, 140)
            base = mix(top, bottom, min(1.0, sy / 600.0) ** 1.3)
            for i, r in enumerate((104, 84, 66, 50)):
                pygame.draw.circle(surf, mix(base, (255, 246, 196), (0.18, 0.34, 0.6, 1.0)[i]), (sx, sy), r)
        return surf.convert()

    def _ridge(self, surf, rnd, base, amp, col, step=36, rough=0.0):
        """A rolling ridge spanning the whole width. Returns a height function."""
        p1, p2 = rnd.uniform(0, 6), rnd.uniform(0, 6)

        def height(x):
            return base + math.sin(x * 0.0051 + p1) * amp + math.sin(x * 0.0127 + p2) * amp * 0.45

        pts = [(-step, H)]
        x = -step
        while x <= W + step:
            pts.append((x, height(x) + (rnd.uniform(-rough, rough) if rough else 0)))
            x += step
        pts.append((x, H))
        pygame.draw.polygon(surf, col, pts)
        return height

    def _skyline(self, surf, rnd, base, color):
        """Hazy far city: blocks, domes, minarets and temple spires."""
        x = -30
        while x < W + 30:
            bw = rnd.randrange(34, 84)
            top = base - rnd.randrange(0, 46)
            pygame.draw.rect(surf, color, (x, top, bw, H - top))
            kind = rnd.random()
            cx = x + bw // 2
            if kind < 0.10:                                   # dome
                pygame.draw.circle(surf, color, (cx, top), bw // 3)
                pygame.draw.line(surf, color, (cx, top), (cx, top - bw // 3 - 14), 2)
            elif kind < 0.17:                                 # minaret
                pygame.draw.rect(surf, color, (cx - 5, top - 58, 10, 58))
                pygame.draw.circle(surf, color, (cx, top - 60), 9)
                pygame.draw.line(surf, color, (cx, top - 60), (cx, top - 78), 2)
            elif kind < 0.23:                                 # spire
                pygame.draw.polygon(surf, color, [(cx - 20, top), (cx - 8, top - 40), (cx, top - 62),
                                                  (cx + 8, top - 40), (cx + 20, top)])
            x += bw + rnd.randrange(0, 8)

    def _houses(self, surf, rnd, base, spread, colors, haze, night, detail):
        x = -rnd.randrange(20, 60)
        while x < W:
            bw = rnd.randrange(96, 186)
            top = base - rnd.randrange(0, spread)
            col = mix(rnd.choice(colors), SKY[self.theme][1], haze)
            if night:
                col = mix(col, (10, 10, 30), 0.66)
            dark = mix(col, (0, 0, 0), 0.3)
            pygame.draw.rect(surf, col, (x, top, bw, H - top))
            pygame.draw.rect(surf, mix(col, (255, 255, 255), 0.18), (x + bw - 14, top, 14, H - top))
            pygame.draw.rect(surf, dark, (x - 3, top, bw + 6, 9))
            for px in range(x, x + bw - 8, 18):               # parapet
                pygame.draw.rect(surf, dark, (px, top - 7, 9, 8))
            for row in range(2):
                wy = top + 24 + row * 44
                for wx in range(x + 14, x + bw - 30, 34):
                    lit = night and rnd.random() < 0.42
                    wcol = (255, 205, 90) if lit else mix(col, (0, 0, 0), 0.45)
                    pygame.draw.rect(surf, wcol, (wx, wy, 16, 22), border_top_left_radius=8, border_top_right_radius=8)
                    pygame.draw.rect(surf, dark, (wx - 2, wy + 22, 20, 3))
            if detail:
                pick = rnd.random()
                if pick < 0.28:                               # water tank on legs
                    tx = x + bw // 3
                    pygame.draw.rect(surf, mix((55, 55, 70), col, 0.2), (tx, top - 38, 34, 28), border_radius=8)
                    pygame.draw.line(surf, dark, (tx + 5, top - 10), (tx + 5, top), 3)
                    pygame.draw.line(surf, dark, (tx + 29, top - 10), (tx + 29, top), 3)
                elif pick < 0.48:                             # TV antenna
                    ax = x + bw // 2
                    pygame.draw.line(surf, dark, (ax, top), (ax, top - 46), 2)
                    for k in range(3):
                        pygame.draw.line(surf, dark, (ax - 14 + k * 3, top - 44 + k * 9),
                                         (ax + 14 - k * 3, top - 44 + k * 9), 2)
                elif pick < 0.66:                             # washing line
                    pygame.draw.line(surf, dark, (x + 10, top), (x + 10, top - 30), 2)
                    pygame.draw.line(surf, dark, (x + bw - 10, top), (x + bw - 10, top - 30), 2)
                    pygame.draw.line(surf, dark, (x + 10, top - 28), (x + bw - 10, top - 28), 1)
                    for lx in range(x + 18, x + bw - 30, 24):
                        pygame.draw.rect(surf, mix(rnd.choice(PALETTE[:8]), col, 0.35), (lx, top - 28, 16, 19))
            x += bw + rnd.randrange(2, 14)

    def _tree(self, surf, x, y, r, col):
        pygame.draw.rect(surf, (96, 68, 44), (x - max(2, r // 7), y - r // 2, max(4, r // 4), r))
        for dx, dy, k in ((-0.6, -0.7, 0.75), (0.6, -0.7, 0.75), (0.0, -1.25, 0.9), (0.0, -0.6, 1.0)):
            pygame.draw.circle(surf, col, (int(x + dx * r), int(y + dy * r)), int(r * k))
        pygame.draw.circle(surf, mix(col, (255, 255, 200), 0.18), (int(x - r * 0.25), int(y - r * 1.45)), int(r * 0.4))

    def _palm(self, surf, x, y, height, lean):
        tx, ty = x + lean, y - height
        pts = [(x + lean * (i / 8.0) ** 2, y - height * i / 8.0) for i in range(9)]
        pygame.draw.lines(surf, (122, 88, 55), False, pts, 9)
        for dx, dy in ((-70, 18), (-52, -22), (-8, -40), (44, -28), (72, 12), (30, 30)):
            mid = (tx + dx * 0.55, ty + dy * 0.55 - 12)
            pygame.draw.polygon(surf, (40, 128, 70), [(tx, ty), mid, (tx + dx, ty + dy), (mid[0], mid[1] + 16)])
        pygame.draw.circle(surf, (110, 75, 40), (int(tx - 5), int(ty + 8)), 7)
        pygame.draw.circle(surf, (110, 75, 40), (int(tx + 8), int(ty + 9)), 7)

    def _build_land(self, rnd):
        surf = pygame.Surface((W, H), pygame.SRCALPHA)
        th = self.theme
        horizon = SKY[th][1]
        if th in (0, 1, 2):
            colors = [(196, 112, 80), (225, 170, 110), (130, 150, 170), (205, 130, 130), (170, 160, 120)]
            if th == 1:
                colors = [(232, 150, 70), (240, 196, 90), (214, 100, 110), (90, 160, 160), (200, 130, 180)]
            night = th == 2
            far_col = mix((120, 100, 140), horizon, 0.55) if not night else (30, 26, 62)
            self._skyline(surf, rnd, 520, far_col)
            if th == 1:                                       # mustard fields behind the houses
                self._ridge(surf, rnd, 540, 14, (232, 200, 56), rough=3)
            self._houses(surf, rnd, 560, 62, colors, 0.36, night, False)
            self._houses(surf, rnd, 614, 48, colors, 0.0, night, True)
            if th == 0:                                       # a domed rooftop pavilion
                px = int(W * 0.17)
                pygame.draw.ellipse(surf, (240, 226, 206), (px - 46, 470, 92, 92))
                pygame.draw.rect(surf, (240, 226, 206), (px - 40, 516, 80, 100))
                for dx in (-28, -6, 16):
                    pygame.draw.rect(surf, (150, 100, 90), (px + dx, 534, 14, 36),
                                     border_top_left_radius=7, border_top_right_radius=7)
                pygame.draw.line(surf, (200, 150, 60), (px, 440), (px, 472), 4)
        elif th == 3:
            self._ridge(surf, rnd, 500, 46, mix((96, 128, 170), horizon, 0.45), rough=5)
            self._ridge(surf, rnd, 540, 34, mix((90, 150, 120), horizon, 0.25))
            mid = self._ridge(surf, rnd, 580, 26, (86, 158, 82))
            for x in range(20, W, 74):
                tx = x + rnd.randrange(-24, 25)
                self._tree(surf, tx, int(mid(tx)) + 6, rnd.randrange(11, 19), (48, 116, 62))
            near = self._ridge(surf, rnd, 628, 16, (58, 134, 60))
            hx = int(W * 0.68)                                # a small hut with a winding path
            hy = int(near(hx))
            pygame.draw.polygon(surf, (206, 178, 130), [(hx - 8, hy), (hx + 8, hy), (hx - 30, 660), (hx - 74, 660)])
            pygame.draw.rect(surf, (236, 214, 170), (hx - 30, hy - 36, 60, 38))
            pygame.draw.polygon(surf, (178, 76, 56), [(hx - 40, hy - 34), (hx, hy - 66), (hx + 40, hy - 34)])
            pygame.draw.rect(surf, (110, 74, 48), (hx - 8, hy - 20, 16, 22))
            for fx in (0.04, 0.31, 0.57, 0.86, 0.97):
                x = int(W * fx) + rnd.randrange(-20, 21)
                self._tree(surf, x, int(near(x)) + 10, rnd.randrange(22, 30), (36, 104, 54))
            for _ in range(W // 9):
                x = rnd.randrange(W)
                y = rnd.randrange(int(near(x)) + 4, 660)
                pygame.draw.circle(surf, rnd.choice(((255, 240, 120), (255, 150, 180), (250, 250, 250))), (x, y), 2)
        else:
            self._ridge_headland(surf, rnd, horizon)
            for y in range(500, H, 4):
                pygame.draw.rect(surf, mix(mix((40, 140, 190), horizon, 0.45), (16, 82, 140), min(1.0, (y - 500) / 120.0)),
                                 (0, y, W, 4))
            for fx in (0.36, 0.60):                           # boats on the horizon
                bx = int(W * fx)
                pygame.draw.polygon(surf, (96, 60, 52), [(bx - 26, 512), (bx + 26, 512), (bx + 16, 523), (bx - 16, 523)])
                pygame.draw.polygon(surf, (250, 244, 232), [(bx, 470), (bx, 509), (bx + 24, 509)])
                pygame.draw.polygon(surf, (235, 120, 90), [(bx - 3, 482), (bx - 3, 509), (bx - 20, 509)])
            lx = W - 150                                      # lighthouse on its rock
            pygame.draw.ellipse(surf, (84, 86, 98), (lx - 90, 520, 180, 70))
            pygame.draw.polygon(surf, (240, 238, 232), [(lx - 24, 540), (lx - 13, 414), (lx + 13, 414), (lx + 24, 540)])
            for y in (440, 492):
                pygame.draw.rect(surf, (214, 62, 60), (lx - 19, y, 38, 20))
            pygame.draw.rect(surf, (255, 226, 120), (lx - 12, 396, 24, 18))
            pygame.draw.polygon(surf, (214, 62, 60), [(lx - 18, 396), (lx, 378), (lx + 18, 396)])
            self._ridge(surf, rnd, 614, 9, (233, 205, 148))
            for fx, h, lean in ((0.035, 150, 30), (0.09, 108, -18), (0.80, 126, -26)):
                self._palm(surf, int(W * fx), 640, h, lean)
        # the terrace the flyers stand on
        floor = (60, 45, 70) if th == 2 else (150, 110, 80) if th == 4 else (178, 98, 72)
        pygame.draw.rect(surf, floor, (0, 658, W, 62))
        pygame.draw.rect(surf, mix(floor, (255, 255, 255), 0.25), (0, 652, W, 9))
        for i in range(0, W + 64, 64):
            pygame.draw.line(surf, mix(floor, (0, 0, 0), 0.2), (i, 662), (i - 30, H), 2)
        return surf.convert_alpha()

    def _ridge_headland(self, surf, rnd, horizon):
        """Far coast on both sides of an open sea horizon."""
        for x0, x1, peak, haze in ((-60, W * 0.30, 452, 0.5), (-40, W * 0.16, 470, 0.25),
                                   (W * 0.66, W + 60, 462, 0.5)):
            pts = [(x0, 504)]
            for i in range(1, 12):
                k = i / 12.0
                pts.append((x0 + (x1 - x0) * k, 504 - (504 - peak) * math.sin(math.pi * k) + rnd.uniform(-5, 5)))
            pts.append((x1, 504))
            pygame.draw.polygon(surf, mix((70, 96, 100), horizon, haze), pts)

    # ----- animation -----
    def update(self, dt, wind):
        self.t += dt
        for c in self.clouds:
            c[0] += (wind * 0.12 + 7) * (1.0 if c[2] else 0.5) * dt
            if c[0] > W + 40:
                c[0] = -260
            elif c[0] < -270:
                c[0] = W + 30
        for b in self.birds:
            b[0] = (b[0] + b[2] * dt) % (W + 120)

    def draw(self, surf, wind=0.0):
        surf.blit(self.static, (0, 0))
        t = self.t
        th = self.theme
        if th == 2:
            for x, y, ph in self.stars:
                v = int(150 + 100 * math.sin(t * 2 + ph))
                pygame.draw.rect(surf, (v, v, v), (x, y, 2, 2))
        for x, y, depth in self.clouds:
            surf.blit(self.cloud_art[depth], (int(x), int(y)))
        for x, y, col, ph in self.far:
            kx, ky = x + math.sin(t * 0.7 + ph) * 26 + wind * 0.3, y + math.sin(t * 1.3 + ph) * 12
            pygame.draw.line(surf, (215, 215, 225), (x - 40, 600), (kx, ky), 1)
            pygame.draw.polygon(surf, col, [(kx, ky - 11), (kx + 9, ky), (kx, ky + 11), (kx - 9, ky)])
        if th != 2:
            for x, y, _, ph, size in self.birds:
                flap = math.sin(t * 7 + ph) * size * 0.6
                xx, yy = x - 60, y + math.sin(t + ph) * 8
                pygame.draw.lines(surf, (45, 45, 62), False, [(xx - size, yy - flap), (xx, yy), (xx + size, yy - flap)], 2)
        surf.blit(self.land, (0, self.LAND_Y), (0, self.LAND_Y, W, H - self.LAND_Y))
        sway = math.sin(t * 2.5) * 3 + wind * 0.08
        if th in (0, 1):
            for i in range(0, W // 26 // 2 + 2):
                x = i * 52
                y = 668 + math.sin(math.pi * (i % 8) / 8.0) * 9
                pygame.draw.polygon(surf, PALETTE[i % 8], [(x, y), (x + 26, y), (x + 13 + sway, y + 17)])
            if th == 1:                                       # marigold garland along the parapet
                for x in range(6, W, 22):
                    y = 650 + math.sin(math.pi * ((x % 176) / 176.0)) * 8
                    pygame.draw.circle(surf, (255, 150 + (x // 22 % 2) * 60, 20), (x, int(y)), 6)
        elif th == 2:
            for i in range(W // 108 + 1):
                x = 50 + i * 108
                pygame.draw.circle(surf, (255, 190, 70), (int(x + sway), 678), 7)
                pygame.draw.circle(surf, (255, 240, 170), (int(x + sway), 677), 3)
            for i in range(5):                                # drifting sky lanterns
                x = (W * (i + 0.5) / 5.0 + math.sin(t * 0.3 + i) * 60) % W
                y = 500 - (t * (9 + i * 2) + i * 97) % 440
                pygame.draw.circle(surf, (190, 100, 50), (int(x), int(y)), 9)
                pygame.draw.circle(surf, (255, 200, 90), (int(x), int(y) + 1), 6)
        elif th == 4:
            for x, y, sp in self.waves:
                xx = (x + t * sp) % (W + 60) - 40
                pygame.draw.arc(surf, (186, 228, 244), (int(xx), y, 34, 12), 0.3, 2.8, 2)
        # slow daylight breathing
        warm = int(10 + 10 * math.sin(t * 0.08))
        self.tint.fill((255, 150, 80, warm) if th != 2 else (90, 90, 190, warm))
        surf.blit(self.tint, (0, 380))

# ---------------------------------------------------------------------------
# WIND, KITE PHYSICS
# ---------------------------------------------------------------------------
class Wind:
    def __init__(self, rnd=None):
        self.rnd = rnd or random.Random()
        self.base = self.rnd.choice((-1, 1)) * self.rnd.uniform(35, 70)
        self.target = self.base
        self.gust = 0.0
        self.gust_left = 0.0
        self.next_change = self.rnd.uniform(6, 11)
        self.boost = 1.0
        self.x = self.base
        self.t = 0.0

    def step(self, dt):
        self.t += dt
        self.next_change -= dt
        if self.next_change <= 0:
            self.next_change = self.rnd.uniform(7, 13)
            self.target = self.rnd.choice((-1, 1)) * self.rnd.uniform(25, 85)
        self.base += clamp(self.target - self.base, -18 * dt, 18 * dt)
        if self.gust_left > 0:
            self.gust_left -= dt
        elif self.rnd.random() < dt * 0.16:
            self.gust_left = self.rnd.uniform(0.7, 1.6)
            self.gust = self.rnd.uniform(25, 65) * (1 if self.base >= 0 else -1)
        extra = self.gust if self.gust_left > 0 else 0.0
        self.x = (self.base + extra + math.sin(self.t * 1.7) * 7) * self.boost


def manjha_stats(m):
    """Abstract game statistics. 5 is neutral on every slider; each one has a trade-off."""
    ln, th, st, sh = (m["length"] - 5, m["thickness"] - 5, m["strength"] - 5, m["sharpness"] - 5)
    return {
        "max_len": 640.0 + 34.0 * ln,
        "response": clamp(1.0 - 0.025 * ln, 0.7, 1.3),
        "speed": clamp(1.0 - 0.028 * th, 0.7, 1.3),
        "spin": clamp(1.0 - 0.030 * st, 0.7, 1.3),
        "tough": clamp((1 + 0.08 * th) * (1 + 0.06 * st) * (1 - 0.055 * sh), 0.45, 1.9),
        "attack": clamp(1.0 + 0.085 * sh, 0.6, 1.5),
    }


class Kite:
    def __init__(self, name, anchor, profile, human=None, rnd=None):
        self.name = name
        self.human = human                    # human slot index, or None for a bot
        self.style = dict(profile["kite"])
        self.char = dict(profile["char"])
        self.line_color = PALETTE[profile["manjha"]["color"]]
        self.thickness = profile["manjha"]["thickness"]
        self.stats = manjha_stats(profile["manjha"])
        _, spd, spn, tough = SHAPES[self.style["shape"]]
        self.speed = spd * self.stats["speed"]
        self.spin = spn * self.stats["spin"]
        self.tough = tough * self.stats["tough"]
        self.rnd = rnd or random.Random()
        self.anchor = (float(anchor[0]), float(anchor[1]))
        self.hand = (self.anchor[0] + 28, self.anchor[1] - 76)
        self.sprite = None
        self.shadow = None
        self.wins = 0
        self.reset()

    def max_len(self):
        return self.stats["max_len"] * max(1.0, W / float(BASE_W))   # reach grows with wider screens

    def bounds(self):
        side = safe_x() + 24
        return side, W - side

    def move_anchor(self, anchor, ratio):
        """Keep the kite in play when the screen width changes."""
        shift = self.x * ratio - self.x
        self.anchor = (float(anchor[0]), float(anchor[1]))
        self.hand = (self.anchor[0] + 28, self.anchor[1] - 76)
        self.x += shift
        self.tail = [(x + shift, y) for x, y in self.tail]
        self.length = max(190.0, math.hypot(self.x - self.hand[0], self.y - self.hand[1]))
        if self.alive:
            self._build_rope(0.0)

    def reset(self):
        self.x = clamp(self.anchor[0] + self.rnd.uniform(-60, 60), safe_x() + 40, W - safe_x() - 40)
        self.y = self.rnd.uniform(270, 340)
        self.vx = self.vy = 0.0
        self.angle = self.rnd.uniform(-0.5, 0.5)
        self.ang_vel = 0.0
        self.spin_dir = self.rnd.choice((-1, 1))
        self.length = math.hypot(self.x - self.hand[0], self.y - self.hand[1])
        self.target = 0.0                     # +1 khench ... -1 dheel
        self.ctrl = 0.0
        self.tension = 0.5
        self.health = 100.0
        self.alive = True
        self.strike = self.strike_cd = 0.0
        self.guard = self.guard_cd = 0.0
        self.thumka_cd = 0.0
        self.contact = False
        self.fall_t = 0.0
        self.reel = 0.0
        self.tail = [(self.x, self.y + 30 + i * 7) for i in range(11)]
        self.rope = []
        self._build_rope(0.0)

    def set_control(self, value):
        self.target = clamp(value, -1.0, 1.0)

    def thumka(self, dx=0.0, dy=0.0):
        """A short jerk: nudges the nose toward screen left/right and gives a small dart."""
        if not self.alive or self.thumka_cd > 0:
            return False
        self.thumka_cd = 0.22
        turn = self.spin_dir * 0.6
        if abs(dx) > 0.35 * math.hypot(dx, dy) and dx != 0:
            side = 1 if dx > 0 else -1
            turn = clamp(wrap_angle(side * math.pi / 2 - self.angle), -0.6, 0.6)
            if abs(turn) > 0.05:                     # keep spinning the way the nose was nudged
                self.spin_dir = 1 if turn > 0 else -1
        self.angle = wrap_angle(self.angle + turn)
        self.vx += math.sin(self.angle) * 110 * self.speed
        self.vy -= math.cos(self.angle) * 110 * self.speed
        if self.contact:
            self.try_strike()
        return True

    def try_strike(self):
        if self.strike_cd <= 0:
            self.strike, self.strike_cd = 0.45, 1.6
            return True
        return False

    def try_guard(self):
        if self.guard_cd <= 0:
            self.guard, self.guard_cd = 0.55, 1.8
            return True
        return False

    def step(self, dt, wind):
        self.strike = max(0.0, self.strike - dt)
        self.strike_cd = max(0.0, self.strike_cd - dt)
        self.guard = max(0.0, self.guard - dt)
        self.guard_cd = max(0.0, self.guard_cd - dt)
        self.thumka_cd = max(0.0, self.thumka_cd - dt)
        if not self.alive:
            self._fall(dt, wind)
            return []
        events = []
        before = self.ctrl
        self.ctrl += (self.target - self.ctrl) * min(1.0, dt * 18 * self.stats["response"])
        pull, dheel = max(0.0, self.ctrl), max(0.0, -self.ctrl)
        if before <= 0.45 < self.ctrl:
            events.append("pull")
            if self.contact and self.try_strike():
                events.append("strike")
        if before >= -0.45 > self.ctrl:
            events.append("release")
            if self.contact and self.try_guard():
                events.append("guard")

        # rotation: locked while pulling, free spin when the string is slack
        pulling = pull > PULL_MIN
        if pulling:
            self.ang_vel *= max(0.0, 1.0 - 40 * dt)
        else:
            want = self.spin_dir * (1.55 + 2.0 * dheel) * self.spin
            self.ang_vel += (want - self.ang_vel) * min(1.0, 6 * dt)
        self.angle = wrap_angle(self.angle + self.ang_vel * dt)
        nx, ny = math.sin(self.angle), -math.cos(self.angle)

        if pulling:
            # The kite flies exactly where its nose points. Wind only changes how fast,
            # so neither lift nor gusts can cancel a dive. Old sideways momentum bleeds off.
            gust = clamp(wind * nx / 600.0, -0.12, 0.18)
            power = (150 + 210 * pull) * self.speed * (1.0 + gust)
            along = self.vx * nx + self.vy * ny
            side = self.vy * nx - self.vx * ny
            along += (power - along) * min(1.0, 7.0 * self.stats["response"] * dt)
            side *= max(0.0, 1.0 - 10.0 * dt)
            self.vx = nx * along - ny * side
            self.vy = ny * along + nx * side
        else:
            # slack: drift downwind; gravity against a little lift; drag
            if dheel > PULL_MIN:
                tx, ty, rate = wind * (0.9 + 0.6 * dheel), 30 + 55 * dheel, 2.6
            else:
                tx, ty, rate = nx * 34 + wind * 0.55, ny * 34 - 6, 3.2
            lift = 55.0 * clamp(abs(wind) / 60.0 - dheel * 0.7, 0.0, 1.2)
            self.vx += (tx - self.vx) * min(1.0, rate * dt)
            self.vy += (ty - self.vy) * min(1.0, rate * dt) + (48.0 - lift) * dt
            drag = 1.0 / (1.0 + 0.3 * dt)
            self.vx *= drag
            self.vy *= drag

        # soft edges: speed fades out near the floor, sky top and sides. The nose is never turned.
        left, right = self.bounds()
        self.vx = clamp(self.vx, -max(0.0, self.x - left) * 7.0, max(0.0, right - self.x) * 7.0)
        self.vy = clamp(self.vy, -max(0.0, self.y - KITE_CEIL) * 7.0, max(0.0, KITE_FLOOR - self.y) * 7.0)
        self.x += self.vx * dt
        self.y += self.vy * dt

        # string length and tension
        hx, hy = self.hand
        dx, dy = self.x - hx, self.y - hy
        dist = math.hypot(dx, dy) or 0.001
        max_len = self.max_len()
        if pulling:                                  # line stays taut and follows the kite
            self.length = clamp(dist, 190.0, max_len)
            self.reel -= dt * 14 * pull
        elif dheel > PULL_MIN:
            self.length = clamp(self.length + 250 * dheel * dt, 190.0, max_len)
            self.reel += dt * 14 * dheel
        elif dist < self.length:
            self.length = max(dist, self.length - 45 * dt)
        if dist >= self.length - 0.5:
            if dist > self.length:
                ux, uy = dx / dist, dy / dist
                self.x, self.y = hx + ux * self.length, hy + uy * self.length
                outward = self.vx * ux + self.vy * uy
                if outward > 0:
                    self.vx -= ux * outward
                    self.vy -= uy * outward
            self.tension = 0.6 + 0.4 * pull - 0.5 * dheel
        else:
            self.tension = max(0.0, 0.35 + 0.65 * pull - 0.35 * dheel)

        self.x = clamp(self.x, left, right)          # safety net only
        self.y = clamp(self.y, KITE_CEIL, KITE_FLOOR)
        self._update_tail(dt, wind)
        self._build_rope(wind)
        return events

    def _build_rope(self, wind):
        hx, hy = self.hand
        bx, by = self.x, self.y
        dist = math.hypot(bx - hx, by - hy)
        dheel = max(0.0, -self.ctrl)
        sag = 14 + max(0.0, self.length - dist) * 0.55 + dheel * 75 + (1 - clamp(self.tension, 0, 1)) * 22
        cx = (hx + bx) / 2 + wind * (0.25 + dheel * 0.5)
        cy = (hy + by) / 2 + sag
        rope = []
        for i in range(17):
            t = i / 16.0
            u = 1 - t
            rope.append((u * u * hx + 2 * u * t * cx + t * t * bx, u * u * hy + 2 * u * t * cy + t * t * by))
        self.rope = rope

    def _update_tail(self, dt, wind):
        px = self.x - math.sin(self.angle) * 26
        py = self.y + math.cos(self.angle) * 26
        pts = [(px, py)]
        for x, y in self.tail[1:]:
            x += wind * 0.6 * dt
            y += 70 * dt
            dx, dy = x - px, y - py
            d = math.hypot(dx, dy) or 0.001
            px, py = px + dx / d * 7.0, py + dy / d * 7.0
            pts.append((px, py))
        self.tail = pts

    def cut(self):
        if self.alive:
            self.alive = False
            self.health = 0.0
            self.contact = False
            self.target = self.ctrl = 0.0
            self.fall_t = 0.0

    def _fall(self, dt, wind):
        if self.y > H + 80:
            return
        self.fall_t += dt
        self.x += (wind * 0.8 + math.sin(self.fall_t * 4) * 90) * dt
        self.y += (55 + min(self.fall_t, 3) * 30) * dt
        self.angle = math.sin(self.fall_t * 3.2) * 1.4 + self.fall_t * 0.5
        self._update_tail(dt, wind)
        # loose line dangling below the cut kite
        self.rope = [(self.x - wind * 0.02 * i + math.sin(self.fall_t * 3 + i * 0.5) * 5, self.y + i * 9) for i in range(17)]


# ---------------------------------------------------------------------------
# PENCH (string contact)
# ---------------------------------------------------------------------------
def seg_hit(p1, p2, p3, p4):
    d1x, d1y = p2[0] - p1[0], p2[1] - p1[1]
    d2x, d2y = p4[0] - p3[0], p4[1] - p3[1]
    den = d1x * d2y - d1y * d2x
    if abs(den) < 1e-9:
        return None
    ex, ey = p3[0] - p1[0], p3[1] - p1[1]
    t = (ex * d2y - ey * d2x) / den
    u = (ex * d1y - ey * d1x) / den
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return (p1[0] + d1x * t, p1[1] + d1y * t)
    return None


def rope_hit(a, b):
    if not a or not b:
        return None
    bxs = [p[0] for p in b]
    bys = [p[1] for p in b]
    lo_x, hi_x, lo_y, hi_y = min(bxs), max(bxs), min(bys), max(bys)
    for i in range(len(a) - 1):
        p1, p2 = a[i], a[i + 1]
        if (max(p1[0], p2[0]) < lo_x or min(p1[0], p2[0]) > hi_x
                or max(p1[1], p2[1]) < lo_y or min(p1[1], p2[1]) > hi_y):
            continue
        for j in range(len(b) - 1):
            point = seg_hit(p1, p2, b[j], b[j + 1])
            if point is not None and point[1] < ANCHOR_Y - 100:   # hands never count
                return point
    return None


def cutting_power(kite):
    motion = 0.45 + 0.75 * abs(kite.ctrl) + min(0.45, math.hypot(kite.vx, kite.vy) / 550.0)
    return kite.stats["attack"] * motion * (1.9 if kite.strike > 0 else 1.0)


def pench_damage(attacker, defender, dt, sudden=1.0):
    dmg = 10.5 * cutting_power(attacker) / max(0.2, defender.tough) * sudden * dt
    if defender.guard > 0:
        dmg *= 0.45
    return dmg


# ---------------------------------------------------------------------------
# AI
# ---------------------------------------------------------------------------
class Bot:
    SKILL = [  # reaction, aim tolerance, aim noise, strike chance, guard chance, thumka chance
        (0.75, 0.55, 0.45, 0.15, 0.08, 0.05),
        (0.42, 0.40, 0.22, 0.45, 0.30, 0.25),
        (0.22, 0.28, 0.08, 0.80, 0.65, 0.55)]

    def __init__(self, kite, difficulty, persona, rnd=None):
        self.kite = kite
        self.react, self.tol, self.noise, self.p_strike, self.p_guard, self.p_thumka = self.SKILL[difficulty]
        self.persona = persona
        self.rnd = rnd or random.Random()
        self.target = None
        self.think = self.rnd.uniform(0.2, 1.0)
        self.hold = 0.0
        self.hold_value = 0.0
        self.error = 0.0
        if persona == "Trickster":
            self.p_thumka = min(0.9, self.p_thumka * 1.8)
        elif persona == "Cautious":
            self.p_guard = min(0.9, self.p_guard * 1.5)
        elif persona == "Rusher":
            self.p_strike = min(0.95, self.p_strike * 1.3)

    def _choose(self, others):
        k = self.kite
        if self.persona == "Hunter":
            return min(others, key=lambda o: o.health + self.rnd.random() * 20)
        if self.persona == "Patient":
            humans = [o for o in others if o.human is not None]
            if humans:
                return self.rnd.choice(humans)
        return min(others, key=lambda o: math.hypot(o.x - k.x, o.y - k.y) + self.rnd.random() * 150)

    def _blocked(self, nx, ny):
        """True if pulling now would drive the kite into the floor, sky top or a side."""
        k = self.kite
        left, right = k.bounds()
        ex, ey = k.x + nx * 85, k.y + ny * 85
        return ((ny > 0.2 and ey > KITE_FLOOR - 25) or (ny < -0.2 and ey < KITE_CEIL + 25)
                or (nx < -0.2 and ex < left + 10) or (nx > 0.2 and ex > right - 10))

    def _nudge(self, desired, chance, dt):
        """Thumka if that brings the nose clearly closer to the wanted heading."""
        k = self.kite
        diff = abs(wrap_angle(desired - k.angle))
        if diff < 0.7 or self.rnd.random() >= chance * dt * 6:
            return
        for side in (1, -1):
            turn = clamp(wrap_angle(side * math.pi / 2 - k.angle), -0.6, 0.6)
            if abs(wrap_angle(desired - k.angle - turn)) < diff - 0.3:
                k.thumka(side, 0.0)
                return

    def update(self, dt, others, wind):
        k = self.kite
        if not k.alive:
            return
        others = [o for o in others if o.alive and o is not k]
        if not others:
            k.set_control(0.0)
            return
        self.think -= dt
        self.hold -= dt
        if self.think <= 0 or self.target is None or not self.target.alive:
            self.think = self.react * self.rnd.uniform(0.8, 1.5)
            self.target = self._choose(others)
            self.error = self.rnd.gauss(0, self.noise)
            if k.contact:
                losing = k.health < self.target.health
                if losing and self.rnd.random() < self.p_guard:
                    self.hold, self.hold_value = 0.45, -1.0
                elif self.rnd.random() < self.p_strike:
                    k.set_control(0.0)
                    k.ctrl = min(k.ctrl, 0.0)
                    self.hold, self.hold_value = 0.55, 1.0
        nx, ny = math.sin(k.angle), -math.cos(k.angle)
        if self.hold > 0 and self.hold_value > 0 and self._blocked(nx, ny):
            self.hold = 0.0                          # break off the dive before hitting an edge
        climbing = self.hold > 0 and self.hold_value > 0 and ny < -0.3
        if k.y > 400 and not climbing:               # low: climbing out comes before fighting
            self.hold = 0.0
            if ny < -0.6 and not self._blocked(nx, ny):
                self.hold, self.hold_value = self.rnd.uniform(0.4, 0.65), 0.85
                k.set_control(self.hold_value)
            else:
                self._nudge(0.0, max(0.25, self.p_thumka), dt)
                k.set_control(-0.45)
            return
        if self.hold > 0:
            k.set_control(self.hold_value)
            return
        if k.contact:                                # stay locked in the pench and fight it out
            k.set_control(0.0)
            return
        t = self.target
        aim = t.rope[11] if len(t.rope) > 11 else (t.x, t.y)
        ax, ay = aim[0] - wind * 0.3, aim[1]
        if self.persona == "Cautious":
            ay -= 45
        ax += clamp(t.anchor[0] - k.anchor[0], -260, 260) * 0.45   # go past the string so lines cross
        ay = clamp(ay, 130, 410)
        desired = math.atan2(ax - k.x, -(ay - k.y)) + self.error
        diff = wrap_angle(desired - k.angle)
        if abs(diff) < self.tol and not self._blocked(nx, ny):
            reach = math.hypot(ax - k.x, ay - k.y)
            self.hold = clamp(reach / 320.0, 0.15, 0.8) * self.rnd.uniform(0.8, 1.25)
            self.hold_value = 0.9 if self.persona == "Rusher" else 0.7
            k.set_control(self.hold_value)
            return
        self._nudge(desired, self.p_thumka, dt)
        remaining = (diff * k.spin_dir) % (2 * math.pi)
        if remaining > 1.6 and self.persona != "Patient":
            k.set_control(-0.35)
        else:
            k.set_control(0.0)


# ---------------------------------------------------------------------------
# MATCH
# ---------------------------------------------------------------------------
def stick_radius(humans):
    return 72 if humans <= 2 else 66 if humans == 3 else 62


def stick_center(player, humans):
    """Bottom-left corner of that player's zone."""
    radius = stick_radius(humans)
    zone = W / float(max(1, humans))
    margin = safe_x() if player == 0 else 14
    return (int(zone * player + margin + radius), H - radius - 22)


def anchor_positions(humans, bots):
    """Flyers stand clear of the joysticks. Humans keep to their own zone."""
    if humans == 1:
        lo = stick_center(0, 1)[0] + stick_radius(1) + 50
        hi = W - safe_x() - 50
        side = [lo + 60, hi - 60, W / 2.0 + 200, W / 2.0 - 200, hi - 220]
        return [W / 2.0], side[:bots]
    zone = W / float(humans)
    spots, extra = [], [[] for _ in range(humans)]
    for i in range(humans):
        lo = stick_center(i, humans)[0] + stick_radius(humans) + 48
        hi = zone * (i + 1) - (safe_x() if i == humans - 1 else 0) - 42
        here = len(range(i, bots, humans))           # bots sharing this zone
        if here:
            step = (hi - lo) / float(here)
            spots.append(lo)
            extra[i] = [lo + step * (j + 1) for j in range(here)]
        else:
            spots.append((lo + hi) / 2.0)
    gaps = [extra[j % humans][j // humans] for j in range(bots)]
    return spots, gaps


class Match:
    def __init__(self, data, seed=None, demo_bots=0):
        self.rnd = random.Random(seed)
        self.data = data
        solo = data["mode"] == "solo"
        humans = 0 if demo_bots else (1 if solo else data["friends"])
        bots = demo_bots or (data["solo_bots"] if solo else data["friend_bots"])
        difficulty = data["difficulty"]
        names = display_names(data, humans)
        spots, bot_spots = self._spots(humans, bots)
        self.width = W
        self.kites, self.bots = [], []
        for i in range(humans):
            self.kites.append(Kite(names[i], (spots[i], ANCHOR_Y), data["profiles"][i], i, self.rnd))
        pool = [n for n in BOT_NAMES if n not in names]
        self.rnd.shuffle(pool)
        personas = PERSONAS[:]
        self.rnd.shuffle(personas)
        for j in range(bots):
            prof = default_profile(j)
            prof["kite"] = {"shape": self.rnd.randrange(5), "c1": self.rnd.randrange(10),
                            "c2": self.rnd.randrange(10), "pattern": self.rnd.randrange(1, 7),
                            "tail": self.rnd.randrange(5), "deco": self.rnd.randrange(5)}
            if prof["kite"]["c1"] == prof["kite"]["c2"]:
                prof["kite"]["c2"] = (prof["kite"]["c2"] + 3) % 10
            prof["char"] = {"face": self.rnd.randrange(4), "skin": self.rnd.randrange(4), "hair": self.rnd.randrange(4),
                            "head": self.rnd.randrange(5), "cloth": self.rnd.randrange(4), "color": self.rnd.randrange(8)}
            prof["manjha"]["color"] = self.rnd.randrange(10)
            kite = Kite(pool[j], (bot_spots[j], ANCHOR_Y), prof, None, self.rnd)
            self.kites.append(kite)
            self.bots.append(Bot(kite, difficulty, personas[j % len(personas)], self.rnd))
        self.humans = humans
        self.wind = Wind(self.rnd)
        self.round = 0
        self.sparks = []
        self.messages = []
        self.sounds = []          # (name, volume, gap) consumed by the screen
        self.buzz = 0
        self.champion = None
        self.new_round()

    @staticmethod
    def _spots(humans, bots):
        if humans:
            return anchor_positions(humans, bots)
        return [], [W * (i + 0.5) / bots for i in range(bots)]

    def relayout(self):
        """Move every flyer after the screen width changed."""
        if self.width == W:
            return
        ratio = W / float(self.width)
        self.width = W
        spots, bot_spots = self._spots(self.humans, len(self.bots))
        for kite, x in zip(self.kites, list(spots) + list(bot_spots)):
            kite.move_anchor((x, ANCHOR_Y), ratio)
        self.sparks, self.contacts = [], []

    def new_round(self):
        self.round += 1
        self.time = 0.0
        self.intro = 2.0
        self.over = None          # None, or the winning Kite, or "draw"
        self.end_delay = 2.0
        self.ready = False        # round summary can be shown
        self.sparks, self.messages = [], []
        self.contacts = []
        self.wind.boost = 1.0
        for k in self.kites:
            k.reset()
        for b in self.bots:
            b.target, b.hold, b.think = None, 0.0, self.rnd.uniform(0.2, 1.0)

    def restart(self):
        for k in self.kites:
            k.wins = 0
        self.round = 0
        self.champion = None
        self.new_round()

    def sudden_death(self):
        return self.time > 55.0

    def say(self, msg, pos, color=(255, 235, 120), life=1.0):
        self.messages.append([msg, pos[0], pos[1], color, life])

    def step(self, dt):
        self.wind.step(dt)
        for s in self.sparks:
            s[0] += s[2] * dt
            s[1] += s[3] * dt
            s[3] += 260 * dt
            s[4] -= dt
        self.sparks = [s for s in self.sparks if s[4] > 0]
        for m in self.messages:
            m[2] -= 28 * dt
            m[4] -= dt
        self.messages = [m for m in self.messages if m[4] > 0]
        if self.intro > 0:
            self.intro -= dt
            return
        if self.over is None:
            self.time += dt
        sudden = 1.0
        if self.sudden_death():
            sudden = 2.2
            self.wind.boost = 1.35
        for b in self.bots:
            b.update(dt, self.kites, self.wind.x)
        for k in self.kites:
            events = k.step(dt, self.wind.x)
            for ev in events:
                if ev == "strike":
                    self.say("JHATKA!", (k.x, k.y - 40))
                elif ev == "guard":
                    self.say("BACHAAV!", (k.x, k.y - 40), (150, 230, 255))
                elif k.human is not None:
                    self.sounds.append((ev, 0.7, 0.12))
                    self.sounds.append(("reel", 0.4, 0.2))
            if k.alive and self.sudden_death():        # pull idle kites together
                k.x += clamp(W / 2.0 - k.x, -1, 1) * 16 * dt
                k.y += clamp(270 - k.y, -1, 1) * 10 * dt
        for k in self.kites:
            k.contact = False
        self.contacts = []
        if self.over is None and self.time > 1.5:
            self._fight(dt, sudden)
        self._check_round(dt)

    def _fight(self, dt, sudden):
        alive = [k for k in self.kites if k.alive]
        damage = {}
        source = {}
        for i in range(len(alive)):
            for j in range(i + 1, len(alive)):
                a, b = alive[i], alive[j]
                point = rope_hit(a.rope, b.rope)
                if point is None:
                    continue
                a.contact = b.contact = True
                self.contacts.append(point)
                damage[b] = damage.get(b, 0.0) + pench_damage(a, b, dt, sudden)
                damage[a] = damage.get(a, 0.0) + pench_damage(b, a, dt, sudden)
                source[b], source[a] = a, b
                self.sounds.append(("pench", 0.5, 0.09))
                if a.human is not None or b.human is not None:
                    self.buzz = max(self.buzz, 12)
                if self.rnd.random() < dt * 40:
                    self.sparks.append([point[0], point[1], self.rnd.uniform(-130, 130),
                                        self.rnd.uniform(-170, 60), self.rnd.uniform(0.2, 0.55)])
        if self.time > 85.0:                          # guaranteed end of a stalled round
            for k in alive:
                damage[k] = damage.get(k, 0.0) + 5.0 * dt
        dead = []
        for k, dmg in damage.items():
            k.health -= dmg
            if k.health <= 0:
                dead.append(k)
        for k in dead:
            k.cut()
            cutter = source.get(k)
            label = "%s CUT %s!  BO KATA!" % (cutter.name, k.name) if cutter else "%s's string broke!" % k.name
            self.say(label, (W / 2, 250), (255, 255, 255), 2.4)
            self.sounds.append(("cut", 0.9, 0.0))
            self.buzz = max(self.buzz, 180 if k.human is not None else 70)
            for _ in range(24):
                self.sparks.append([k.x, k.y, self.rnd.uniform(-220, 220), self.rnd.uniform(-240, 100), self.rnd.uniform(0.3, 0.9)])

    def _check_round(self, dt):
        alive = [k for k in self.kites if k.alive]
        if self.over is None:
            if len(alive) <= 1:
                self.over = alive[0] if alive else "draw"
                if alive:
                    alive[0].wins += 1
                    if alive[0].wins >= ROUNDS_TO_WIN:
                        self.champion = alive[0]
                self.sounds.append(("win", 0.8, 0.5))
        elif not self.ready:
            self.end_delay -= dt
            if self.end_delay <= 0:
                self.ready = True

    def humans_alive(self):
        return any(k.alive for k in self.kites if k.human is not None)

# ---------------------------------------------------------------------------
# UI WIDGETS
# ---------------------------------------------------------------------------
class Button:
    def __init__(self, rect, label, action, color=(214, 69, 65), selected=False, size=34, painter=None):
        self.rect = pygame.Rect(rect)
        self.label, self.action, self.color = label, action, color
        self.selected, self.size, self.painter = selected, size, painter
        self.held = False

    def draw(self, surf):
        r = self.rect.move(0, 3) if self.held else self.rect
        pygame.draw.rect(surf, (25, 18, 35), self.rect.move(0, 5), border_radius=14)
        col = mix(self.color, (255, 255, 255), 0.18) if self.held or self.selected else self.color
        pygame.draw.rect(surf, col, r, border_radius=14)
        pygame.draw.rect(surf, (255, 230, 90) if self.selected else (255, 245, 225), r,
                         4 if self.selected else 2, border_radius=14)
        if self.painter:
            self.painter(surf, r)
        if self.label:
            text(surf, self.label, self.size, (255, 255, 255), r.center)


class Slider:
    def __init__(self, rect, label, value, lo, hi, on_change):
        self.rect = pygame.Rect(rect)
        self.label, self.value, self.lo, self.hi, self.on_change = label, value, lo, hi, on_change
        self.held = False

    def set_from_x(self, x):
        t = clamp((x - self.rect.x - 190) / float(self.rect.w - 260), 0.0, 1.0)
        value = int(round(self.lo + t * (self.hi - self.lo)))
        if value != self.value:
            self.value = value
            self.on_change(value)

    def draw(self, surf):
        r = self.rect
        panel(surf, r)
        text(surf, self.label, 32, (255, 255, 255), (r.x + 18, r.centery), "midleft")
        x0, x1 = r.x + 190, r.right - 70
        pygame.draw.line(surf, (110, 105, 140), (x0, r.centery), (x1, r.centery), 10)
        kx = x0 + (x1 - x0) * (self.value - self.lo) / float(max(1, self.hi - self.lo))
        pygame.draw.line(surf, (255, 190, 60), (x0, r.centery), (kx, r.centery), 10)
        pygame.draw.circle(surf, (255, 255, 255), (int(kx), r.centery), 20 if self.held else 17)
        text(surf, str(self.value), 40, (255, 230, 90), (r.right - 32, r.centery))


BLUE, GREEN, DARK, ORANGE = (52, 96, 190), (40, 140, 85), (70, 62, 100), (214, 122, 35)


class Screen:
    def __init__(self, app):
        self.app = app
        self.widgets = []
        self.dirty = False
        self.presses = {}            # pointer id -> widget
        self.build()

    def build(self):
        self.widgets = []

    def refresh(self):
        self.dirty = True            # rebuilt after event handling, never mid-event

    def apply_refresh(self):
        if self.dirty:
            self.dirty = False
            self.presses.clear()
            self.build()

    def add(self, *a, **kw):
        b = Button(*a, **kw)
        self.widgets.append(b)
        return b

    def back_button(self):
        self.add((safe_x(), 16, 140, 60), "< BACK", self.back, DARK)

    def relayout(self):
        """The screen width changed: place everything again."""
        self.presses.clear()
        self.build()

    def pointer_down(self, pid, pos):
        if pid in self.presses:
            return
        for w in reversed(self.widgets):
            if w.rect.collidepoint(pos) and not w.held:
                w.held = True
                self.presses[pid] = w
                if isinstance(w, Slider):
                    w.set_from_x(pos[0])
                return
        self.presses[pid] = None
        self.background_down(pid, pos)

    def pointer_move(self, pid, pos):
        if pid not in self.presses:
            return
        w = self.presses[pid]
        if isinstance(w, Slider):
            w.set_from_x(pos[0])
        elif w is None:
            self.background_move(pid, pos)

    def pointer_up(self, pid, pos):
        if pid not in self.presses:
            return
        w = self.presses.pop(pid)
        if w is None:
            self.background_up(pid, pos)
            return
        w.held = False
        if isinstance(w, Slider):
            self.app.save_now()
            self.refresh()
        elif pos is not None and w.rect.collidepoint(pos):
            self.app.audio.play("click", 0.6)
            w.action()

    def cancel(self):
        for w in self.widgets:
            w.held = False
        self.presses.clear()

    def background_down(self, pid, pos):
        pass

    def background_move(self, pid, pos):
        pass

    def background_up(self, pid, pos):
        pass

    def key_down(self, event):
        pass

    def text_input(self, value):
        pass

    def back(self):
        self.app.go(Lobby)

    def enter(self):
        pass

    def leave(self):
        pass

    def update(self, dt):
        self.app.scenery.update(dt, 40)

    def draw(self, surf):
        self.app.scenery.draw(surf)
        self.draw_widgets(surf)

    def draw_widgets(self, surf):
        for w in self.widgets:
            w.draw(surf)


class Lobby(Screen):
    def build(self):
        self.widgets = []
        for i, (label, target) in enumerate((("PLAY", PlayMenu), ("KITE", KiteMenu),
                                             ("MANJHA", ManjhaMenu), ("CHARACTER", CharMenu))):
            bw = (W - 2 * safe_x() - 3 * 28) // 4
            self.add((safe_x() + i * (bw + 28), 548, bw, 96), label, (lambda t=target: self.app.go(t)),
                     ORANGE if i == 0 else BLUE, size=48)
        self.start = {}
        self.t = 0.0
        self.sprite = make_kite(self.app.data["profiles"][0]["kite"], 80)

    def background_down(self, pid, pos):
        self.start[pid] = pos

    def background_up(self, pid, pos):
        first = self.start.pop(pid, None)
        if first and pos and math.hypot(pos[0] - first[0], pos[1] - first[1]) < 30:
            self.app.go(BackgroundMenu)

    def back(self):
        self.app.running = False

    def update(self, dt):
        self.t += dt
        self.app.scenery.update(dt, 40)

    def draw(self, surf):
        self.app.scenery.draw(surf)
        ox = column_x()
        kx, ky = 930 + ox + math.sin(self.t * 0.9) * 70, 290 + math.sin(self.t * 1.7) * 30
        prof = self.app.data["profiles"][0]
        hand = draw_character(surf, prof["char"], 640 + ox, 540, 1.5, math.sin(self.t * 1.8) * 0.5, self.t * 3,
                              PALETTE[prof["manjha"]["color"]])
        mid = ((hand[0] + kx) / 2, (hand[1] + ky) / 2 + 60)
        pygame.draw.lines(surf, (245, 245, 245), False, [hand, mid, (kx, ky)], 2)
        draw_rotated(surf, self.sprite, (kx, ky), 0.35 + math.sin(self.t * 1.7) * 0.25)
        text(surf, "PENCH BAAZ", 150, (255, 225, 70), (W / 2, 105))
        text(surf, "Asli patangbaazi - offline", 40, (255, 255, 255), (W / 2, 185))
        self.draw_widgets(surf)
        text(surf, "Tap the sky to change background", 28, (255, 255, 255), (W / 2, 692))


class BackgroundMenu(Screen):
    def build(self):
        self.widgets = []
        self.back_button()
        if not hasattr(self, "thumbs"):
            self.thumbs = []
            for i in range(len(BACKGROUNDS)):
                full = pygame.Surface((W, H))
                Scenery(i).draw(full)
                crop = full.subsurface((column_x(), 0, BASE_W, H))
                self.thumbs.append(pygame.transform.smoothscale(crop, (356, 200)))
        spots = [(70, 130), (462, 130), (854, 130), (266, 420), (658, 420)]
        for i, (x, y) in enumerate(spots):
            def paint(surf, r, i=i):
                surf.blit(self.thumbs[i], (r.x + 4, r.y + 4))
                text(surf, BACKGROUNDS[i], 36, (255, 255, 255), (r.centerx, r.bottom - 24))
            self.add((x + column_x(), y, 364, 256), "", (lambda i=i: self.pick(i)), DARK,
                     self.app.data["background"] == i, painter=paint)

    def pick(self, i):
        self.app.data["background"] = i
        self.app.set_background()
        self.app.save_now()
        self.refresh()

    def draw(self, surf):
        Screen.draw(self, surf)
        text(surf, "CHOOSE BACKGROUND", 60, (255, 225, 70), (W / 2, 50))


class PlayMenu(Screen):
    def build(self):
        self.widgets = []
        d = self.app.data
        solo = d["mode"] == "solo"
        ox = column_x()
        self.back_button()
        self.add((ox + 300, 100, 320, 64), "SOLO", lambda: self.put("mode", "solo"), GREEN, solo)
        self.add((ox + 660, 100, 320, 64), "OFFLINE FRIENDS", lambda: self.put("mode", "friends"), GREEN, not solo)
        if not solo:
            for i, n in enumerate((2, 3, 4)):
                self.add((ox + 410 + i * 160, 190, 140, 60), str(n), lambda n=n: self.put("friends", n), BLUE,
                         d["friends"] == n)
        key = "solo_bots" if solo else "friend_bots"
        lo, hi = (1, 5) if solo else (0, 4)
        self.add((ox + 410, 270, 90, 60), "-", lambda: self.put(key, max(lo, d[key] - 1)), DARK, size=60)
        self.add((ox + 730, 270, 90, 60), "+", lambda: self.put(key, min(hi, d[key] + 1)), DARK, size=60)
        for i, label in enumerate(DIFFICULTY):
            self.add((ox + 410 + i * 220, 350, 200, 60), label.upper(), lambda i=i: self.put("difficulty", i), BLUE,
                     d["difficulty"] == i)
        count = 1 if solo else d["friends"]
        names = display_names(d, count)
        x0 = (W - (count * 260 + (count - 1) * 20)) // 2
        for i in range(count):
            self.add((x0 + i * 280, 465, 260, 70), names[i], lambda i=i: self.app.go(NameEditor, i), DARK, size=38)
        self.add((ox + 40, 600, 220, 72), "HOW TO PLAY", lambda: self.app.go(Tutorial, PlayMenu), BLUE, size=32)
        self.add((ox + 272, 600, 180, 72), "SOUND " + ("ON" if d["sound"] else "OFF"), self.toggle_sound, DARK, size=32)
        self.add((ox + 464, 600, 200, 72), "VIBRATE " + ("ON" if d["vibrate"] else "OFF"), self.toggle_vibrate, DARK,
                 size=32)
        self.add((ox + 676, 600, 230, 72), "STICK " + ("INVERTED" if d["invert_stick"] else "NORMAL"),
                 lambda: self.put("invert_stick", not d["invert_stick"]), DARK, size=30)
        self.add((ox + 930, 590, 310, 92), "START", self.start, ORANGE, size=64)

    def put(self, key, value):
        self.app.data[key] = value
        self.app.save_now()
        self.refresh()

    def toggle_sound(self):
        self.put("sound", not self.app.data["sound"])
        self.app.audio.enabled = self.app.data["sound"]

    def toggle_vibrate(self):
        self.put("vibrate", not self.app.data["vibrate"])
        self.app.haptics.enabled = self.app.data["vibrate"]
        self.app.haptics.buzz(60)

    def start(self):
        self.app.save_now()
        if not self.app.data["tutorial_seen"]:
            self.app.go(Tutorial, GameScreen)
        else:
            self.app.go(GameScreen)

    def draw(self, surf):
        self.app.scenery.draw(surf)
        ox = column_x()
        panel(surf, (ox + 200, 84, 880, 468))
        d = self.app.data
        solo = d["mode"] == "solo"
        text(surf, "PLAY", 70, (255, 225, 70), (W / 2, 48))
        if solo:
            text(surf, "One flyer against AI", 34, (220, 220, 240), (W / 2, 220))
        else:
            text(surf, "FLYERS", 34, (255, 255, 255), (ox + 300, 220))
        text(surf, "AI BOTS", 34, (255, 255, 255), (ox + 300, 300))
        text(surf, str(d["solo_bots" if solo else "friend_bots"]), 60, (255, 230, 90), (ox + 615, 300))
        text(surf, "AI LEVEL", 34, (255, 255, 255), (ox + 300, 380))
        text(surf, "Tap a name to type it", 28, (220, 220, 240), (W / 2, 440))
        self.draw_widgets(surf)


class NameEditor(Screen):
    def __init__(self, app, slot):
        self.slot = slot
        self.value = app.data["profiles"][slot]["name"]
        Screen.__init__(self, app)

    def build(self):
        self.widgets = []
        self.back_button()
        for row, keys in enumerate(("1234567890", "QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM")):
            x0 = (W - len(keys) * 104) // 2 + 5
            for i, ch in enumerate(keys):
                self.add((x0 + i * 104, 220 + row * 88, 94, 74), ch, lambda ch=ch: self.type_key(ch), DARK, size=46)
        ox = column_x()
        self.add((ox + 70, 590, 250, 74), "PHONE KEYBOARD", self.phone_keyboard, BLUE, size=30)
        self.add((ox + 340, 590, 300, 74), "SPACE", lambda: self.type_key(" "), DARK)
        self.add((ox + 660, 590, 150, 74), "DEL", self.delete, ORANGE)
        self.add((ox + 830, 590, 150, 74), "CLEAR", self.clear, ORANGE)
        self.add((ox + 1000, 590, 210, 74), "OK", self.done, GREEN, size=48)

    def enter(self):
        if not IS_ANDROID:
            pygame.key.start_text_input()

    def leave(self):
        pygame.key.stop_text_input()

    def phone_keyboard(self):
        pygame.key.stop_text_input()
        pygame.key.start_text_input()

    def type_key(self, ch):
        if len(self.value) < NAME_MAX:
            if ch.isalpha() and self.value and self.value[-1] != " ":
                ch = ch.lower()
            self.value += ch

    def text_input(self, value):
        for ch in clean_name(value):
            if len(self.value) < NAME_MAX:
                self.value += ch

    def delete(self):
        self.value = self.value[:-1]

    def clear(self):
        self.value = ""

    def done(self):
        self.app.data["profiles"][self.slot]["name"] = self.value.strip()
        self.app.save_now()
        self.app.go(PlayMenu)

    def key_down(self, event):
        if event.key == pygame.K_BACKSPACE:
            self.delete()
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.done()

    def back(self):
        self.done()

    def draw(self, surf):
        self.app.scenery.draw(surf)
        panel(surf, (column_x() + 20, 90, 1240, 600))
        text(surf, "TYPE YOUR NAME", 50, (255, 225, 70), (W / 2, 46))
        pygame.draw.rect(surf, (250, 248, 240), (column_x() + 390, 108, 500, 80), border_radius=14)
        cursor = "|" if int(time.time() * 2) % 2 else " "
        shown = self.value if self.value else "Guest"
        col = (40, 30, 60) if self.value else (160, 150, 165)
        text(surf, shown + (cursor if self.value else ""), 60, col, (W / 2, 148), shadow=False)
        self.draw_widgets(surf)


class CustomMenu(Screen):
    """Shared base for KITE, MANJHA and CHARACTER: a tab for each flyer."""
    title = ""
    slot = 0

    def profile(self):
        return self.app.data["profiles"][CustomMenu.slot]

    def build_tabs(self):
        self.back_button()
        names = display_names(self.app.data, 4)
        for i in range(4):
            self.add((column_x() + 500 + i * 192, 16, 180, 60), names[i], lambda i=i: self.pick_slot(i), DARK,
                     CustomMenu.slot == i, size=30)

    def pick_slot(self, i):
        CustomMenu.slot = i
        self.refresh()

    def put(self, group, key, value):
        self.profile()[group][key] = value
        self.app.save_now()
        self.refresh()

    def chips(self, y, group, key, names, x=560, width=690):
        step = width // len(names)
        for i, name in enumerate(names):
            self.add((column_x() + x + i * step, y, step - 8, 56), name, lambda i=i: self.put(group, key, i), BLUE,
                     self.profile()[group][key] == i, size=28)

    def swatches(self, y, group, key, x=560, skins=False):
        colors = SKINS if skins else PALETTE
        for i, col in enumerate(colors):
            self.add((column_x() + x + i * 69, y, 58, 52), "", lambda i=i: self.put(group, key, i), col,
                     self.profile()[group][key] == i)

    def draw_base(self, surf):
        self.app.scenery.draw(surf)
        ox = column_x()
        panel(surf, (ox + 20, 90, 400, 610))
        panel(surf, (ox + 432, 90, 828, 610))
        text(surf, self.title, 52, (255, 225, 70), (ox + 330, 46))


class KiteMenu(CustomMenu):
    title = "KITE"

    def build(self):
        self.widgets = []
        self.build_tabs()
        self.chips(105, "kite", "shape", [s[0] for s in SHAPES])
        self.swatches(200, "kite", "c1")
        self.swatches(285, "kite", "c2")
        self.chips(375, "kite", "pattern", PATTERNS)
        self.chips(465, "kite", "tail", TAILS)
        self.chips(555, "kite", "deco", DECOS)
        self.sprite = make_kite(self.profile()["kite"], 120)
        self.t = 0.0

    def update(self, dt):
        self.t = getattr(self, "t", 0.0) + dt
        self.app.scenery.update(dt, 40)

    def draw(self, surf):
        self.draw_base(surf)
        ox = column_x()
        for y, label in ((133, "Shape"), (226, "Colour"), (311, "Colour 2"), (403, "Pattern"), (493, "Tail"), (583, "Decor")):
            text(surf, label, 30, (255, 255, 255), (ox + 444, y), "midleft")
        style = self.profile()["kite"]
        ang = math.sin(self.t * 1.3) * 0.18
        cy = 300 + math.sin(self.t * 2) * 8
        tail = [(ox + 220 - math.sin(ang) * 115 + math.sin(self.t * 3 - i * 0.6) * i * 3, cy + 112 + i * 17) for i in range(11)]
        draw_tail(surf, style, tail)
        draw_rotated(surf, self.sprite, (ox + 220, cy), ang)
        _, spd, spn, tough = SHAPES[style["shape"]]
        for i, (label, v) in enumerate((("Speed", spd), ("Spin", spn), ("Toughness", tough))):
            text(surf, "%s  %d%%" % (label, round(v * 100)), 32, (255, 255, 255), (ox + 220, 590 + i * 34))
        self.draw_widgets(surf)


class ManjhaMenu(CustomMenu):
    title = "MANJHA"

    def build(self):
        self.widgets = []
        self.build_tabs()
        m = self.profile()["manjha"]
        for i, (key, label) in enumerate((("length", "Length"), ("thickness", "Thickness"),
                                          ("strength", "Strength"), ("sharpness", "Sharpness"))):
            def change(v, m=m, key=key):
                m[key] = v
            self.widgets.append(Slider((column_x() + 450, 108 + i * 112, 792, 70), label, m[key], 1, 10, change))
        self.swatches(590, "manjha", "color", x=510)
        self.t = 0.0

    def update(self, dt):
        self.t = getattr(self, "t", 0.0) + dt
        self.app.scenery.update(dt, 40)

    def draw(self, surf):
        self.draw_base(surf)
        notes = ("Longer: more reach, slower response", "Thicker: tougher, slower kite",
                 "Stronger: tougher, slower spin", "Sharper: cuts faster, wears faster")
        ox = column_x()
        for i, note in enumerate(notes):
            text(surf, note, 27, (215, 215, 240), (ox + 846, 198 + i * 112))
        text(surf, "String colour", 30, (255, 255, 255), (ox + 846, 560))
        m = self.profile()["manjha"]
        col = PALETTE[m["color"]]
        pts = [(ox + 60 + i * 16, 190 + math.sin(i * 0.35 + self.t * 3) * 24 + i * 2) for i in range(21)]
        pygame.draw.lines(surf, col, False, pts, max(1, m["thickness"] // 2 + 1))
        st = manjha_stats(m)
        text(surf, "Game values only", 26, (215, 215, 240), (ox + 220, 290))
        rows = (("Reach", st["max_len"] / 640.0), ("Response", st["response"]), ("Speed", st["speed"]),
                ("Spin", st["spin"]), ("Durability", st["tough"]), ("Cutting", st["attack"]))
        for i, (label, v) in enumerate(rows):
            y = 340 + i * 56
            text(surf, "%s %d%%" % (label, round(v * 100)), 28, (255, 255, 255), (ox + 40, y), "midleft")
            pygame.draw.rect(surf, (80, 75, 110), (ox + 40, y + 16, 340, 12), border_radius=6)
            pygame.draw.rect(surf, (255, 190, 60), (ox + 40, y + 16, int(170 * clamp(v, 0, 2)), 12), border_radius=6)
        self.draw_widgets(surf)


class CharMenu(CustomMenu):
    title = "CHARACTER"

    def build(self):
        self.widgets = []
        self.build_tabs()
        self.chips(110, "char", "face", FACES)
        self.swatches(200, "char", "skin", skins=True)
        self.chips(285, "char", "hair", HAIRS)
        self.chips(375, "char", "head", HEADS)
        self.chips(465, "char", "cloth", CLOTHES)
        self.swatches(560, "char", "color")
        self.t = 0.0

    def update(self, dt):
        self.t = getattr(self, "t", 0.0) + dt
        self.app.scenery.update(dt, 40)

    def draw(self, surf):
        self.draw_base(surf)
        for y, label in ((138, "Face"), (226, "Skin"), (313, "Hair"), (403, "Headwear"), (493, "Clothes"), (586, "Colour")):
            text(surf, label, 30, (255, 255, 255), (column_x() + 444, y), "midleft")
        draw_character(surf, self.profile()["char"], column_x() + 230, 610, 3.5, math.sin(self.t * 2), self.t * 2,
                       PALETTE[self.profile()["manjha"]["color"]])
        self.draw_widgets(surf)


# ---------------------------------------------------------------------------
# ROUND JOYSTICK
# ---------------------------------------------------------------------------
class Stick:
    """One on-screen stick with its own finger. Knob down = pull, up = release."""
    DEAD = 0.14
    FLICK_DIST = 0.6          # sideways travel (in knob units) ...
    FLICK_TIME = 0.18         # ... within this many seconds is a thumka

    def __init__(self, player, center, radius, color):
        self.player, self.center, self.radius, self.color = player, center, radius, color
        self.travel = radius * 0.82
        self.pid = None
        self.x = self.y = 0.0             # knob offset, -1..1
        self.vx = self.vy = 0.0           # spring speed after release
        self.hist = []
        self.armed = True
        self.base_art = self.knob_art = None

    def hit(self, pos):
        return math.hypot(pos[0] - self.center[0], pos[1] - self.center[1]) <= self.radius * 1.6

    def _set(self, pos):
        x = (pos[0] - self.center[0]) / self.travel
        y = (pos[1] - self.center[1]) / self.travel
        d = math.hypot(x, y)
        if d > 1.0:
            x, y = x / d, y / d
        self.x, self.y = x, y

    def grab(self, pid, pos, now):
        self.pid = pid
        self._set(pos)
        self.vx = self.vy = 0.0
        self.hist = [(now, self.x, self.y)]
        self.armed = True

    def drag(self, pos, now):
        """Move the knob. Returns -1 or 1 for a left or right flick, else 0."""
        self._set(pos)
        self.hist.append((now, self.x, self.y))
        while len(self.hist) > 2 and self.hist[1][0] < now - self.FLICK_TIME:
            self.hist.pop(0)
        if abs(self.x) < 0.3:
            self.armed = True
        _, x0, y0 = self.hist[0]
        dx, dy = self.x - x0, self.y - y0
        if self.armed and abs(dx) >= self.FLICK_DIST and abs(dx) > abs(dy) * 1.2:
            self.armed = False
            self.hist = [(now, self.x, self.y)]
            return 1 if dx > 0 else -1
        return 0

    def release(self):
        self.pid = None
        self.hist = []

    def value(self, invert=False):
        """Analog control: +1 full khench, -1 full dheel, 0 in the centre."""
        v = abs(self.y)
        if self.pid is None or v < self.DEAD:
            return 0.0
        v = math.copysign(min(1.0, (v - self.DEAD) / (1.0 - self.DEAD)), self.y)
        return -v if invert else v

    def update(self, dt, rest_y=0.0):
        """Spring the knob back when nobody holds it."""
        if self.pid is not None:
            return
        dt = min(dt, 0.05)
        for _ in range(3):
            h = dt / 3.0
            self.vx += (-self.x * 320.0 - self.vx * 22.0) * h
            self.vy += ((rest_y - self.y) * 320.0 - self.vy * 22.0) * h
            self.x += self.vx * h
            self.y += self.vy * h

    def draw(self, surf, invert=False):
        r = self.radius
        if self.base_art is None:
            self.base_art = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
            c = (r + 2, r + 2)
            pygame.draw.circle(self.base_art, (20, 18, 40, 105), c, r)
            pygame.draw.circle(self.base_art, (255, 255, 255, 190), c, r, 3)
            for sign in (-1, 1):                       # up and down arrows
                tip = r + 2 + sign * (r - 9)
                pygame.draw.polygon(self.base_art, (255, 255, 255, 170),
                                    [(r + 2, tip), (r - 9, tip - sign * 14), (r + 13, tip - sign * 14)])
            k = int(r * 0.44)
            self.knob_art = pygame.Surface((k * 2 + 4, k * 2 + 4), pygame.SRCALPHA)
            c = (k + 2, k + 2)
            pygame.draw.circle(self.knob_art, (self.color[0], self.color[1], self.color[2], 225), c, k)
            pygame.draw.circle(self.knob_art, (255, 255, 255, 235), c, k, 3)
            pygame.draw.circle(self.knob_art, (255, 255, 255, 120), (k - 4, k - 4), max(3, k // 4))
        cx, cy = self.center
        surf.blit(self.base_art, self.base_art.get_rect(center=self.center))
        kx, ky = cx + self.x * self.travel, cy + self.y * self.travel
        surf.blit(self.knob_art, self.knob_art.get_rect(center=(int(kx), int(ky))))
        up, down = ("KHENCH", "DHEEL") if invert else ("DHEEL", "KHENCH")
        text(surf, up, 20, (255, 255, 255), (cx, cy - r * 0.48))
        text(surf, down, 20, (255, 255, 255), (cx, cy + r * 0.50))


# ---------------------------------------------------------------------------
# TUTORIAL (20 seconds, interactive)
# ---------------------------------------------------------------------------
class Tutorial(Screen):
    STEPS = [(0, "PULL (KHENCH): drag the stick {down} and hold. The kite shoots where its nose points."),
             (4, "RELEASE (DHEEL): push the stick {up}. The kite spins, drifts and takes more line."),
             (8, "Flick the stick sideways = THUMKA. Pull when the nose points where you want to go."),
             (12, "PENCH: cross strings! Pull or flick during contact = JHATKA. Dheel = BACHAAV."),
             (16, "WIND pushes a slack kite. Watch the arrow and use it. Last kite flying wins!")]

    def __init__(self, app, after):
        self.after = after
        Screen.__init__(self, app)
        self.restart()

    def build(self):
        self.widgets = []
        self.add((safe_x(), 16, 190, 62), "SKIP >", self.finish, ORANGE)
        self.add((W - safe_x() - 190, 16, 190, 62), "REPLAY", self.restart, BLUE)
        radius = 80
        self.stick = Stick(0, (safe_x() + 14 + radius, H - radius - 22), radius,
                           PALETTE[self.app.data["profiles"][0]["kite"]["c1"]])

    def anchors(self):
        return (W / 2.0 - 240, ANCHOR_Y), (W / 2.0 + 260, ANCHOR_Y)

    def relayout(self):
        old = self.width
        Screen.relayout(self)
        ratio = W / float(old)
        for kite, anchor in zip((self.kite, self.other), self.anchors()):
            kite.move_anchor(anchor, ratio)
        self.width = W

    def restart(self):
        prof = self.app.data["profiles"][0]
        rnd = random.Random(3)
        mine, theirs = self.anchors()
        self.width = W
        self.kite = Kite("You", mine, prof, 0, rnd)
        self.other = Kite("Guru", theirs, default_profile(1), None, rnd)
        for k in (self.kite, self.other):
            k.sprite = make_kite(k.style, 30)
        self.kite.angle = 0.0
        self.t = 0.0
        self.acc = 0.0
        self.flicked = False
        self.stick.release()

    def finish(self):
        self.app.data["tutorial_seen"] = True
        self.app.save_now()
        self.app.go(self.after)

    def back(self):
        self.finish()

    def cancel(self):
        Screen.cancel(self)
        self.stick.release()

    def background_down(self, pid, pos):
        if self.stick.pid is None and self.stick.hit(pos):
            self.stick.grab(pid, pos, time.time())

    def background_move(self, pid, pos):
        if pid == self.stick.pid:
            side = self.stick.drag(pos, time.time())
            if side:
                self.kite.thumka(side, 0)

    def background_up(self, pid, pos):
        if pid == self.stick.pid:
            self.stick.release()

    def script(self):
        t = self.t
        if t < 4:
            return 0.9 if 0.8 < t < 1.8 else 0.0
        if t < 8:
            return -0.9 if 4.6 < t < 6.8 else 0.0
        if t < 12:
            return 0.8 if 10.0 < t < 11.0 else 0.0
        if t < 16:
            return 0.6 if 12.6 < t < 14.0 else 0.0
        return 0.0

    def update(self, dt):
        invert = self.app.data["invert_stick"]
        self.acc += min(dt, 0.1)
        while self.acc >= FIXED_DT:
            self.acc -= FIXED_DT
            self.t = min(20.0, self.t + FIXED_DT)
            demo = self.script()
            control = self.stick.value(invert) if self.stick.pid is not None else demo
            self.stick.update(FIXED_DT, -demo if invert else demo)
            if 8.8 < self.t < 9.0 and self.stick.pid is None:
                self.stick.x = 0.9                       # show the flick on the knob
            self.kite.set_control(control)
            if self.t > 8.8 and not self.flicked:
                self.flicked = True
                self.kite.thumka(1, 0)
            wind = 45 if self.t < 16 else 45 + (self.t - 16) * 30
            self.kite.step(FIXED_DT, wind)
            self.other.step(FIXED_DT, wind)
            if 12 < self.t < 16:            # steer the partner so the two strings cross
                left, right = self.other.bounds()
                self.other.x += (clamp(self.kite.x - 160, left, right) - self.other.x) * 0.04
                self.other.y += (min(KITE_FLOOR, self.kite.y + 40) - self.other.y) * 0.04
        self.app.scenery.update(dt, 45)

    def draw(self, surf):
        self.app.scenery.draw(surf, 45)
        invert = self.app.data["invert_stick"]
        for k in (self.other, self.kite):
            draw_character(surf, k.char, k.anchor[0], k.anchor[1], 1.0, k.ctrl, k.reel, k.line_color)
        self.stick.draw(surf, invert)
        for k in (self.other, self.kite):
            pygame.draw.lines(surf, k.line_color, False, k.rope, 2)
            draw_tail(surf, k.style, k.tail)
            draw_rotated(surf, k.sprite, (k.x, k.y), k.angle)
        draw_nose(surf, self.kite, 30)
        if 12 < self.t < 16:
            hit = rope_hit(self.kite.rope, self.other.rope)
            if hit:
                for i in range(8):
                    a = i * 0.8 + self.t * 9
                    pygame.draw.line(surf, (255, 240, 120), hit,
                                     (hit[0] + math.cos(a) * 24, hit[1] + math.sin(a) * 24), 3)
        if 16 <= self.t:
            pygame.draw.line(surf, (255, 255, 255), (W / 2 - 80, 190), (W / 2 + 80, 190), 10)
            pygame.draw.polygon(surf, (255, 255, 255), [(W / 2 + 80, 170), (W / 2 + 120, 190), (W / 2 + 80, 210)])
        msg = [m for start, m in self.STEPS if self.t >= start][-1]
        msg = msg.format(down="UP" if invert else "DOWN", up="DOWN" if invert else "UP")
        panel(surf, (W // 2 - 500, 92, 1000, 60))
        text(surf, msg, 31, (255, 255, 255), (W / 2, 122))
        pygame.draw.rect(surf, (255, 255, 255), (W // 2 - 400, 40, 800, 12), 2, border_radius=6)
        pygame.draw.rect(surf, (255, 220, 70), (W // 2 - 400, 40, int(800 * self.t / 20.0), 12), border_radius=6)
        self.draw_widgets(surf)
        if self.t >= 20:
            text(surf, "Tap SKIP to continue, or REPLAY", 46, (255, 225, 70), (W / 2, 200))


# ---------------------------------------------------------------------------
# GAME SCREEN
# ---------------------------------------------------------------------------
KEYSETS = [  # pull, dheel, thumka left, thumka right
    ("s", "w", "a", "d"), ("down", "up", "left", "right"),
    ("k", "i", "j", "l"), ("[5]", "[8]", "[4]", "[6]")]


class GameScreen(Screen):
    def __init__(self, app):
        self.match = Match(app.data)
        for k in self.match.kites:
            k.sprite = make_kite(k.style, 30 if len(self.match.kites) < 6 else 26)
            k.shadow = make_shadow(k.sprite)
        self.paused = False
        self.acc = 0.0
        self.shown_state = "play"
        self.sticks = []
        self.make_sticks()
        Screen.__init__(self, app)

    def make_sticks(self):
        n = self.match.humans
        self.sticks = [Stick(i, stick_center(i, n), stick_radius(n), PALETTE[self.match.kites[i].style["c1"]])
                       for i in range(n)]

    def relayout(self):
        self.release_all()
        self.match.relayout()
        self.make_sticks()
        Screen.relayout(self)

    def hud(self):
        """([(x, width) of each health bar], pause button x). Nothing overlaps."""
        n = max(1, self.match.humans)
        zone = W // n
        bars = []
        for i in range(n):
            left = i * zone + (safe_x() if i == 0 else 14)
            right = (i + 1) * zone - (safe_x() if i == n - 1 else 14)
            if n % 2 == 0 and i == n // 2 - 1:
                right = W // 2 - 44
            elif n % 2 == 0 and i == n // 2:
                left = W // 2 + 44
            elif n % 2 and i == n - 1:
                right = W - safe_x() - 80
            bars.append((left + 6, min(300, right - left - 12)))
        pause_x = W // 2 - 32 if n % 2 == 0 else W - safe_x() - 64
        return bars, pause_x

    # ----- buttons -----
    def build(self):
        self.widgets = []
        state = self.state()
        self.shown_state = state
        ox = column_x()
        if state == "play":
            self.add((self.hud()[1], 10, 64, 56), "||", self.pause, DARK, size=44)
        elif state == "pause":
            self.add((ox + 440, 270, 400, 74), "RESUME", self.resume, GREEN, size=44)
            self.add((ox + 440, 360, 400, 74), "RESTART MATCH", self.restart, ORANGE)
            self.add((ox + 440, 450, 400, 74), "MAIN MENU", lambda: self.app.go(Lobby), BLUE)
            self.add((ox + 440, 540, 194, 74), "SOUND " + ("ON" if self.app.data["sound"] else "OFF"),
                     self.toggle_sound, DARK)
            self.add((ox + 646, 540, 194, 74), "STICK " + ("INV" if self.app.data["invert_stick"] else "NORM"),
                     self.toggle_invert, DARK)
        elif state == "round":
            self.add((ox + 440, 500, 400, 80), "NEXT ROUND", self.next_round, GREEN, size=48)
            self.add((ox + 440, 600, 400, 64), "MAIN MENU", lambda: self.app.go(Lobby), DARK)
        else:
            self.add((ox + 340, 540, 280, 84), "REMATCH", self.restart, GREEN, size=48)
            self.add((ox + 660, 540, 280, 84), "MAIN MENU", lambda: self.app.go(Lobby), BLUE, size=40)

    def state(self):
        if self.paused:
            return "pause"
        if self.match.ready:
            return "match" if self.match.champion else "round"
        return "play"

    def pause(self):
        if self.state() == "play":
            self.paused = True
            self.release_all()
            self.refresh()

    def resume(self):
        self.paused = False
        self.acc = 0.0
        self.refresh()

    def restart(self):
        self.match.restart()
        self.paused = False
        self.acc = 0.0
        self.release_all()
        self.refresh()

    def next_round(self):
        self.match.new_round()
        self.acc = 0.0
        self.release_all()
        self.refresh()

    def toggle_sound(self):
        self.app.data["sound"] = not self.app.data["sound"]
        self.app.audio.enabled = self.app.data["sound"]
        self.app.save_now()
        self.refresh()

    def toggle_invert(self):
        self.app.data["invert_stick"] = not self.app.data["invert_stick"]
        self.app.save_now()
        self.refresh()

    def back(self):
        if self.paused:
            self.resume()
        elif self.state() == "play":
            self.pause()
        else:
            self.app.go(Lobby)

    def leave(self):
        self.app.audio.wind(0)

    def release_all(self):
        for s in self.sticks:
            s.release()
        for k in self.match.kites:
            k.set_control(0.0)

    def cancel(self):
        Screen.cancel(self)
        self.release_all()

    def focus_lost(self):
        self.cancel()
        self.pause()

    # ----- joysticks, one finger each -----
    def background_down(self, pid, pos):
        if self.state() != "play":
            return
        for s in self.sticks:
            if s.pid is None and s.hit(pos):
                s.grab(pid, pos, time.time())
                return

    def background_move(self, pid, pos):
        for s in self.sticks:
            if s.pid == pid:
                side = s.drag(pos, time.time())
                if side and self.match.kites[s.player].thumka(side, 0):
                    self.app.audio.play("string", 0.8)

    def background_up(self, pid, pos):
        for s in self.sticks:
            if s.pid == pid:
                s.release()
                self.match.kites[s.player].set_control(0.0)

    def key_down(self, event):
        if event.key in (pygame.K_p, pygame.K_SPACE):
            if self.paused:
                self.resume()
            else:
                self.pause()
            return
        if self.state() != "play":
            return
        name = pygame.key.name(event.key)
        for i in range(self.match.humans):
            if name == KEYSETS[i][2]:
                self.match.kites[i].thumka(-1, 0)
            elif name == KEYSETS[i][3]:
                self.match.kites[i].thumka(1, 0)

    def apply_controls(self, dt):
        keys = self.app.keys_held
        invert = self.app.data["invert_stick"]
        for i, stick in enumerate(self.sticks):
            value = 0.0
            if KEYSETS[i][0] in keys:
                value += 1.0
            if KEYSETS[i][1] in keys:
                value -= 1.0
            stick.update(dt, -value if invert else value)    # knob follows the keys too
            if stick.pid is not None:
                value = stick.value(invert)
            self.match.kites[i].set_control(value)

    # ----- fixed time step -----
    def update(self, dt):
        match = self.match
        if not self.paused:
            speed = 3 if (match.humans and not match.humans_alive() and match.over is None) else 1
            self.acc += min(dt, 0.25)
            steps = 0
            while self.acc >= FIXED_DT and steps < MAX_STEPS:
                self.apply_controls(FIXED_DT)
                for _ in range(speed):
                    match.step(FIXED_DT)
                self.acc -= FIXED_DT
                steps += 1
            if steps == MAX_STEPS:
                self.acc = min(self.acc, FIXED_DT)    # drop backlog on slow phones
            self.app.scenery.update(dt, match.wind.x)
            self.app.audio.wind(0.12 + min(0.45, abs(match.wind.x) / 280.0))
        else:
            self.app.audio.wind(0)
        for name, vol, gap in match.sounds:
            self.app.audio.play(name, vol, gap)
        del match.sounds[:]
        if match.buzz:
            now = time.time()
            if match.buzz > 40 or now - self.app.last_buzz > 0.25:
                self.app.haptics.buzz(match.buzz)
                self.app.last_buzz = now
            match.buzz = 0
        if self.state() != self.shown_state:
            self.release_all()
            self.cancel()
            self.refresh()

    # ----- rendering -----
    def draw(self, surf):
        m = self.match
        self.app.scenery.draw(surf, m.wind.x)
        t = self.app.scenery.t
        if m.humans > 1:
            for i in range(1, m.humans):
                x = i * W // m.humans
                for y in range(100, H, 34):
                    pygame.draw.line(surf, (255, 255, 255), (x, y), (x, y + 12), 2)
        for k in m.kites:
            draw_character(surf, k.char, k.anchor[0], k.anchor[1], 0.85,
                           k.ctrl if k.alive else -0.5, k.reel, k.line_color)
        if self.state() == "play":                # under the strings and kites, so nothing is hidden
            for stick in self.sticks:
                stick.draw(surf, self.app.data["invert_stick"])
        for k in m.kites:
            width = 3 if k.thickness >= 7 else 2
            if k.alive:
                pygame.draw.lines(surf, k.line_color, False, k.rope, width)
                if k.health < 50:                     # frayed marks show wear
                    for p in k.rope[2:-1:3]:
                        pygame.draw.line(surf, (255, 255, 255), p, (p[0] + 5, p[1] - 6), 1)
                        pygame.draw.line(surf, (255, 90, 60), p, (p[0] - 6, p[1] + 3), 1)
            elif k.y < H:
                pygame.draw.lines(surf, k.line_color, False, k.rope, 1)
        for k in m.kites:
            if k.y > H + 40:
                continue
            draw_tail(surf, k.style, k.tail)
            if k.alive:
                draw_rotated(surf, k.shadow, (k.x + 13, k.y + 17), k.angle)
            draw_rotated(surf, k.sprite, (k.x, k.y), k.angle)
            if k.alive:
                if k.human is not None:
                    draw_nose(surf, k, k.sprite.get_width() // 2)
                label = k.name if k.human is not None else k.name + " (bot)"
                text(surf, label, 24, (255, 255, 255), (k.x, k.y + 46))
                if k.human is None:
                    pygame.draw.rect(surf, (40, 30, 40), (k.x - 25, k.y + 58, 50, 5))
                    pygame.draw.rect(surf, (255, 200, 60), (k.x - 25, k.y + 58, int(k.health / 2), 5))
        for x, y in m.contacts:
            pygame.draw.circle(surf, (255, 250, 180), (int(x), int(y)), int(7 + 3 * math.sin(t * 30)))
            pygame.draw.circle(surf, (255, 120, 30), (int(x), int(y)), 13, 2)
        for x, y, vx, vy, _ in m.sparks:
            pygame.draw.line(surf, (255, 225, 90), (x, y), (x - vx * 0.04, y - vy * 0.04), 2)
        for msg, x, y, col, _ in m.messages:
            text(surf, msg, 56 if len(msg) > 12 else 38, col, (clamp(x, 120, W - 120), y))
        self.draw_health(surf)
        state = self.state()
        if state == "play":
            self.draw_status(surf)
        else:
            panel(surf, (column_x() + 240, 100, 800, 590), alpha=225)
            self.draw_overlay(surf, state)
        self.draw_widgets(surf)

    def draw_health(self, surf):
        m = self.match
        if not m.humans:
            return
        bars = self.hud()[0]
        for k in m.kites[:m.humans]:
            x, width = bars[k.human]
            panel(surf, (x - 6, 6, width + 12, 60), alpha=130, radius=10)
            text(surf, "%s  %s" % (k.name, "*" * k.wins), 30, (255, 255, 255), (x, 22), "midleft")
            pygame.draw.rect(surf, (50, 30, 40), (x, 40, width, 16), border_radius=8)
            if k.health > 0:
                col = (70, 200, 90) if k.health > 60 else (245, 180, 40) if k.health > 30 else (235, 60, 60)
                pygame.draw.rect(surf, col, (x, 40, max(8, int(width * k.health / 100.0)), 16), border_radius=8)
            pygame.draw.rect(surf, PALETTE[k.style["c1"]], (x + width - 22, 12, 20, 20), border_radius=4)

    def draw_status(self, surf):
        m = self.match
        # small wind indicator
        length = clamp(m.wind.x * 0.7, -90, 90)
        y = 92
        pygame.draw.line(surf, (255, 255, 255), (W / 2 - length / 2, y), (W / 2 + length / 2, y), 4)
        tip = 12 if length >= 0 else -12
        pygame.draw.polygon(surf, (255, 255, 255), [(W / 2 + length / 2, y - 8), (W / 2 + length / 2 + tip, y),
                                                    (W / 2 + length / 2, y + 8)])
        if m.intro > 0:
            text(surf, "ROUND %d" % m.round, 110, (255, 225, 70), (W / 2, 210))
            down, up = ("UP", "DOWN") if self.app.data["invert_stick"] else ("DOWN", "UP")
            text(surf, "Stick %s = Khench    Stick %s = Dheel    Flick sideways = Thumka" % (down, up), 36,
                 (255, 255, 255), (W / 2, 290))
        elif m.sudden_death() and m.over is None and m.time < 59:
            text(surf, "SUDDEN DEATH!", 90, (255, 80, 60), (W / 2, 180))
        elif m.over is not None:
            msg = "DRAW!" if m.over == "draw" else "%s takes the round!" % m.over.name
            text(surf, msg, 70, (255, 225, 70), (W / 2, 180))

    def draw_overlay(self, surf, state):
        m = self.match
        if state == "pause":
            text(surf, "PAUSED", 80, (255, 225, 70), (W / 2, 145))
            text(surf, "Round %d   -   first to %d wins   -   %s AI   -   wind %s %d" % (
                m.round, ROUNDS_TO_WIN, DIFFICULTY[self.app.data["difficulty"]],
                "right" if m.wind.x >= 0 else "left", abs(int(m.wind.x))), 28, (255, 255, 255), (W / 2, 200))
            text(surf, "  |  ".join("%s %d" % (k.name, k.wins) for k in m.kites), 28, (215, 215, 240), (W / 2, 236))
            return
        if state == "round":
            title = "DRAW - replay!" if m.over == "draw" else "%s wins round %d" % (m.over.name, m.round)
        else:
            champ = m.champion
            title = "%s WINS THE MATCH!" % champ.name if champ.human is not None else "%s (BOT) wins the match" % champ.name
        text(surf, title, 62, (255, 225, 70), (W / 2, 145))
        ranking = sorted(m.kites, key=lambda k: -k.wins)
        for i, k in enumerate(ranking):
            y = 205 + i * 36
            text(surf, k.name + ("" if k.human is not None else " (bot)"), 36, (255, 255, 255), (column_x() + 430, y), "midleft")
            for r in range(ROUNDS_TO_WIN):
                pygame.draw.circle(surf, (255, 210, 60) if r < k.wins else (90, 85, 120), (column_x() + 750 + r * 40, y), 13)


class ErrorScreen(Screen):
    def __init__(self, app, message):
        self.message = message
        Screen.__init__(self, app)

    def build(self):
        self.widgets = []
        self.add((column_x() + 360, 560, 260, 84), "RESTART", self.app.restart_app, GREEN, size=44)
        self.add((column_x() + 660, 560, 260, 84), "QUIT", self.back, ORANGE, size=44)

    def back(self):
        self.app.running = False

    def update(self, dt):
        pass

    def draw(self, surf):
        surf.fill((35, 20, 35))
        text(surf, "Something went wrong", 64, (255, 200, 90), (W / 2, 90))
        text(surf, "Your saved customisation is safe.", 34, (255, 255, 255), (W / 2, 145))
        for i, line in enumerate(self.message.strip().splitlines()[-9:]):
            text(surf, line[:100], 27, (230, 210, 220), (column_x() + 80, 200 + i * 30), "midleft", False)
        text(surf, "Log: " + LOG_PATH[-80:], 27, (170, 200, 255), (W / 2, 505))
        self.draw_widgets(surf)

# ---------------------------------------------------------------------------
# APPLICATION: window, scaling, input routing, main loop
# ---------------------------------------------------------------------------
def fit_view(sw, sh, rotated=False):
    """Largest W x H (or rotated H x W) box centred in the window: (x, y, scale)."""
    vw, vh = (H, W) if rotated else (W, H)
    scale = max(0.01, min(sw / float(vw), sh / float(vh)))
    return (int((sw - vw * scale) / 2), int((sh - vh * scale) / 2), scale)


def to_logical(sx, sy, view, rotated=False):
    ox, oy, scale = view
    rx, ry = (sx - ox) / scale, (sy - oy) / scale
    if rotated:
        return (ry, H - rx)
    return (rx, ry)


class App:
    def __init__(self, save_path=SAVE_PATH, sound=True):
        pygame.mixer.pre_init(22050, -16, 1, 512)
        pygame.init()
        pygame.display.set_caption("Pench Baaz")
        self.fullscreen = True
        self.window = self._open_window()
        request_landscape()
        self.forced_width = None                    # used by the self test only
        set_screen_width(width_for(*self.window.get_size()))
        self.canvas = pygame.Surface((W, H)).convert()
        self.save_path = save_path
        self.data = load_save(save_path)
        self.audio = Audio(self.data["sound"] and sound)
        self.haptics = Haptics(self.data["vibrate"])
        self.clock = pygame.time.Clock()
        self.scenery = None
        self.set_background()
        self.running = True
        self.rotated = False
        self.keys_held = set()
        self.last_finger = -10.0
        self.last_buzz = 0.0
        self.pointers = set()
        self.screen = None
        self.pending = None
        pygame.key.stop_text_input()
        self.go(Lobby)
        self.switch()

    def _open_window(self):
        try:
            if self.fullscreen:
                return pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            return pygame.display.set_mode((BASE_W, H), pygame.RESIZABLE)
        except pygame.error:
            log.exception("Fullscreen failed, using a window")
            return pygame.display.set_mode((BASE_W, H))

    def set_background(self):
        self.scenery = Scenery(self.data["background"])

    def sync_size(self):
        """Follow the window's aspect ratio and rebuild layouts when it changes."""
        width = self.forced_width or width_for(*self.window.get_size())
        if width == W and self.canvas.get_width() == W:
            return
        set_screen_width(width)
        self.canvas = pygame.Surface((W, H)).convert()
        self.set_background()
        self.pointers.clear()
        if self.screen is not None:
            self.screen.cancel()
            self.screen.relayout()

    def save_now(self):
        write_save(self.data, self.save_path)

    # Screen changes are queued and applied between events.
    def go(self, cls, *args):
        self.pending = (cls, args)

    def switch(self):
        if self.pending is None:
            return
        cls, args = self.pending
        self.pending = None
        new = cls(self, *args)          # build first: a failure keeps the old screen valid
        if self.screen is not None:
            self.screen.cancel()
            self.screen.leave()
        self.pointers.clear()           # a held finger never clicks on the next screen
        self.screen = new
        new.enter()

    def restart_app(self):
        self.data = load_save(self.save_path)
        self.set_background()
        self.keys_held.clear()
        self.rotated = False
        self.go(Lobby)

    # ----- input -----
    def view(self):
        sw, sh = self.window.get_size()
        return fit_view(sw, sh, self.rotated)

    def needs_rotate_prompt(self):
        sw, sh = self.window.get_size()
        return sh > sw and not self.rotated

    def pointer(self, kind, pid, sx, sy):
        if self.screen is None:
            return
        if self.needs_rotate_prompt():
            if kind == "up":
                self.rotated = True
            return
        x, y = to_logical(sx, sy, self.view(), self.rotated)
        pos = (x, y)
        if kind == "down":
            if not (0 <= x < W and 0 <= y < H):
                return
            self.pointers.add(pid)
            self.screen.pointer_down(pid, pos)
        elif pid in self.pointers:
            pos = (clamp(x, 0, W - 1), clamp(y, 0, H - 1))
            if kind == "move":
                self.screen.pointer_move(pid, pos)
            else:
                self.pointers.discard(pid)
                self.screen.pointer_up(pid, pos)

    def handle(self, event):
        et = event.type
        if et == pygame.QUIT:
            self.running = False
        elif et in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            self.last_finger = time.time()
            sw, sh = self.window.get_size()
            kind = "down" if et == pygame.FINGERDOWN else "move" if et == pygame.FINGERMOTION else "up"
            pid = ("f", getattr(event, "touch_id", 0), event.finger_id)
            self.pointer(kind, pid, event.x * sw, event.y * sh)
        elif et in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            if getattr(event, "touch", False) or time.time() - self.last_finger < 0.6:
                return                      # duplicate of a touch
            if et == pygame.MOUSEMOTION:
                self.pointer("move", "mouse", *event.pos)
            elif event.button == 1:
                self.pointer("down" if et == pygame.MOUSEBUTTONDOWN else "up", "mouse", *event.pos)
        elif et == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, getattr(pygame, "K_AC_BACK", -999)):
                self.screen.back()
            elif event.key == pygame.K_F11 and not IS_ANDROID:
                self.fullscreen = not self.fullscreen
                self.window = self._open_window()
            else:
                self.keys_held.add(pygame.key.name(event.key))
                self.screen.key_down(event)
        elif et == pygame.KEYUP:
            self.keys_held.discard(pygame.key.name(event.key))
        elif et == pygame.TEXTINPUT:
            self.screen.text_input(event.text)
        elif et == pygame.VIDEORESIZE:
            self.window = pygame.display.get_surface()
            self.screen.cancel()
            self.pointers.clear()
        elif et in (getattr(pygame, "APP_WILLENTERBACKGROUND", -999),
                    getattr(pygame, "WINDOWFOCUSLOST", -999),
                    getattr(pygame, "WINDOWMINIMIZED", -999)):
            self.keys_held.clear()
            self.pointers.clear()
            if isinstance(self.screen, GameScreen):
                self.screen.focus_lost()
            else:
                self.screen.cancel()
            self.save_now()

    # ----- output -----
    def present(self):
        self.window = pygame.display.get_surface()
        sw, sh = self.window.get_size()
        self.window.fill((12, 10, 22))
        if self.needs_rotate_prompt():
            size = max(24, sw // 14)
            text(self.window, "ROTATE YOUR PHONE", size, (255, 225, 70), (sw / 2, sh * 0.38))
            text(self.window, "Turn ON auto-rotate", size * 2 // 3, (255, 255, 255), (sw / 2, sh * 0.47))
            text(self.window, "or tap to play sideways", size * 2 // 3, (255, 255, 255), (sw / 2, sh * 0.53))
        else:
            ox, oy, scale = self.view()
            frame = pygame.transform.rotate(self.canvas, -90) if self.rotated else self.canvas
            size = (max(1, int(frame.get_width() * scale)), max(1, int(frame.get_height() * scale)))
            if size != frame.get_size():
                frame = pygame.transform.scale(frame, size)
            self.window.blit(frame, (ox, oy))
        pygame.display.flip()

    def frame(self, dt, events):
        """One frame. Any error is logged and shown, never hidden."""
        try:
            self.window = pygame.display.get_surface()
            sw, sh = self.window.get_size()
            if self.rotated and sw > sh:
                self.rotated = False
            self.sync_size()
            for event in events:
                self.handle(event)
                self.switch()
            self.screen.apply_refresh()
            self.screen.update(dt)
            self.screen.apply_refresh()
            self.switch()
            self.screen.draw(self.canvas)
            self.present()
        except Exception:
            if isinstance(self.screen, ErrorScreen):
                raise
            message = traceback.format_exc()
            log.error("Unhandled error\n%s", message)
            print(message)
            self.pending = None
            self.pointers.clear()
            self.audio.wind(0)
            self.screen = ErrorScreen(self, message)

    def run(self):
        while self.running:
            dt = self.clock.tick(60) / 1000.0
            self.frame(dt, pygame.event.get())
        self.save_now()
        self.audio.wind(0)
        pygame.quit()


# ---------------------------------------------------------------------------
# SELF TEST  (no normal match is started on screen)
# ---------------------------------------------------------------------------
def _rects_clear(rects):
    return all(not rects[i].colliderect(rects[j]) for i in range(len(rects)) for j in range(i + 1, len(rects)))


def _flyer_rect(kite, scale=0.85):
    return pygame.Rect(int(kite.anchor[0] - 46 * scale), int(kite.anchor[1] - 120 * scale),
                       int(80 * scale), int(122 * scale))


def self_test():
    """Returns the number of failed checks."""
    import tempfile
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy") if not IS_ANDROID else None
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy") if not IS_ANDROID else None
    failures = []

    def check(name, condition):
        print(("PASS  " if condition else "FAIL  ") + name)
        if not condition:
            failures.append(name)

    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "save.json")
    check("missing save gives defaults", load_save(path) == default_save())
    with open(path, "w") as fh:
        fh.write("{broken")
    check("corrupted save recovers", load_save(path) == default_save())
    bad = {"friends": 99, "difficulty": "x", "background": float("inf"), "profiles": [{"name": 5, "kite": []}, None]}
    fixed = sanitize(bad)
    check("bad values are repaired", fixed["friends"] == 4 and fixed["difficulty"] == 1 and fixed["background"] == 0)
    data = default_save()
    data["profiles"][0]["name"] = "Arjun"
    write_save(data, path)
    check("save and load round trip", load_save(path) == data)
    check("guest names stay unique", display_names(default_save(), 3) == ["Guest", "Guest 2", "Guest 3"])

    for sw, sh in ((1280, 720), (2160, 1080), (2340, 1080), (1024, 768), (1080, 2340)):
        for rot in (False, True):
            view = fit_view(sw, sh, rot)
            cx, cy = to_logical(sw / 2, sh / 2, view, rot)
            check("scaling %dx%d rot=%s" % (sw, sh, rot), abs(cx - W / 2) < 3 and abs(cy - H / 2) < 3)

    rnd = random.Random(1)
    kite = Kite("t", (640, ANCHOR_Y), default_profile(0), 0, rnd)
    stable = True
    for i in range(6000):
        if i % 20 == 0:
            kite.set_control(rnd.uniform(-1, 1))
        if i % 90 == 0:
            kite.thumka(rnd.uniform(-1, 1), rnd.uniform(-1, 1))
        kite.step(FIXED_DT, rnd.uniform(-160, 160))
        stable = stable and 0 <= kite.x <= W and 0 <= kite.y <= H and math.isfinite(kite.angle)
    check("physics stays finite and on screen", stable)
    kite.reset()
    kite.angle = math.pi / 2
    x0 = kite.x
    kite.set_control(1.0)
    for _ in range(30):
        kite.step(FIXED_DT, 0)
    check("pull moves kite toward its nose", kite.x > x0 + 30 and abs(wrap_angle(kite.angle - math.pi / 2)) < 0.2)
    a0 = kite.angle
    kite.set_control(-1.0)
    for _ in range(30):
        kite.step(FIXED_DT, 0)
    check("dheel makes kite rotate", abs(wrap_angle(kite.angle - a0)) > 0.6)
    check("crossed strings detected", rope_hit([(0, 0), (100, 100)], [(0, 100), (100, 0)]) is not None)
    check("parallel strings ignored", rope_hit([(0, 0), (100, 0)], [(0, 9), (100, 9)]) is None)

    for size, want in (((1280, 720), 1280), ((2160, 1080), 1440), ((2340, 1080), 1560), ((2400, 1080), 1600),
                       ((1024, 768), 1280), ((1080, 2400), 1600)):
        check("width for %dx%d is %d" % (size + (want,)), width_for(*size) == want)

    pygame.init()                       # fonts and a display are needed for drawing checks
    pygame.display.set_mode((64, 64))
    for sw, sh in ((1280, 720), (2160, 1080), (2400, 1080), (1024, 768)):
        set_screen_width(width_for(sw, sh))
        view = fit_view(sw, sh)
        ok = True
        for lx, ly in ((0, 0), (W, 0), (0, H), (W, H), (W / 3.0, H / 3.0)):
            x, y = to_logical(view[0] + lx * view[2], view[1] + ly * view[2], view)
            ok = ok and abs(x - lx) < 1.5 and abs(y - ly) < 1.5
        ok = ok and ((sw, sh) == (1024, 768) or (view[0] <= 1 and view[1] <= 1))
        check("touch mapping is exact and fills %dx%d" % (sw, sh), ok)

        for name, angle, ax, sign in (("up", 0.0, 1, -1), ("down", math.pi, 1, 1),
                                      ("left", -math.pi / 2, 0, -1), ("right", math.pi / 2, 0, 1)):
            ok = True
            for wind in (-150.0, 0.0, 150.0):
                k = Kite("t", (W / 2.0, ANCHOR_Y), default_profile(0), 0, random.Random(2))
                k.x, k.y, k.angle = W / 2.0, 290.0, angle
                start = (k.x, k.y)
                k.set_control(1.0)
                for _ in range(24):
                    k.step(FIXED_DT, wind)
                move = (k.x - start[0], k.y - start[1])
                ok = ok and move[ax] * sign > 60 and abs(move[1 - ax]) < 25 and abs(wrap_angle(k.angle - angle)) < 0.12
            check("W=%d pull with nose %s flies %s in any wind" % (W, name, name), ok)

        k = Kite("t", (W / 2.0, ANCHOR_Y), default_profile(0), 0, random.Random(4))
        ok = True
        for angle in (math.pi, -math.pi / 2, math.pi / 2, 0.0):
            k.reset()
            k.angle = angle
            k.set_control(1.0)
            jump = 0.0
            for _ in range(400):
                before = (k.x, k.y)
                k.step(FIXED_DT, 60)
                jump = max(jump, math.hypot(k.x - before[0], k.y - before[1]))
            ok = ok and abs(wrap_angle(k.angle - angle)) < 0.12 and jump < 12 and k.y <= KITE_FLOOR
        check("W=%d edges stop softly and never turn a pulled nose" % W, ok)

        for theme in range(len(BACKGROUNDS)):
            shot = pygame.Surface((W, H))
            scene = Scenery(theme)
            scene.update(3.0, 50)
            scene.draw(shot, 50)
            solid = all(scene.land.get_at((x, y)).a == 255 for x in range(0, W, 7) for y in (640, 700, H - 1))
            check("W=%d background '%s' has no gaps" % (W, BACKGROUNDS[theme]), solid)

        for humans in (1, 2, 3, 4):
            ok = True
            for bots in range(1 if humans == 1 else 0, 6 if humans == 1 else 5):
                spots, extra = anchor_positions(humans, bots)
                xs = sorted(list(spots) + list(extra))
                ok = ok and len(spots) == humans and len(extra) == bots
                ok = ok and all(b - a >= 55 for a, b in zip(xs, xs[1:])) and xs[0] > 0 and xs[-1] < W - 20
                ok = ok and all(abs(x - stick_center(i, humans)[0]) - 46 >= stick_radius(humans) - 8
                                for x in xs for i in range(humans))
            check("W=%d flyers fit for %d human(s) with any number of bots" % (W, humans), ok)
    set_screen_width(BASE_W)

    stick = Stick(0, (300, 600), 70, (255, 0, 0))
    stick.grab("a", (300, 600), 0.0)
    stick.drag((300, 600 + stick.travel * 0.5), 1.0)
    half = stick.value()
    stick.drag((300, 900), 2.0)
    check("stick is analog: farther is stronger", 0.2 < half < 0.7 and stick.value() > 0.95)
    check("invert stick reverses pull", stick.value(True) < -0.95)
    stick.release()
    for _ in range(90):
        stick.update(FIXED_DT)
    check("knob springs back to centre", stick.value() == 0 and math.hypot(stick.x, stick.y) < 0.02)
    stick.grab("a", (300, 600), 10.0)
    check("quick sideways flick is detected", stick.drag((345, 602), 10.05) == 1)
    stick.release()
    stick.grab("a", (300, 600), 20.0)
    slow = [stick.drag((300 + i * 3, 600), 20.0 + i * 0.1) for i in range(1, 18)]
    check("slow sideways drag is not a flick", not any(slow))
    saved = default_save()
    saved["invert_stick"] = True
    write_save(saved, path)
    check("invert stick is saved", load_save(path)["invert_stick"] is True)

    for level in range(3):
        data = default_save()
        data["difficulty"] = level
        match = Match(data, seed=20 + level, demo_bots=4)
        steps = alive_steps = low_steps = longest = 0
        low_for = {}
        while match.champion is None and steps < 60 * 900:
            match.step(FIXED_DT)
            del match.sounds[:]
            steps += 1
            for k in match.kites:
                if k.alive and match.intro <= 0:
                    alive_steps += 1
                    low = k.y > KITE_FLOOR - 25
                    low_steps += low
                    low_for[k] = low_for.get(k, 0) + 1 if low else 0
                    longest = max(longest, low_for[k])
            if match.ready and match.champion is None:
                match.new_round()
        check("%s bots finish a match" % DIFFICULTY[level], match.champion is not None)
        share = low_steps / float(max(1, alive_steps))
        print("      low flying %.0f%% of the time, longest stay %.1f s" % (share * 100, longest * FIXED_DT))
        check("%s bots do not sit on the floor" % DIFFICULTY[level], share < 0.2 and longest < 60 * 8)

    app = App(os.path.join(folder, "ui.json"), sound=True)

    def settle(n=2):
        for _ in range(n):
            app.frame(FIXED_DT, [])

    def healthy():
        return not isinstance(app.screen, ErrorScreen)

    def to_screen(lx, ly):
        ox, oy, scale = app.view()
        if app.rotated:
            lx, ly = H - ly, lx
        return ox + lx * scale, oy + ly * scale

    def click(button, finger=False):
        sx, sy = to_screen(*button.rect.center)
        if finger:
            sw, sh = app.window.get_size()
            fields = dict(touch_id=1, finger_id=7, x=sx / sw, y=sy / sh)
            events = [pygame.event.Event(pygame.FINGERDOWN, fields), pygame.event.Event(pygame.FINGERUP, fields)]
        else:
            app.last_finger = -10.0
            events = [pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=(int(sx), int(sy)), button=1),
                      pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(int(sx), int(sy)), button=1)]
        app.frame(FIXED_DT, events)
        settle()

    if app.needs_rotate_prompt():
        app.rotated = True
    screens = [(Lobby, ()), (BackgroundMenu, ()), (PlayMenu, ()), (NameEditor, (1,)), (KiteMenu, ()),
               (ManjhaMenu, ()), (CharMenu, ()), (Tutorial, (Lobby,)), (GameScreen, ())]
    for width in (1280, 1440, 1600):
        app.forced_width = width
        settle(2)
        for mode in ("solo", "friends"):
            app.data["mode"] = mode
            app.data["friends"] = 4
            for cls, args in screens:
                app.go(cls, *args)
                settle(3)
                rects = [w.rect for w in app.screen.widgets]
                inside = all(pygame.Rect(0, 0, W, H).contains(r) for r in rects)
                tag = "W=%d %s (%s)" % (width, cls.__name__, mode)
                check(tag + ": opens, buttons inside and not overlapping",
                      W == width and healthy() and isinstance(app.screen, cls) and inside and _rects_clear(rects))
                count = len(app.screen.widgets)
                ok = True
                for index in range(count):
                    app.go(cls, *args)
                    settle()
                    widget = app.screen.widgets[index]
                    click(widget, finger=(index % 2 == 0))
                    ok = ok and healthy()
                    app.running = True
                check(tag + ": every button works", ok)
        for humans in (1, 2, 3, 4):
            app.data.update(mode="solo" if humans == 1 else "friends", friends=max(2, humans),
                            solo_bots=5, friend_bots=4)
            app.go(GameScreen)
            settle()
            game = app.screen
            sticks = [pygame.Rect(0, 0, s.radius * 2, s.radius * 2) for s in game.sticks]
            for rect, s in zip(sticks, game.sticks):
                rect.center = s.center
            bars, _ = game.hud()
            boxes = [pygame.Rect(x - 6, 6, w + 12, 60) for x, w in bars] + [w.rect for w in game.widgets]
            flyers = [_flyer_rect(k) for k in game.match.kites]
            screen_rect = pygame.Rect(0, 0, W, H)
            ok = (healthy() and len(sticks) == humans and all(screen_rect.contains(r) for r in sticks + boxes)
                  and _rects_clear(sticks) and _rects_clear(boxes) and min(w for _, w in bars) >= 150
                  and not any(r.colliderect(o) for r in sticks for o in flyers + boxes)
                  and all(r.bottom <= H and r.top >= KITE_FLOOR + 30 for r in sticks))
            check("W=%d %d-player game: sticks, health bars and pause are clear" % (width, humans), ok)

    app.data = default_save()
    app.forced_width = 1280
    app.data.update(mode="friends", friends=4, tutorial_seen=True)
    app.go(GameScreen)
    settle()
    game = app.screen
    game.match.intro = 30.0
    x_before = [k.x for k in game.match.kites]
    app.forced_width = 1600
    settle()
    check("screen size change mid-game keeps the match and moves the sticks",
          app.screen is game and healthy() and W == 1600 and game.match.width == 1600
          and game.sticks[3].center == stick_center(3, 4) and game.match.kites[3].x > x_before[3])

    app.data = default_save()
    app.data["tutorial_seen"] = True
    app.go(PlayMenu)
    settle()
    click([w for w in app.screen.widgets if w.label == "START"][0], finger=True)
    check("START button opens the game", isinstance(app.screen, GameScreen))

    app.data["mode"] = "friends"
    app.data["friends"] = 4
    app.go(GameScreen)
    settle()
    sw, sh = app.window.get_size()

    def finger(kind, fid, lx, ly):
        sx, sy = to_screen(lx, ly)
        app.frame(FIXED_DT, [pygame.event.Event(kind, touch_id=1, finger_id=fid, x=sx / sw, y=sy / sh)])
    sticks = app.screen.sticks
    kites = app.screen.match.kites
    fids = (11, 7, 42, 3)
    for i, s in enumerate(sticks):
        finger(pygame.FINGERDOWN, fids[i], s.center[0], s.center[1])
    for i, s in enumerate(sticks):
        finger(pygame.FINGERMOTION, fids[i], s.center[0], s.center[1] + (60 if i % 2 == 0 else -60))
    settle(5)
    controls = [k.target for k in kites[:4]]
    check("four fingers control four kites independently",
          controls[0] > 0.5 and controls[1] < -0.5 and controls[2] > 0.5 and controls[3] < -0.5)
    finger(pygame.FINGERDOWN, 99, sticks[0].center[0], sticks[0].center[1] - 60)
    finger(pygame.FINGERUP, fids[1], sticks[1].center[0], sticks[1].center[1])
    settle()
    check("lifting one finger releases only its own stick; a second finger cannot steal one",
          kites[1].target == 0 and kites[0].target > 0.5 and kites[3].target < -0.5 and sticks[0].pid[2] == fids[0])
    for i, s in enumerate(sticks):
        finger(pygame.FINGERUP, fids[i], s.center[0], s.center[1])
    finger(pygame.FINGERUP, 99, sticks[0].center[0], sticks[0].center[1])
    finger(pygame.FINGERDOWN, 5, 160, 300)
    finger(pygame.FINGERMOTION, 5, 160, 420)
    settle()
    check("swiping the sky does nothing", all(k.target == 0 for k in kites[:4]))
    finger(pygame.FINGERUP, 5, 160, 420)
    app.data["invert_stick"] = True
    s = sticks[2]
    finger(pygame.FINGERDOWN, 1, s.center[0], s.center[1] + 60)
    settle()
    check("invert stick works in the game", kites[2].target < -0.5)
    finger(pygame.FINGERUP, 1, s.center[0], s.center[1])
    app.data["invert_stick"] = False
    app.keys_held.add("s")
    settle()
    check("keyboard still controls player 1", kites[0].target == 1.0)
    app.keys_held.clear()
    settle()

    def mouse(kind, lx, ly, **kw):
        sx, sy = to_screen(lx, ly)
        app.last_finger = -10.0
        app.frame(FIXED_DT, [pygame.event.Event(kind, pos=(int(sx), int(sy)), **kw)])

    for sideways in (False, True):
        if sideways:                                 # needs a portrait window (desktop only)
            pygame.display.set_mode((720, 1600))
            app.window = pygame.display.get_surface()
            sw, sh = app.window.get_size()
            if sh <= sw:
                break
        app.rotated = sideways
        s = sticks[1]
        mouse(pygame.MOUSEBUTTONDOWN, s.center[0], s.center[1], button=1)
        mouse(pygame.MOUSEMOTION, s.center[0], s.center[1] + 62, rel=(0, 0), buttons=(1, 0, 0))
        settle()
        pulled = kites[1].target > 0.5
        mouse(pygame.MOUSEBUTTONUP, s.center[0], s.center[1] + 62, button=1)
        settle()
        check("mouse drags the stick (%s)" % ("sideways mode" if sideways else "landscape"),
              pulled and kites[1].target == 0)
    pygame.display.set_mode((1280, 720))
    app.window = pygame.display.get_surface()
    app.rotated = False
    settle()
    game = app.screen
    game.pause()
    settle()
    frozen = game.match.time, game.match.kites[0].x
    settle(20)
    check("pause freezes the match", frozen == (game.match.time, game.match.kites[0].x))
    click(game.widgets[0])
    check("resume works", not game.paused)
    app.data["solo_bots"], app.data["friend_bots"], app.data["friends"] = 1, 4, 2
    crowded = Match(app.data, seed=1)
    check("more bots than human flyers is fine", len(crowded.kites) == 6)
    for k in game.match.kites[1:]:
        k.cut()
    for _ in range(400):
        app.frame(FIXED_DT, [])
    check("last kite flying wins the round", game.match.ready and game.match.kites[0].wins == 1)
    for _ in range(2):
        click(game.widgets[0])
        for k in game.match.kites[1:]:
            k.cut()
        for _ in range(400):
            app.frame(FIXED_DT, [])
    check("three round wins end the match", game.match.champion is game.match.kites[0])
    click(game.widgets[0])
    check("rematch resets scores", game.match.champion is None and game.match.kites[0].wins == 0)
    check("audio object is safe to call", app.audio.play("click") is None)
    app.haptics.buzz(10)
    pygame.quit()
    print("\n%d failed check(s)" % len(failures))
    return len(failures)


def main():
    if RUN_SELFTEST or "--selftest" in sys.argv:
        sys.exit(1 if self_test() else 0)
    try:
        App().run()
    except Exception:
        log.error("Fatal error\n%s", traceback.format_exc())
        traceback.print_exc()
        pygame.quit()
        raise


if __name__ == "__main__":
    main()
