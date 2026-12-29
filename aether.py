#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-MITNC-1.1
# Rights-Reserved: TDM reserved under EU 2019/790 Art. 4(3), subject to LICENSE
"""
aether: single-file terminal particle simulation and procedural stereo synth.

Usage:
    python3 aether.py
"""

from __future__ import annotations

import array
import math
import os
import random
import re
import select
import shutil
import signal
import subprocess
import sys
import termios
import threading
import time
import tty
from dataclasses import dataclass

# Subpixel Braille lookup: 2x4 dots per terminal character cell
BRAILLE_MAP = (
    (0x01, 0x02, 0x04, 0x40),  # Left column (dx = 0), dy = 0..3
    (0x08, 0x10, 0x20, 0x80),  # Right column (dx = 1), dy = 0..3
)

PALETTES: list[tuple[str, list[tuple[int, int, int]]]] = [
    ("Nebula", [(95, 125, 255), (170, 105, 255), (80, 235, 255), (255, 140, 220)]),
    ("Ember", [(255, 95, 55), (255, 165, 60), (255, 220, 115), (255, 110, 130)]),
    ("Aurora", [(45, 235, 165), (70, 195, 255), (150, 255, 140), (130, 130, 255)]),
    ("Sakura", [(255, 130, 175), (255, 195, 215), (195, 145, 255), (255, 235, 240)]),
    ("Mono", [(150, 165, 185), (200, 210, 225), (240, 245, 255), (120, 135, 155)]),
]

# Celestial Pentatonic / Lydian frequencies (Hz)
SCALE_HZ = [220.0, 246.94, 293.66, 329.63, 369.99, 440.0, 493.88, 587.33, 659.25, 739.99, 880.0]
SPARKS = " ▁▂▃▄▅▆▇█"
MOUSE_RE = re.compile(r"\x1b\[<(\d{1,3});(\d{1,4});(\d{1,4})([Mm])")
CSI_RE = re.compile(r"\x1b(?:\[[0-9;?<=>]*[@-~]|O[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))")
TRUSTED_BIN_DIRS = ("/usr/bin", "/bin", "/usr/local/bin")


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    color: tuple[int, int, int]
    life: float = 1.0
    decay: float = 0.0008
    trail: list[tuple[float, float]] | None = None

    def __post_init__(self) -> None:
        if self.trail is None:
            self.trail = []


@dataclass
class Star:
    x: float
    y: float
    mass: float
    phase: float = 0.0
    orbit_r: float = 0.0
    orbit_speed: float = 0.0
    cx: float = 0.0
    cy: float = 0.0
    lissajous: bool = False


@dataclass
class Ripple:
    x: float
    y: float
    r: float
    max_r: float
    color: tuple[int, int, int]


def _resolve_safe_binary(name: str) -> str | None:
    """Resolve an audio binary safely, preferring trusted system paths and rejecting CWD hijacks."""
    for d in TRUSTED_BIN_DIRS:
        candidate = os.path.join(d, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    found = shutil.which(name)
    if not found:
        return None
    real = os.path.realpath(found)
    try:
        if os.path.dirname(real) == os.path.realpath(os.getcwd()):
            return None
    except OSError:
        return None
    return real


class AmbientSynth:
    """Zero-dependency real-time stereo spatial synthesizer with pre-baked shimmer & echo."""

    def __init__(self, rate: int = 22050) -> None:
        self.rate = rate
        self.enabled = True
        self.available = False
        self.drone_on = False
        self.meter_l = 0.0
        self.meter_r = 0.0
        self._voices: list[list[int]] = []  # [note_idx, cursor, gain_l_q8, gain_r_q8]
        self._notes: list[list[int]] = []
        self._lock = threading.Lock()
        self._stop = False
        self._proc: subprocess.Popen[bytes] | None = None
        self._last_trigger = 0.0
        self._precompute_notes()
        self._start_backend()

    def _precompute_notes(self) -> None:
        n_samples = int(self.rate * 1.25)
        attack = max(1, int(self.rate * 0.012))
        delay1 = int(self.rate * 0.21)
        delay2 = int(self.rate * 0.42)
        sin = math.sin
        exp = math.exp
        inv_rate = 1.0 / self.rate
        two_pi = 2.0 * math.pi

        for freq in SCALE_HZ:
            w1 = two_pi * freq
            w2 = two_pi * (freq * 2.0)
            w3 = two_pi * (freq * 1.4983)  # Warm fifth shimmer
            raw = [0.0] * n_samples
            for i in range(n_samples):
                t = i * inv_rate
                env = (i / attack) if i < attack else 1.0
                val = env * (
                    0.66 * sin(w1 * t) * exp(-2.7 * t)
                    + 0.21 * sin(w2 * t) * exp(-4.8 * t)
                    + 0.13 * sin(w3 * t) * exp(-3.6 * t)
                )
                if i >= delay1:
                    val += 0.26 * raw[i - delay1]
                if i >= delay2:
                    val += 0.12 * raw[i - delay2]
                raw[i] = val
            self._notes.append([int(v * 9200) for v in raw])

    def _start_backend(self) -> None:
        cmds: list[list[str]] = []
        paplay = _resolve_safe_binary("paplay")
        if paplay:
            cmds.append([paplay, "--raw", f"--rate={self.rate}", "--format=s16le", "--channels=2", "--latency-msec=45"])
        aplay = _resolve_safe_binary("aplay")
        if aplay:
            cmds.append([aplay, "-q", "-t", "raw", "-f", "S16_LE", "-c", "2", "-r", str(self.rate), "--buffer-size=1024"])

        for cmd in cmds:
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    shell=False,
                    close_fds=True,
                )
                time.sleep(0.025)
                if proc.poll() is None:
                    self._proc = proc
                    self.available = True
                    threading.Thread(target=self._audio_loop, daemon=True).start()
                    return
            except OSError:
                continue

    def pluck(self, note_idx: int, pan: float = 0.5, amp: float = 0.85) -> None:
        pan = max(0.05, min(0.95, pan))
        gl = math.sqrt(1.0 - pan) * amp
        gr = math.sqrt(pan) * amp
        self.meter_l = min(1.0, self.meter_l + gl * 0.45)
        self.meter_r = min(1.0, self.meter_r + gr * 0.45)

        if not self.enabled or not self.available:
            return
        now = time.perf_counter()
        if now - self._last_trigger < 0.028:
            return
        self._last_trigger = now
        idx = note_idx % len(self._notes)
        with self._lock:
            if len(self._voices) >= 14:
                self._voices.pop(0)
            self._voices.append([idx, 0, int(gl * 256), int(gr * 256)])

    def _audio_loop(self) -> None:
        frames = 512
        buf = array.array("h", [0] * (frames * 2))
        notes = self._notes
        n_len = len(notes[0])
        drone_p1 = 0.0
        drone_p2 = 0.0
        drone_p3 = 0.0
        inc1 = 2.0 * math.pi * 110.0 / self.rate
        inc2 = 2.0 * math.pi * 164.81 / self.rate
        inc3 = 2.0 * math.pi * 0.18 / self.rate
        sin = math.sin

        while not self._stop and self._proc and self._proc.stdin:
            with self._lock:
                voices = self._voices
                has_audio = self.enabled and (bool(voices) or self.drone_on)
                if not has_audio:
                    for i in range(frames * 2):
                        buf[i] = 0
                else:
                    for i in range(frames):
                        sl = 0
                        sr = 0
                        if self.drone_on:
                            lfo = 0.65 + 0.35 * sin(drone_p3)
                            d1 = int(sin(drone_p1) * 1500 * lfo)
                            d2 = int(sin(drone_p2) * 1100 * lfo)
                            sl += d1 + (d2 >> 1)
                            sr += (d1 >> 1) + d2
                            drone_p1 += inc1
                            drone_p2 += inc2
                            drone_p3 += inc3

                        for v in voices:
                            cur = v[1]
                            if cur < n_len:
                                s = notes[v[0]][cur]
                                sl += (s * v[2]) >> 8
                                sr += (s * v[3]) >> 8
                                v[1] = cur + 1

                        buf[i * 2] = 32760 if sl > 32760 else (-32760 if sl < -32760 else sl)
                        buf[i * 2 + 1] = 32760 if sr > 32760 else (-32760 if sr < -32760 else sr)

                    self._voices = [v for v in voices if v[1] < n_len]
                    drone_p1 %= 2.0 * math.pi
                    drone_p2 %= 2.0 * math.pi
                    drone_p3 %= 2.0 * math.pi

            try:
                self._proc.stdin.write(buf.tobytes())
                self._proc.stdin.flush()
            except (BrokenPipeError, OSError):
                self.available = False
                break

    def close(self) -> None:
        self._stop = True
        proc = self._proc
        self._proc = None
        if proc:
            try:
                if proc.stdin:
                    proc.stdin.close()
                proc.terminate()
                proc.wait(timeout=0.25)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=0.1)
                except OSError:
                    pass
            except OSError:
                pass


class AetherApp:
    def __init__(self) -> None:
        cols, rows = shutil.get_terminal_size((100, 32))
        self.cols = max(20, cols)
        self.rows = max(6, rows)
        self.canvas_rows = max(4, self.rows - 2)
        self.sw = self.cols * 2
        self.sh = self.canvas_rows * 4
        self._resize_pending = False

        self.palette_idx = 0
        self.scene_idx = 1
        self.scene_names = {
            1: "Binary Waltz",
            2: "Spiral Nebula",
            3: "Zen Rain",
            4: "Event Horizon",
            5: "Lissajous Loom",
        }

        self.particles: list[Particle] = []
        self.stars: list[Star] = []
        self.ripples: list[Ripple] = []
        self.bg_stars: list[tuple[int, int, float]] = []

        self.grav_mult = 1.0
        self.strings_on = True
        self.string_xs: list[float] = []
        self.string_glow: list[float] = []

        self.mouse_pos: tuple[float, float] | None = None
        self.mouse_active_until = 0.0

        self.focus_active = False
        self.focus_end = 0.0
        self.paused = False
        self.show_help = False
        self.running = True
        self.tick = 0.0

        self.synth = AmbientSynth()
        self._rebuild_layout()
        self.load_scene(1)

    def _rebuild_layout(self) -> None:
        count = min(len(SCALE_HZ), max(5, self.cols // 13))
        margin = self.sw * 0.12
        span = max(1.0, self.sw - 2 * margin)
        self.string_xs = [margin + span * i / max(1, count - 1) for i in range(count)]
        self.string_glow = [0.0 for _ in range(count)]
        rng = random.Random(42)
        n_bg = max(35, (self.cols * self.canvas_rows) // 38)
        self.bg_stars = [
            (rng.randrange(0, max(1, self.sw)), rng.randrange(0, max(1, self.sh)), rng.uniform(0, 6.28))
            for _ in range(n_bg)
        ]

    def _rand_color(self) -> tuple[int, int, int]:
        return random.choice(PALETTES[self.palette_idx][1])

    def add_ripple(self, x: float, y: float, max_r: float = 38.0) -> None:
        self.ripples.append(Ripple(x, y, 2.0, max_r, self._rand_color()))
        if len(self.ripples) > 10:
            self.ripples.pop(0)

    def load_scene(self, idx: int) -> None:
        self.scene_idx = idx
        self.particles.clear()
        self.stars.clear()
        self.ripples.clear()
        cx, cy = self.sw * 0.5, self.sh * 0.5
        self.add_ripple(cx, cy, min(self.sw, self.sh) * 0.35)

        if idx == 1:  # Binary Waltz
            r = min(self.sw, self.sh) * 0.16
            self.stars = [
                Star(cx - r, cy, mass=190.0, phase=0.0, orbit_r=r, orbit_speed=0.85, cx=cx, cy=cy),
                Star(cx + r, cy, mass=190.0, phase=math.pi, orbit_r=r, orbit_speed=0.85, cx=cx, cy=cy),
            ]
            self.spawn_ring(cx, cy, count=210, radius=min(self.sw, self.sh) * 0.32, speed=2.1)
        elif idx == 2:  # Spiral Nebula
            self.stars = [Star(cx, cy, mass=320.0, cx=cx, cy=cy)]
            for i in range(250):
                angle = (i / 250.0) * math.pi * 6.0
                dist = 8.0 + (i / 250.0) * (min(self.sw, self.sh) * 0.44)
                px = cx + math.cos(angle) * dist
                py = cy + math.sin(angle) * dist
                v = math.sqrt(320.0 / max(10.0, dist)) * 0.92
                self.particles.append(
                    Particle(
                        px,
                        py,
                        -math.sin(angle) * v,
                        math.cos(angle) * v,
                        PALETTES[self.palette_idx][1][i % 4],
                        life=1.0,
                        decay=0.00018,
                    )
                )
        elif idx == 3:  # Zen Rain
            self.stars = []
            for _ in range(160):
                self.particles.append(
                    Particle(
                        random.uniform(0, self.sw),
                        random.uniform(0, self.sh),
                        random.uniform(0.35, 0.75),
                        random.uniform(0.85, 1.7),
                        self._rand_color(),
                        life=random.uniform(0.5, 1.0),
                        decay=0.0,
                    )
                )
        elif idx == 4:  # Event Horizon
            self.stars = [Star(cx, cy, mass=520.0, cx=cx, cy=cy)]
            self.spawn_ring(cx, cy, count=250, radius=min(self.sw, self.sh) * 0.28, speed=2.85)
        elif idx == 5:  # Lissajous Loom
            r = min(self.sw, self.sh) * 0.28
            self.stars = [
                Star(cx, cy, mass=240.0, phase=0.0, orbit_r=r, orbit_speed=0.75, cx=cx, cy=cy, lissajous=True),
                Star(cx, cy, mass=240.0, phase=math.pi * 0.5, orbit_r=r, orbit_speed=0.75, cx=cx, cy=cy, lissajous=True),
            ]
            self.spawn_ring(cx, cy, count=210, radius=min(self.sw, self.sh) * 0.26, speed=1.9)

    def spawn_ring(self, cx: float, cy: float, count: int, radius: float, speed: float) -> None:
        for i in range(count):
            a = (2.0 * math.pi * i) / count + random.uniform(-0.05, 0.05)
            r = radius * random.uniform(0.75, 1.2)
            px = cx + math.cos(a) * r
            py = cy + math.sin(a) * r
            self.particles.append(
                Particle(
                    px,
                    py,
                    -math.sin(a) * speed * random.uniform(0.85, 1.15),
                    math.cos(a) * speed * random.uniform(0.85, 1.15),
                    self._rand_color(),
                    life=1.0,
                    decay=0.00022,
                )
            )

    def burst(self, x: float, y: float, count: int = 55, ripple: bool = True) -> None:
        if ripple:
            self.add_ripple(x, y, max_r=min(self.sw, self.sh) * 0.28)
        for _ in range(count):
            a = random.uniform(0, 2.0 * math.pi)
            s = random.uniform(0.7, 3.5)
            self.particles.append(
                Particle(
                    x,
                    y,
                    math.cos(a) * s,
                    math.sin(a) * s,
                    self._rand_color(),
                    life=1.0,
                    decay=random.uniform(0.0018, 0.0055),
                )
            )
        if len(self.particles) > 450:
            self.particles = self.particles[-450:]
        pan = x / max(1.0, float(self.sw))
        self.synth.pluck(random.randrange(3, 9), pan=pan, amp=0.9)

    def cycle_palette(self) -> None:
        self.palette_idx = (self.palette_idx + 1) % len(PALETTES)
        cols = PALETTES[self.palette_idx][1]
        for i, p in enumerate(self.particles):
            p.color = cols[i % len(cols)]
        self.add_ripple(self.sw * 0.5, self.sh * 0.5, min(self.sw, self.sh) * 0.3)

    def toggle_focus(self) -> None:
        if self.focus_active:
            self.focus_active = False
        else:
            self.focus_active = True
            self.focus_end = time.time() + 25 * 60
            self.add_ripple(self.sw * 0.5, self.sh * 0.5, min(self.sw, self.sh) * 0.25)
            self.synth.pluck(7, pan=0.5, amp=0.95)

    def handle_resize(self) -> None:
        self._resize_pending = False
        raw_cols, raw_rows = shutil.get_terminal_size((100, 32))
        cols = max(20, raw_cols)
        rows = max(6, raw_rows)
        if cols != self.cols or rows != self.rows:
            self.cols, self.rows = cols, rows
            self.canvas_rows = max(4, self.rows - 2)
            self.sw = self.cols * 2
            self.sh = self.canvas_rows * 4
            self._rebuild_layout()
            for s in self.stars:
                s.cx, s.cy = self.sw * 0.5, self.sh * 0.5

    def step(self, dt: float) -> None:
        self.synth.meter_l = max(0.0, self.synth.meter_l - dt * 2.2)
        self.synth.meter_r = max(0.0, self.synth.meter_r - dt * 2.2)
        if self.synth.drone_on and self.synth.enabled:
            self.synth.meter_l = max(self.synth.meter_l, 0.18 + 0.08 * math.sin(self.tick * 1.5))
            self.synth.meter_r = max(self.synth.meter_r, 0.18 + 0.08 * math.cos(self.tick * 1.5))

        if self.paused:
            return
        self.tick += dt
        now = time.perf_counter()

        # Update expanding ripples
        next_ripples: list[Ripple] = []
        for rp in self.ripples:
            rp.r += dt * 55.0
            if rp.r < rp.max_r:
                next_ripples.append(rp)
        self.ripples = next_ripples

        # Update orbiting / Lissajous stars
        for s in self.stars:
            if s.orbit_r > 0:
                s.phase += s.orbit_speed * dt
                if s.lissajous:
                    s.x = s.cx + math.sin(s.phase * 2.0) * s.orbit_r * 1.25
                    s.y = s.cy + math.sin(s.phase * 3.0) * s.orbit_r * 0.65
                else:
                    s.x = s.cx + math.cos(s.phase) * s.orbit_r
                    s.y = s.cy + math.sin(s.phase) * s.orbit_r * 0.65

        for i in range(len(self.string_glow)):
            if self.string_glow[i] > 0:
                self.string_glow[i] = max(0.0, self.string_glow[i] - dt * 2.5)

        if self.scene_idx != 3 and len(self.particles) < 160 and random.random() < 0.4:
            a = random.uniform(0, 2.0 * math.pi)
            r = min(self.sw, self.sh) * 0.32
            cx, cy = self.sw * 0.5, self.sh * 0.5
            self.particles.append(
                Particle(
                    cx + math.cos(a) * r,
                    cy + math.sin(a) * r,
                    -math.sin(a) * 2.1,
                    math.cos(a) * 2.1,
                    self._rand_color(),
                    life=1.0,
                    decay=0.00026,
                )
            )

        mouse_pull = self.mouse_pos if now < self.mouse_active_until else None
        alive: list[Particle] = []
        step_scale = dt * 32.0
        g_mult = self.grav_mult

        for p in self.particles:
            old_x = p.x
            if p.trail is None:
                p.trail = []
            p.trail.append((p.x, p.y))
            if len(p.trail) > 4:
                p.trail.pop(0)

            if self.scene_idx == 3 and not self.stars and mouse_pull is None:
                p.vx = (0.48 + 0.28 * math.sin(self.tick * 0.9 + p.y * 0.04)) * g_mult
            else:
                for s in self.stars:
                    dx = s.x - p.x
                    dy = s.y - p.y
                    d2 = dx * dx + dy * dy + 36.0
                    inv_d = 1.0 / math.sqrt(d2)
                    force = ((s.mass * g_mult) / d2) * step_scale
                    p.vx += dx * inv_d * force
                    p.vy += dy * inv_d * force

            if mouse_pull is not None:
                dx = mouse_pull[0] - p.x
                dy = mouse_pull[1] - p.y
                d2 = dx * dx + dy * dy + 28.0
                inv_d = 1.0 / math.sqrt(d2)
                force = (300.0 / d2) * step_scale
                p.vx += dx * inv_d * force
                p.vy += dy * inv_d * force

            sp2 = p.vx * p.vx + p.vy * p.vy
            if sp2 > 22.0:
                scale = math.sqrt(22.0 / sp2)
                p.vx *= scale
                p.vy *= scale

            p.x += p.vx * step_scale * 0.42
            p.y += p.vy * step_scale * 0.42
            p.life -= p.decay * step_scale

            if self.scene_idx == 3:
                if p.y >= self.sh:
                    p.y -= self.sh
                    p.trail.clear()
                if p.x >= self.sw:
                    p.x -= self.sw
                    p.trail.clear()
                elif p.x < 0:
                    p.x += self.sw
                    p.trail.clear()
            else:
                if p.x < -30 or p.x > self.sw + 30 or p.y < -30 or p.y > self.sh + 30:
                    p.life -= 0.04

            # Check stereo spatial harp string crossings
            if self.strings_on and abs(p.x - old_x) < 12.0:
                lo, hi = (old_x, p.x) if old_x < p.x else (p.x, old_x)
                for idx, sx in enumerate(self.string_xs):
                    if lo <= sx < hi and 0 <= p.y < self.sh:
                        if self.string_glow[idx] < 0.35:
                            pan = sx / max(1.0, float(self.sw))
                            self.synth.pluck(idx % len(SCALE_HZ), pan=pan, amp=0.78)
                        self.string_glow[idx] = 1.0

            if p.life > 0.04:
                alive.append(p)

        self.particles = alive

        if self.focus_active and time.time() >= self.focus_end:
            self.focus_active = False
            self.add_ripple(self.sw * 0.5, self.sh * 0.5, min(self.sw, self.sh) * 0.45)
            for ni in (0, 3, 5, 8):
                self.synth.pluck(ni, pan=0.5, amp=0.95)

    def render_frame(self) -> str:
        w, h = self.cols, self.canvas_rows
        sw, sh = self.sw, self.sh
        grid = [[0] * w for _ in range(h)]
        colors: list[list[tuple[int, int, int] | None]] = [[None] * w for _ in range(h)]

        # 0. Subtle twinkling deep-space starfield
        for bx, by, phase in self.bg_stars:
            if 0 <= bx < sw and 0 <= by < sh:
                tw = 0.5 + 0.5 * math.sin(self.tick * 1.4 + phase)
                if tw > 0.25:
                    cx, cy = bx >> 1, by >> 2
                    grid[cy][cx] |= BRAILLE_MAP[bx & 1][by & 3]
                    v = int(32 + 48 * tw)
                    colors[cy][cx] = (v, int(v * 1.08), min(255, int(v * 1.35)))

        # 1. Draw Harmonic Harp Strings
        if self.strings_on:
            for idx, sx in enumerate(self.string_xs):
                ix = int(sx)
                if 0 <= ix < sw:
                    cx = ix >> 1
                    dx = ix & 1
                    glow = self.string_glow[idx]
                    base_v = int(38 + 215 * glow)
                    sc = (
                        min(255, int(base_v * 0.85 + 40 * glow)),
                        min(255, int(base_v * 0.92 + 30 * glow)),
                        min(255, base_v + 25),
                    )
                    for py in range(0, sh, 2 if glow < 0.2 else 1):
                        cy = py >> 2
                        grid[cy][cx] |= BRAILLE_MAP[dx][py & 3]
                        colors[cy][cx] = sc

        # 2. Expanding Shockwave Ripples
        for rp in self.ripples:
            fade = max(0.0, 1.0 - (rp.r / rp.max_r))
            rc = (int(rp.color[0] * fade), int(rp.color[1] * fade), int(rp.color[2] * fade))
            steps = max(24, int(rp.r * 2.2))
            for i in range(steps):
                a = (2.0 * math.pi * i) / steps
                px = int(rp.x + math.cos(a) * rp.r)
                py = int(rp.y + math.sin(a) * rp.r)
                if 0 <= px < sw and 0 <= py < sh:
                    cx, cy = px >> 1, py >> 2
                    grid[cy][cx] |= BRAILLE_MAP[px & 1][py & 3]
                    colors[cy][cx] = rc

        # 3. Optional Breathing / Focus Ring in center
        if self.focus_active:
            breath = 0.5 + 0.5 * math.sin(self.tick * (2.0 * math.pi / 8.0))
            rad = min(sw, sh) * (0.12 + 0.06 * breath)
            rcx, rcy = sw * 0.5, sh * 0.5
            ring_col = (95, 210, 195)
            steps = 76
            for i in range(steps):
                a = (2.0 * math.pi * i) / steps
                px = int(rcx + math.cos(a) * rad)
                py = int(rcy + math.sin(a) * rad)
                if 0 <= px < sw and 0 <= py < sh:
                    cx, cy = px >> 1, py >> 2
                    grid[cy][cx] |= BRAILLE_MAP[px & 1][py & 3]
                    colors[cy][cx] = ring_col

        # 4. Draw Particle Trails & Heads (additive brightening)
        for p in self.particles:
            r, g, b = p.color
            fade = max(0.25, min(1.0, p.life))
            if p.trail:
                n_tr = len(p.trail)
                for ti, (tx, ty) in enumerate(p.trail):
                    ix, iy = int(tx), int(ty)
                    if 0 <= ix < sw and 0 <= iy < sh:
                        cx, cy = ix >> 1, iy >> 2
                        grid[cy][cx] |= BRAILLE_MAP[ix & 1][iy & 3]
                        tf = fade * (0.28 + 0.45 * (ti / n_tr))
                        tc = (int(r * tf), int(g * tf), int(b * tf))
                        prev = colors[cy][cx]
                        if prev is None:
                            colors[cy][cx] = tc
                        else:
                            colors[cy][cx] = (
                                min(255, max(prev[0], tc[0]) + 14),
                                min(255, max(prev[1], tc[1]) + 14),
                                min(255, max(prev[2], tc[2]) + 14),
                            )

            ix, iy = int(p.x), int(p.y)
            if 0 <= ix < sw and 0 <= iy < sh:
                cx, cy = ix >> 1, iy >> 2
                grid[cy][cx] |= BRAILLE_MAP[ix & 1][iy & 3]
                hc = (min(255, int(r * fade + 48)), min(255, int(g * fade + 48)), min(255, int(b * fade + 48)))
                prev = colors[cy][cx]
                if prev is None:
                    colors[cy][cx] = hc
                else:
                    colors[cy][cx] = (
                        min(255, max(prev[0], hc[0]) + 30),
                        min(255, max(prev[1], hc[1]) + 30),
                        min(255, max(prev[2], hc[2]) + 30),
                    )

        # Star overlay cells
        star_cells: dict[tuple[int, int], str] = {}
        pulse = 0.5 + 0.5 * math.sin(self.tick * 4.0)
        repel = self.grav_mult < 0
        for s in self.stars:
            scx, scy = int(s.x) >> 1, int(s.y) >> 2
            if 0 <= scx < w and 0 <= scy < h:
                star_cells[(scx, scy)] = "◌" if repel else ("✦" if pulse > 0.35 else "✧")

        out_lines: list[str] = ["\x1b[?2026h\x1b[H"]

        # Top minimal bar with stereo live meter & gravity multiplier
        pal_name = PALETTES[self.palette_idx][0]
        scene_name = self.scene_names[self.scene_idx]
        ml = SPARKS[min(8, int(self.synth.meter_l * 8.5))]
        mr = SPARKS[min(8, int(self.synth.meter_r * 8.5))]
        drone_tag = "+PAD" if self.synth.drone_on else ""
        if not self.synth.available:
            snd_label = "♪ N/A"
        elif not self.synth.enabled:
            snd_label = "♪ MUTE"
        else:
            snd_label = f"♪{drone_tag} {ml}{mr}"

        focus_str = ""
        if self.focus_active:
            rem = max(0, int(self.focus_end - time.time()))
            breath_word = "inhale" if math.cos(self.tick * (2.0 * math.pi / 8.0)) > 0 else "exhale"
            focus_str = f"  │  ◎ {rem // 60:02d}:{rem % 60:02d} ({breath_word})"

        grav_str = f"G:{self.grav_mult:+.1f}x"
        left_top = f" ✦ A E T H E R   {scene_name} · {pal_name}{focus_str}"
        right_top = f"{grav_str}  │  {snd_label}  │  {len(self.particles):3d} pts "
        pad = max(1, w - len(left_top) - len(right_top))
        top_bar = (
            f"\x1b[38;2;185;200;230m\x1b[48;2;13;16;24m"
            f"{left_top}{' ' * pad}{right_top}"[:w]
            + "\x1b[0m"
        )
        out_lines.append(top_bar + "\r\n")

        star_col = "\x1b[38;2;130;225;255m" if repel else "\x1b[38;2;255;242;185m"
        for y in range(h):
            row_parts: list[str] = []
            last_c: tuple[int, int, int] | None = None
            g_row = grid[y]
            c_row = colors[y]
            for x in range(w):
                if (x, y) in star_cells:
                    row_parts.append(f"{star_col}{star_cells[(x, y)]}")
                    last_c = None
                    continue
                bits = g_row[x]
                if bits == 0:
                    row_parts.append(" ")
                else:
                    c = c_row[x] or (200, 210, 255)
                    if c != last_c:
                        row_parts.append(f"\x1b[38;2;{c[0]};{c[1]};{c[2]}m")
                        last_c = c
                    row_parts.append(chr(0x2800 + bits))
            row_parts.append("\x1b[0m\x1b[K")
            out_lines.append("".join(row_parts) + "\r\n")

        if self.show_help:
            hint = " Drag: Attract │ R-Click/W: Add Star │ Scroll/+/-: Gravity (neg=repel!) │ D: Pad Drone │ 1-5: Scenes │ F: Focus │ M: Mute │ Q: Quit "
        else:
            hint = " [1-5] Scene  [Space] Supernova  [Drag/Scroll] Gravity  [D] Drone  [S] Harp  [P] Palette  [F] Focus  [M] Mute  [?] Help  [Q] Quit "
        hint_trimmed = hint[:w].ljust(w)
        out_lines.append(f"\x1b[38;2;125;140;168m\x1b[48;2;13;16;24m{hint_trimmed}\x1b[0m\x1b[?2026l")

        return "".join(out_lines)

    def handle_input(self, data: str) -> None:
        mouse_events = 0
        for m in MOUSE_RE.finditer(data):
            mouse_events += 1
            if mouse_events > 16:
                break
            btn = int(m.group(1))
            mx = int(m.group(2)) - 1
            my = int(m.group(3)) - 2
            state = m.group(4)

            sx = max(0.0, min(float(self.sw - 1), mx * 2.0 + 1.0))
            sy = max(0.0, min(float(self.sh - 1), my * 4.0 + 2.0))

            if state == "M":
                if btn in (0, 32):  # Left click or drag
                    self.mouse_pos = (sx, sy)
                    self.mouse_active_until = time.perf_counter() + 0.35
                    self.burst(sx, sy, count=28 if btn == 0 else 4, ripple=(btn == 0))
                elif btn == 2:  # Right click adds star
                    if len(self.stars) >= 5:
                        self.stars.pop(0)
                    self.stars.append(Star(sx, sy, mass=220.0, cx=sx, cy=sy))
                    self.add_ripple(sx, sy, 32.0)
                    self.synth.pluck(5, pan=sx / max(1.0, float(self.sw)), amp=0.9)
                elif btn == 64:  # Wheel up
                    self.grav_mult = min(3.0, round(self.grav_mult + 0.2, 1))
                elif btn == 65:  # Wheel down
                    self.grav_mult = max(-1.6, round(self.grav_mult - 0.2, 1))

        # Remove all mouse & CSI/SS3 escape sequences so tail bytes never trigger accidental commands
        cleaned = CSI_RE.sub("", MOUSE_RE.sub("", data))
        if not cleaned:
            return

        # Bound processed keys per frame to resist accidental large clipboard pastes
        for ch in cleaned[:16]:
            if ch == "\x1b":
                self.running = False
                return

            low = ch.lower()
            if low in ("q", "\x03"):
                self.running = False
                return
            elif low in ("1", "2", "3", "4", "5"):
                self.load_scene(int(low))
            elif ch == " ":
                self.burst(self.sw * 0.5, self.sh * 0.5, count=75, ripple=True)
            elif low == "p":
                self.cycle_palette()
            elif low == "s":
                self.strings_on = not self.strings_on
            elif low == "m":
                self.synth.enabled = not self.synth.enabled
            elif low == "d":
                self.synth.drone_on = not self.synth.drone_on
            elif low == "f":
                self.toggle_focus()
            elif ch in ("+", "="):
                self.grav_mult = min(3.0, round(self.grav_mult + 0.2, 1))
            elif ch in ("-", "_"):
                self.grav_mult = max(-1.6, round(self.grav_mult - 0.2, 1))
            elif low == "0":
                self.grav_mult = 1.0
            elif low == "w":
                sx = random.uniform(self.sw * 0.2, self.sw * 0.8)
                sy = random.uniform(self.sh * 0.2, self.sh * 0.8)
                if len(self.stars) >= 5:
                    self.stars.pop(0)
                self.stars.append(Star(sx, sy, mass=220.0, cx=sx, cy=sy))
                self.add_ripple(sx, sy, 32.0)
                self.synth.pluck(7, pan=sx / max(1.0, float(self.sw)), amp=0.85)
            elif low == "c":
                self.particles.clear()
            elif low == "k":
                self.paused = not self.paused
            elif ch in ("?", "h", "H"):
                self.show_help = not self.show_help

    def _flag_resize(self, *_args: object) -> None:
        self._resize_pending = True

    def _flag_stop(self, *_args: object) -> None:
        self.running = False

    def run(self) -> None:
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            print("AETHER requires an interactive terminal (TTY). Run `python3 aether.py` in your terminal.")
            return

        fd = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd)
        signal.signal(signal.SIGWINCH, self._flag_resize)
        signal.signal(signal.SIGTERM, self._flag_stop)
        signal.signal(signal.SIGHUP, self._flag_stop)

        try:
            tty.setcbreak(fd)
            sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[?1000h\x1b[?1002h\x1b[?1006h\x1b[2J")
            sys.stdout.flush()

            last_t = time.perf_counter()
            target_dt = 1.0 / 36.0

            while self.running:
                now = time.perf_counter()
                dt = min(0.08, now - last_t)
                last_t = now

                if self._resize_pending:
                    self.handle_resize()
                self.step(dt)
                sys.stdout.write(self.render_frame())
                sys.stdout.flush()

                elapsed = time.perf_counter() - now
                wait = max(0.001, target_dt - elapsed)
                try:
                    rlist, _, _ = select.select([fd], [], [], wait)
                except InterruptedError:
                    continue
                if rlist:
                    raw = os.read(fd, 1024).decode("utf-8", errors="ignore")
                    self.handle_input(raw)
        finally:
            self.synth.close()
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
            sys.stdout.write("\x1b[?1006l\x1b[?1002l\x1b[?1000l\x1b[?25h\x1b[?1049l\x1b[0m")
            sys.stdout.flush()


def run_self_test() -> None:
    t0 = time.perf_counter()
    app = AetherApp()
    # Test input sanitizer against multi-byte CSI sequences & paste flood
    app.handle_input("\x1b[1;5C\x1b[15~p" + (" " * 50))
    for _ in range(15):
        app.step(1.0 / 30.0)
    frame = app.render_frame()
    app.synth.close()
    dt_ms = (time.perf_counter() - t0) * 1000
    if len(frame) <= 500:
        raise RuntimeError("Rendered frame unexpectedly empty")
    print(f"AETHER hardened self-test OK — init+15 frames in {dt_ms:.1f}ms, {len(frame)} bytes, {len(app.particles)} particles.")


if __name__ == "__main__":
    if "--test" in sys.argv:
        run_self_test()
    else:
        AetherApp().run()
