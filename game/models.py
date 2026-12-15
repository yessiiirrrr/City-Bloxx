"""Game domain models: the pieces, buildings, rules and live city state.

These classes keep gameplay data together while leaving drawing and game rules
to the renderer and engine. Defaults preserve the compact constructors used by
the engine (for example, ``Building(x, width, palette, target)``).
"""
import math
from dataclasses import dataclass, field
from typing import List, Optional

W, H, GROUND, FLOOR_H = 480, 640, 580, 64


@dataclass
class Rules:
    floor_w: float
    min_overlap: float      # below this overlap the floor slides off (miss)
    stab_k: float           # bigger = more forgiving tower
    targets: Optional[List[int]]  # floors per building (city mode) or None
    lives: int = 3
    max_lives: int = 5
    perfect_tolerance: float = 6.0
    speed_start: float = 1.7
    speed_per_floor: float = 0.07
    speed_per_building: float = 0.12


RULES = {
    "classic": Rules(64, 0.25, 1.4, None),
    "city": Rules(64, 0.50, 1.0, [4, 6, 8, 10]),
}


@dataclass
class Floor:
    x: float                # centre x
    style: int = 0
    perfect: bool = False
    born: float = 0.0       # game time it landed (for squash/shine)
    amp: float = 0.0        # squash strength
    alignment: float = 0.0  # horizontal offset from the floor below, in pixels
    windows_lit: Optional[List[bool]] = None
    damaged: bool = False
    u: float = 0.0          # sway offset from x, in pixels (physics)
    lean: float = 0.0       # resting tilt part of u
    bend: float = 0.0       # share of the top floor's swing


@dataclass
class Building:
    base_x: float
    floor_w: float
    palette: int = 0
    target: Optional[int] = None
    floors: List[Floor] = field(default_factory=list)
    ratio: float = 0.0      # wobble meter 0..1 (1 = collapse)
    amp: float = 0.0        # current swing of the top floor, px
    kick: float = 0.0       # swing change from the last landing, still easing in
    locked: int = 0         # floors set into the foundation; they cannot fall
    relief: float = 0.0     # meter reduction earned by perfect drops
    phase: float = 0.0      # position in the swing, radians
    omega: float = 3.0      # swing speed, rad/s
    wobbly: bool = False    # computed from the load carried by each floor
    done: bool = False
    name: str = "Apartment"
    district: str = "Downtown"
    roof_style: str = "flat"
    condition: float = 1.0  # overall structural condition, 0..1
    residents: int = 0

    @property
    def base_w(self):
        return self.floor_w * 1.6

    @property
    def top_x(self):
        return self.floors[-1].x if self.floors else self.base_x

    @property
    def count(self):
        return len(self.floors)

    @property
    def remaining_floors(self):
        return max(0, self.target - self.count) if self.target is not None else None

    @property
    def progress(self):
        if self.target is None:
            return 0.0
        return min(1.0, self.count / self.target) if self.target else 1.0


@dataclass
class Crane:
    pivot_x: float
    pivot_y: float
    rope: float
    amp: float              # swing amplitude in radians
    speed: float            # radians/sec of the swing phase
    phase: float = 0.0
    direction: int = 1
    cable_length: float = 0.0
    load_style: int = 0
    load_attached: bool = False
    drift: float = 0.0      # sideways push on the hook from the wind, px
    slide: float = 0.0      # malfunction: how far the trolley has run along the jib, px

    def update(self, dt):
        self.phase += self.speed * dt

    @property
    def angular_velocity(self):
        return self.amp * self.speed * math.cos(self.phase)

    @property
    def angle(self):
        return self.amp * math.sin(self.phase)

    @property
    def hook(self):
        a = self.angle
        return (self.pivot_x + self.slide + self.rope * math.sin(a) + self.drift,
                self.pivot_y + self.rope * math.cos(a))


@dataclass
class Falling:
    x: float
    y: float                # top edge, world coords
    style: int = 0
    vx: float = 0.0
    vy: float = 0.0
    missed: bool = False
    rotation: float = 0.0
    spin: float = 0.0
    integrity: float = 1.0


@dataclass
class GameState:
    mode: str
    rules: Rules
    buildings: List[Building]
    crane: Crane
    status: str = "ready"   # ready | playing | paused | gameover | won
    score: int = 0
    best: int = 0
    lives: int = 3
    combo: int = 0
    combo_t: float = 0.0        # time left to land the next perfect drop
    combo_max: float = 1.0      # the timer's full length for the current combo
    wind: float = 0.0           # -1..1, current wind (+ blows right)
    wind_target: float = 0.0
    wind_state: str = "calm"    # calm | warning | blowing
    wind_timer: float = 8.0     # seconds left in the current wind state
    wind_dir: int = 1           # which way the next or current event blows
    ufo_left: int = 0           # floors to place before the alien ship leaves
    ufo_timer: float = 2.0      # seconds until the next roll for the ship
    ufo_show: float = 0.0       # 0 gone .. 1 fully on screen
    ufo_total: int = 0          # floors the current ship needed to drive it off
    ufo_warn: float = 0.0       # seconds of "incoming" alarm before it arrives
    ufo_hit: float = 9.0        # seconds since the ship last took a hit
    ufo_beaten: bool = False    # it was driven off (flees burning) vs just left
    mal_warn: float = 0.0       # seconds of "malfunction" alarm before it starts
    mal_left: int = 0           # floors to place before the crane is repaired
    mal_total: int = 0
    mal_rolled: int = 0         # last building number that rolled for a malfunction
    district: int = 0           # city mode: bumps when a fresh set of plots appears
    current: int = 0
    time: float = 0.0
    cam_y: float = 0.0
    has_floor: bool = False
    next_style: int = 0
    spawn_t: float = 0.3
    falling: Optional[Falling] = None
    debris: List[Falling] = field(default_factory=list)
    toast: str = ""
    toast_t: float = 0.0
    prev_status: str = "ready"
    particles: list = field(default_factory=list)
    rings: list = field(default_factory=list)
    popups: list = field(default_factory=list)
    sounds: list = field(default_factory=list)  # names waiting to be played
    shake: float = 0.0
    flash: float = 0.0
    city_name: str = "New Bloxx City"
    day: int = 1
    residents: int = 0
    buildings_completed: int = 0

    @property
    def building(self):
        return self.buildings[min(self.current, len(self.buildings) - 1)]

    @property
    def progress(self):
        """Overall city progress, based on completed and active buildings."""
        if not self.buildings:
            return 1.0
        completed = sum(1 for building in self.buildings if building.done)
        active = self.building.progress if self.current < len(self.buildings) else 0.0
        return min(1.0, (completed + active) / len(self.buildings))

    @property
    def is_active(self):
        return self.status in ("ready", "playing")
