"""Falling pieces and tower sway (no Tk).

The tower swings like a flexible mast: the weaker the structure, the wider and
slower the swing, so timing a drop gets harder.  The swing is one smooth rhythm
that the player can learn to lead.  The wobble meter shows how close the weakest
joint is to giving way; when a landing fills it, the tower collapses there.

Only the top LIVE_FLOORS can wobble or fall.  Floors that drop below that are
locked into the foundation for good.  Perfect drops brace the tower and lower
the meter; close-to-perfect drops lower it by less.  The tower stands still until it has climbed past the city.

* Each joint (under each floor) has a strength that drops sharply as the
  contact area with the floor below shrinks.  Perfect drops make strong joints.
* Stress is the worst joint: too much load for its strength, or too much
  off-centre weight resting on it.
* Weak joints bend more than strong ones, so the tower flexes where it was
  built badly.
* Off-centre landings shake the tower; perfect landings calm it.
"""
import math
from dataclasses import dataclass

PERFECT_PX = 6
WOBBLY_AT = 0.6         # meter level that shows the warning

# ---- tuning ----
LIVE_FLOORS = 8         # floors that can still fall; the rest are foundation
SWAY_FROM_FLOOR = 20    # no sway up to here (street level and city skyline)
BRACE = 0.3             # meter removed by each perfect drop
GOOD_PX = 14            # "close to perfect": this near the centre of the floor below
GOOD_BRACE = 0.15       # meter removed by each close drop
GOOD_CALM = 0.8         # a close drop keeps this share of the swing
BRACE_LOSS = 0.05        # bracing worn away by each off-centre drop
COLLAPSE_AT = 1.0      # joint stress that fills the meter; higher = sturdier
MAX_SWAY = 55.0         # widest swing of the top floor, px each way
STRESS_SWAY = 48.0      # swing added by a fully stressed structure
HEIGHT_SWAY = 0.35      # swing added per floor, even in a perfect tower
SHAKE = 0.35            # extra swing per pixel of off-centre landing
CALM = 0.6              # a perfect landing keeps this share of the swing
SETTLE = 0.4            # how fast the swing returns to its resting size (1/s)
BASE_PERIOD = 2.0       # seconds per full swing for a short, solid tower
MAX_PERIOD = 4.5
CAPACITY = 80.0         # floors a full-contact joint holds (x Rules.stab_k)
PERFECT_BOND = 2.5      # extra strength for an aligned joint
MAX_LEAN = 20.0         # permanent tilt from off-centre weight, px
MIN_CONTACT = 0.35      # swaying floors always keep this share of a floor in contact


@dataclass(frozen=True)
class Structure:
    stress: float       # 0 solid .. 1 very weak
    rest_amp: float     # swing the tower settles to, px
    omega: float        # swing speed, rad/s
    lean: list          # resting tilt of each floor, px
    bend: list          # share of the top floor's swing that each floor gets
    meter: float = 0.0  # 0 safe .. 1 collapse
    break_at: int | None = None     # lowest joint that has given way
    raw: float = 0.0    # meter before bracing and capping


def overlap_ratio(x1, x2, w):
    """1.0 = exactly stacked, 0.0 = no contact."""
    return max(0.0, 1.0 - abs(x1 - x2) / w)


def is_perfect(dx):
    return abs(dx) <= PERFECT_PX


def live_section(building):
    """The floors that can still fall, and the x they are standing on."""
    first = building.locked
    base = building.floors[first - 1].x if first else building.base_x
    return building.floors[first:], base


def analyze(floors, base_x, w, k, relief=0.0):
    """Work out how this particular stack wants to move."""
    n = len(floors)
    if not n:
        return Structure(0.0, 0.0, math.tau / BASE_PERIOD, [], [])
    stress, total, break_at = 0.0, 0.0, None
    flex, tilt = [0.0] * n, [0.0] * n
    for i in range(n - 1, -1, -1):
        total += floors[i].x
        load = n - i
        support = floors[i - 1].x if i else base_x
        offset = abs(floors[i].x - support)
        full = w if i else w * 1.3              # the foundation is wider
        contact = max(0.35, min(1.0, (full - offset) / w))
        bond = PERFECT_BOND if offset <= PERFECT_PX else 1.0
        overload = load / (CAPACITY * k * contact ** 3 * bond)
        ecc = total / load - support            # weight above, off-centre
        limit = w * 0.5 * k * (1.0 if i else 1.6)
        joint = max(overload, abs(ecc) / limit)
        stress = max(stress, joint)
        if joint >= COLLAPSE_AT * (1.0 + relief):
            break_at = i                        # loop runs downward: keeps lowest
        flex[i] = load / n / contact ** 2
        tilt[i] = ecc * min(overload, 0.5)
    stress_raw = stress / COLLAPSE_AT
    meter = max(0.0, min(1.0, stress_raw - relief))
    stress = min(1.0, stress)

    lean, bend, x, b = [], [], 0.0, 0.0
    for i in range(n):
        x += tilt[i]
        b += flex[i]
        lean.append(max(-MAX_LEAN, min(MAX_LEAN, x)))
        bend.append(b)
    bend = [v / b for v in bend]

    rest = min(MAX_SWAY, STRESS_SWAY * stress)
    period = min(MAX_PERIOD, BASE_PERIOD + 1.8 * stress + 0.03 * n)
    return Structure(stress, rest, math.tau / period, lean, bend,
                     meter, break_at, stress_raw)


def sway_step(building, k, dt, wind=0.0, gust=0.0):
    """Update the meter and swing ``building`` forward by ``dt``.

    ``wind`` is the sideways push on the top floor in px; it bends the tower
    downwind, more at the top than at the base.  ``gust`` (0..1) is the wind's
    strength; the stronger it is, the less the tower swings back against it.
    """
    floors, count = building.floors, building.count
    live, base = live_section(building)
    s = analyze(live, base, building.floor_w, k, building.relief)
    ease = 1.0 - math.exp(-6.0 * dt)            # no jumps when floors are added
    # 0 inside the city, fading in over the three floors above it
    fade = max(0.0, min(1.0, (count - SWAY_FROM_FLOOR) / 3))
    rest, rate = 0.0, 3.0
    if fade and not building.done:
        rest = fade * min(MAX_SWAY, s.rest_amp + HEIGHT_SWAY * count)
        rate = SETTLE
    push = building.kick * (1.0 - math.exp(-5.0 * dt))     # ease in, don't snap
    building.kick -= push
    building.amp = max(0.0, min(MAX_SWAY, building.amp + push))
    building.amp += (rest - building.amp) * (1.0 - math.exp(-rate * dt))
    building.omega += (s.omega - building.omega) * ease
    building.phase = (building.phase + building.omega * dt) % math.tau
    swing = building.amp * math.sin(building.phase) * max(0.0, 1.0 - 1.3 * gust)
    locked = [0.0] * building.locked            # the foundation stays still
    for fl, lean, bend in zip(floors, locked + s.lean, locked + s.bend):
        fl.lean += (lean * fade - fl.lean) * ease
        fl.bend += (bend - fl.bend) * ease
        fl.u = fl.lean + fl.bend * (swing + wind * fade)   # still in the city
    keep_contact(building)
    building.ratio += (s.meter - building.ratio) * ease
    building.wobbly = not building.done and s.meter >= WOBBLY_AT


def keep_contact(building):
    """Joints bend, they never slide apart.

    Sway is worked out per floor, so on a sloppy stack two neighbours can swing
    far enough apart that a floor has nothing under it and seems to hover.  Walk
    up the tower and softly limit how far each floor sits from the one below:
    never beyond what was built (plus a little play), and never past
    MIN_CONTACT.  The limit eases in, so the swing slows to a stop at the edge
    of its support instead of hitting a wall.
    """
    w = building.floor_w
    prev, prev_x = building.base_x, building.base_x
    for fl in building.floors:
        built = abs(fl.x - prev_x)
        limit = min(w * 0.8, max(w * (1 - MIN_CONTACT), built + 8))
        knee = limit * 0.8
        rel = fl.x + fl.u - prev
        if abs(rel) > knee:
            soft = knee + (limit - knee) * math.tanh((abs(rel) - knee) / (limit - knee))
            fl.u = prev + math.copysign(soft, rel) - fl.x
        prev, prev_x = fl.x + fl.u, fl.x


def land_impact(building, dx, perfect, k):
    """React to a floor that has just been appended to ``building``.

    Returns True if the drop was good enough to brace the tower.
    """
    floors = building.floors
    # the meter as it stood before this floor arrived
    base = floors[building.locked - 1].x if building.locked else building.base_x
    before = analyze(floors[building.locked:-1], base, building.floor_w, k,
                     building.relief).meter
    building.locked = max(building.locked, building.count - LIVE_FLOORS)
    if len(floors) > 1:                         # ride on the old top floor
        new, old = floors[-1], floors[-2]
        new.u, new.lean, new.bend = old.u, old.lean, old.bend
    if perfect or abs(dx) <= GOOD_PX:
        amount, calm = (BRACE, CALM) if perfect else (GOOD_BRACE, GOOD_CALM)
        live, base = live_section(building)
        raw = analyze(live, base, building.floor_w, k).raw
        # brace enough that the meter really does end up lower than before
        building.relief = max(0.0, raw - max(0.0, before - amount))
        building.kick = -building.amp * (1.0 - calm)
        return True
    building.relief = max(0.0, building.relief - BRACE_LOSS)
    if building.count > SWAY_FROM_FLOOR:
        building.kick = abs(dx) * SHAKE
    return False


def fall_step(f, dt, g=1500.0):
    f.vy += g * dt
    f.y += f.vy * dt
    f.x += f.vx * dt
