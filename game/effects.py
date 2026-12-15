"""Juice: sparks, confetti, shockwaves, popups, screen shake. Pure state, no Tk."""
import math
import random
from dataclasses import dataclass
from .models import FLOOR_H, W

MAX_PARTICLES = 80      # hard ceiling, so no combo can flood the renderer

GOLD = ["#ffd700", "#fff2a0", "#ffb300", "#ffffff", "#ffe066"]
CONFETTI = ["#ff4d6d", "#4dd2ff", "#ffd700", "#7dff6b", "#c77dff", "#ffffff"]
COMBO_COL = ["#ffd700", "#ffb300", "#ff7b00", "#ff4d6d", "#c77dff", "#4dd2ff"]


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    color: str
    size: float
    kind: str = "spark"      # spark | star | conf | dust | gust | wisp
    gravity: float = 900.0


@dataclass
class Ring:
    x: float
    y: float
    r: float
    speed: float
    life: float
    max_life: float
    color: str
    width: float
    kind: str = "ring"       # ring | rays


@dataclass
class Popup:
    text: str
    x: float
    y: float
    life: float
    max_life: float
    color: str
    size: int


def _trim(s):
    """Over budget: the oldest particles make room for the newest."""
    del s.particles[:-MAX_PARTICLES]


def perfect_burst(s, x, y, combo):
    c = min(combo, 10)
    w = s.rules.floor_w
    for _ in range(20 + c * 2):
        a = random.uniform(math.pi, 2 * math.pi)          # upward fan
        sp = random.uniform(120, 420 + c * 30)
        life = random.uniform(0.5, 1.0)
        star = random.random() < 0.3
        s.particles.append(Particle(x + random.uniform(-w / 2, w / 2), y,
                                    math.cos(a) * sp, math.sin(a) * sp, life, life,
                                    random.choice(GOLD), random.uniform(3, 5),
                                    "star" if star else "spark"))
    _trim(s)
    if combo >= 3:
        confetti(s, x, y - FLOOR_H, 8 + c * 2)
    s.rings.append(Ring(x, y, 10, 340, 0.45, 0.45, "#ffd700", 5))
    s.rings.append(Ring(x, y, 4, 200, 0.60, 0.60, "#ffffff", 3))
    s.rings.append(Ring(x, y - FLOOR_H / 2, 0, 0, 0.40, 0.40, "#fff6b0", 3, "rays"))
    col = COMBO_COL[min(len(COMBO_COL) - 1, combo // 2)]
    px = max(100, min(W - 100, x))
    s.popups.append(Popup("PERFECT!", px, y - FLOOR_H - 24, 1.1, 1.1, col, 28))
    if combo >= 2:
        s.popups.append(Popup(f"COMBO x{combo}", px, y - FLOOR_H + 2, 1.1, 1.1, "#ffffff", 16))
    s.shake = max(s.shake, 4 + min(combo, 8) * 0.8)
    s.flash = 0.22 if combo % 5 == 0 else 0.12


ALIEN = ["#7dff6b", "#b8ff9e", "#4dd2ff", "#ffffff", "#c77dff"]
FIRE = ["#ff7b00", "#ffd700", "#ffffff", "#ff4d6d"]


def _sparks(s, x, y, n, colors, speed, spread=60, up=False):
    for _ in range(n):
        a = random.uniform(math.pi, 2 * math.pi) if up else random.uniform(0, 2 * math.pi)
        sp = random.uniform(*speed)
        life = random.uniform(0.4, 0.9)
        s.particles.append(Particle(x + random.uniform(-spread, spread), y,
                                    math.cos(a) * sp, math.sin(a) * sp, life, life,
                                    random.choice(colors), random.uniform(3, 5),
                                    "star" if random.random() < 0.25 else "spark"))


def ship_arrive(s, x, y):
    """The ship slams down: shockwaves and a spray of green sparks."""
    _sparks(s, x, y + 20, 26, ALIEN, (180, 520), spread=120)
    s.rings.append(Ring(x, y + 20, 20, 560, 0.7, 0.7, "#7dff6b", 6))
    s.rings.append(Ring(x, y + 20, 8, 320, 0.9, 0.9, "#c77dff", 4))
    _trim(s)


def ship_hit(s, x, y):
    """A floor placed under the ship: it takes a hit."""
    _sparks(s, x, y + 10, 20, FIRE, (150, 420), spread=90)
    s.rings.append(Ring(x, y + 10, 10, 300, 0.4, 0.4, "#ff7b00", 4))
    s.popups.append(Popup("HIT!", max(80, min(W - 80, x)), y - 70, 0.9, 0.9, "#ff7b00", 22))
    _trim(s)


def ship_destroyed(s, x, y, bonus):
    """The last hit: the ship is driven off in a burst of fire and confetti."""
    _sparks(s, x, y, 36, FIRE + ALIEN, (200, 620), spread=130)
    s.rings.append(Ring(x, y, 20, 600, 0.8, 0.8, "#ffd700", 7))
    s.rings.append(Ring(x, y, 10, 380, 1.0, 1.0, "#7dff6b", 4))
    s.rings.append(Ring(x, y, 0, 0, 0.5, 0.5, "#fff6b0", 3, "rays"))
    confetti(s, x, y - 20, 24)
    px = max(110, min(W - 110, x))
    s.popups.append(Popup(f"+{bonus}", px, y - 60, 1.6, 1.6, "#ffd700", 20))
    _trim(s)


def confetti(s, x, y, n):
    for _ in range(n):
        a = random.uniform(math.pi * 1.1, math.pi * 1.9)
        sp = random.uniform(200, 520)
        life = random.uniform(1.0, 1.8)
        s.particles.append(Particle(x, y, math.cos(a) * sp, math.sin(a) * sp, life, life,
                                    random.choice(CONFETTI), random.uniform(5, 9), "conf", 700))
    _trim(s)


def dust(s, x, y, n):
    for _ in range(n):
        life = random.uniform(0.35, 0.65)
        s.particles.append(Particle(x + random.uniform(-25, 25), y - 2,
                                    random.uniform(-70, 70), -random.uniform(10, 50),
                                    life, life, "#d8c9a8", random.uniform(3, 5), "dust", -40))
    _trim(s)


def wind(s, dt):
    """Curling streaks, cloud wisps and (near the ground) leaves on the wind."""
    strength = abs(s.wind)
    if strength < 0.08:
        return
    d = 1 if s.wind > 0 else -1

    def spawn(kind, rate, life, speed, size, colors, vy=0.0):
        if random.random() < dt * rate * strength:
            t = random.uniform(*life)
            s.particles.append(Particle(
                -40 if d > 0 else W + 40, random.uniform(50, 580) - s.cam_y,
                d * random.uniform(*speed) * (0.5 + strength), random.uniform(-vy, vy),
                t, t, random.choice(colors), random.uniform(*size), kind, 0.0))

    spawn("gust", 15, (0.7, 1.2), (380, 560), (1, 1.8), ("#ffffff", "#eaf2fb", "#cfe4fb"), 12)
    spawn("wisp", 2.5, (1.4, 2.2), (240, 340), (5, 8), ("#f4f8fc",))
    if s.building.count < 20:
        spawn("leaf", 4, (1.6, 2.4), (220, 340), (4, 7), ("#7cb342", "#c0a030", "#d9772b"), 45)
    _trim(s)


def update(s, dt):
    for p in s.particles:
        if p.kind in ("gust", "wisp", "leaf"):                        # carried by the wind
            p.x += p.vx * dt
            p.y += (p.vy + 10 * math.sin(p.life * 6 + p.x * 0.02)) * dt
            p.life -= dt
            continue
        p.vy += p.gravity * dt
        p.vx *= max(0.0, 1 - 1.5 * dt)
        p.x += p.vx * dt
        p.y += p.vy * dt
        p.life -= dt
    s.particles = [p for p in s.particles if p.life > 0]
    for r in s.rings:
        r.r += r.speed * dt
        r.life -= dt
    s.rings = [r for r in s.rings if r.life > 0]
    for q in s.popups:
        q.life -= dt
        q.y -= 30 * dt
    s.popups = [q for q in s.popups if q.life > 0]
    s.shake = 0.0 if s.shake < 0.2 else s.shake * math.exp(-9 * dt)
    s.flash = max(0.0, s.flash - dt)