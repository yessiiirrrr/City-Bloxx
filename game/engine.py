"""Rules, timing, scoring and game modes."""
import math
import random
from .models import (RULES, W, H, GROUND, FLOOR_H, Building, Crane, Falling,
                     Floor, GameState)
from . import physics, effects

N_STYLES = 6
ROOFS = ("gable", "pyramid", "dome", "flat", "tower", "helipad", "solar", "spire")
COMBO_TIME = 5.0        # seconds to land the next perfect after starting a combo
COMBO_STEP = 0.15       # each extra link in the chain shortens the timer...
COMBO_MIN = 3.0         # ...down to this
# wind is a random event that starts once the tower reaches the clouds
WIND_FROM = 25              # floors: "INTO THE CLOUDS"
TOWER_TOP = 420             # screen y of the tower top: lower = longer fall
ROPE = 235                 # crane rope length in px: longer = block hangs lower
ROPE_REF = 180             # the rope the swing width was tuned for


def city_target(n):
    """Floors needed for building number n (1, 2, 3 ...)."""
    return min(CITY_MAX, CITY_FIRST + CITY_STEP * (n - 1))


def swing(amp):
    """Swing angle for a rope of ROPE px that sweeps as far sideways as the
    original shorter rope did, so a longer rope doesn't change how the game plays."""
    return math.asin(min(1.0, math.sin(amp) * ROPE_REF / ROPE))
# city build never ends: plots refill, buildings grow, the crane speeds up and
# events join in by building number
CITY_PLOTS = 4              # buildings on screen at once
CITY_FIRST, CITY_STEP, CITY_MAX = 4, 2, 24      # floors: 4, 6, 8 ... capped
CITY_TIER = 4               # the crane speeds up every this many buildings
CITY_TIER_GAIN = 1.15       # x speed per tier
CITY_WIND_FROM = 7          # building number
CITY_UFO_FROM = 10          # building number
CITY_MAL_FROM = 4           # building number: crane malfunction (city build only)
MAL_BLOCKS = (4, 7)         # floors to place before the crane is repaired
MAL_WARNING = 1.6           # seconds of alarm before it starts
MAL_CHANCE = 0.6            # after building 4, which always has one
MAL_SLIDE = 120.0           # px the trolley can run left or right
COLLAPSE_COST = 2           # hearts lost when the tower collapses (a miss costs 1)
WIND_CHANCE = 0.7           # 7 in 10 rolls start a wind event
WIND_DELAY = (10.0, 18.0)   # seconds between rolls
WIND_WARNING = 4.0          # the warning sign flashes this long first
WIND_LASTS = (8.0, 13.0)    # seconds it blows
WIND_SWAY = 40.0            # px a full gust bends the top of the tower
WIND_DRIFT = 38.0       # px a full gust pushes the floor hanging on the crane
WIND_FALL = 100.0       # px/s a full gust pushes a falling floor


# alien ship: a space event that blocks the view
UFO_FROM = 100              # floors: Paradiso, Nebula Expanse and The Void
UFO_CHANCE = 0.4            # 4 in 10 rolls bring the ship
UFO_DELAY = (8.0, 14.0)     # seconds between rolls
UFO_BLOCKS = (2, 5)         # floors to place before it leaves
UFO_WARNING = 1.6           # seconds of alarm before it slams down
UFO_BONUS = 60              # points per floor it took to drive it off


class Engine:
    def __init__(self, mode="classic"):
        self.s = None
        self.best = 0
        self.new_game(mode)

    # ---------- setup ----------
    def new_game(self, mode):
        r = RULES[mode]
        if mode == "city":
            blds = [Building(60 + 120 * k, r.floor_w, k, city_target(k + 1),
                             roof_style=ROOFS[(2 * k) % len(ROOFS)])
                    for k in range(CITY_PLOTS)]
            crane = Crane(W / 2, 10, ROPE, swing(0.85), 1.7)
        else:
            blds = [Building(W / 2, r.floor_w, 0)]
            crane = Crane(W / 2, 10, ROPE, swing(0.85), 1.7)
        self.s = GameState(mode, r, blds, crane, best=self.best, lives=r.lives)

    # ---------- input ----------
    def drop(self):
        s = self.s
        if s.status in ("gameover", "won"):
            self.new_game(s.mode)
            return
        if s.status == "paused":
            return
        if s.status == "ready":
            s.status = "playing"
        if s.has_floor and s.falling is None:
            hx, hy = s.crane.hook
            s.falling = Falling(hx, hy - s.cam_y, s.next_style)
            s.has_floor = False

    def toggle_pause(self):
        s = self.s
        if s.status == "paused":
            s.status = s.prev_status
        elif s.status in ("ready", "playing"):
            s.prev_status, s.status = s.status, "paused"

    # ---------- frame update ----------
    def update(self, dt):
        s = self.s
        if s.status == "paused":
            return
        s.time += dt
        s.toast_t = max(0.0, s.toast_t - dt)
        effects.update(s, dt)
        s.crane.update(dt)
        b = s.building
        # the short rope can't reach every plot from the middle, so the trolley
        # travels along the jib to the building being worked on
        rail = max(140.0, min(W - 140.0, b.base_x))
        s.crane.pivot_x += (rail - s.crane.pivot_x) * min(1.0, dt * 4)
        if s.mode == "city":                    # faster every CITY_TIER buildings
            tier = s.buildings_completed // CITY_TIER
            target = min(4.6, (1.7 + 0.05 * b.count) * CITY_TIER_GAIN ** tier)
        else:
            target = min(2.6, 1.7 + 0.07 * b.count + 0.12 * s.current)
        s.crane.speed += (target - s.crane.speed) * min(1.0, dt * 2)
        if s.mode == "classic":
            s.crane.amp = swing(0.85 + min(0.2, 0.01 * b.count))
        want = max(0.0, TOWER_TOP - (GROUND - b.count * FLOOR_H))
        s.cam_y += (want - s.cam_y) * min(1.0, dt * 3)
        if abs(want - s.cam_y) < 0.4:           # settle instead of creeping for
            s.cam_y = want                      # seconds in sub-pixel steps

        self._wind(dt)
        self._ufo(dt)
        self._malfunction(dt)
        self._sway(dt)
        b = s.building

        for d in s.debris:
            physics.fall_step(d, dt)
        s.debris = [d for d in s.debris if d.y + s.cam_y < H + 60]

        if s.status not in ("ready", "playing"):
            return
        # combo timer: drains while you line up the next drop, not while it falls
        if s.combo and s.falling is None:
            s.combo_t -= dt
            if s.combo_t <= 0:
                s.combo, s.combo_t = 0, 0.0
                self._toast("COMBO LOST")
        if s.falling:
            f = s.falling
            f.x += s.wind * WIND_FALL * dt
            physics.fall_step(f, dt)
            surface = GROUND - b.count * FLOOR_H
            if f.y + FLOOR_H >= surface:
                s.falling = None
                self._land(f)
        elif not s.has_floor:
            s.spawn_t -= dt
            if s.spawn_t <= 0:
                s.has_floor = True
                s.next_style = random.randrange(N_STYLES)

    # ---------- structure ----------
    def _sway(self, dt):
        s = self.s
        for b in s.buildings:
            if b.floors:
                gust = s.wind if b is s.building else 0.0
                # gusts pulse but never reverse, so the tower stays downwind
                pulse = 1 + 0.35 * math.sin(s.time * 3.4) + 0.12 * math.sin(s.time * 7.9)
                physics.sway_step(b, s.rules.stab_k, dt, gust * pulse * WIND_SWAY,
                                  abs(gust))

    def _wind(self, dt):
        """Calm -> (7 in 10) warning -> blowing -> calm."""
        s = self.s
        if s.status == "playing":
            if not self._events_on("wind"):         # no wind near the ground
                s.wind_state, s.wind_timer = "calm", 3.0
            else:
                s.wind_timer -= dt
                if s.wind_timer <= 0:
                    self._next_wind()
        blowing = s.wind_state == "blowing" and s.status in ("ready", "playing")
        target = s.wind_target if blowing else 0.0
        s.wind += (target - s.wind) * min(1.0, dt * 1.4)
        flutter = 0.12 * math.sin(s.time * 7.3) * abs(s.wind)
        s.crane.drift = (s.wind + flutter) * WIND_DRIFT
        effects.wind(s, dt)

    def _events_on(self, kind):
        """Has the player reached the point where this event can happen?
        Classic goes by height, city build by building number."""
        s = self.s
        if s.mode == "city":
            n = s.buildings_completed + 1
            return n >= (CITY_WIND_FROM if kind == "wind" else CITY_UFO_FROM)
        return s.building.count >= (WIND_FROM if kind == "wind" else UFO_FROM)

    def _malfunction(self, dt):
        """City build only: from building 4 the crane may go haywire and run
        left and right along the jib until a few floors have been placed."""
        s = self.s
        n = s.buildings_completed + 1
        if s.mode != "city" or n < CITY_MAL_FROM:
            s.mal_left, s.mal_warn = 0, 0.0
        elif s.status == "playing":
            if s.mal_warn > 0:
                s.mal_warn -= dt
                if s.mal_warn <= 0:
                    s.mal_left = s.mal_total = random.randint(*MAL_BLOCKS)
                    s.shake = max(s.shake, 6)
            elif not s.mal_left and s.mal_rolled != n and s.building.count >= 1:
                s.mal_rolled = n                    # one roll per building
                if n == CITY_MAL_FROM or random.random() < MAL_CHANCE:
                    s.mal_warn = MAL_WARNING
                    self._toast("\u26A0 CRANE MALFUNCTION", MAL_WARNING)
        target = 0.0
        if s.mal_left:                              # lurching, never smooth
            t = s.time
            wave = 0.7 * math.sin(t * 1.3) + 0.4 * math.sin(t * 3.7 + 1.0)
            target = MAL_SLIDE * max(-1.0, min(1.0, wave))
        cr = s.crane                                # keep the trolley on the jib
        target = max(40.0 - cr.pivot_x, min(W - 40.0 - cr.pivot_x, target))
        cr.slide += (target - cr.slide) * min(1.0, dt * (5.0 if s.mal_left else 3.0))

    def _next_wind(self):
        s = self.s
        if s.wind_state == "calm":
            s.wind_timer = random.uniform(*WIND_DELAY)
            if random.random() < WIND_CHANCE:
                s.wind_state, s.wind_timer = "warning", WIND_WARNING
                s.wind_dir = random.choice((-1, 1))     # the HUD shows the sign
        elif s.wind_state == "warning":
            s.wind_state, s.wind_timer = "blowing", random.uniform(*WIND_LASTS)
            s.wind_target = s.wind_dir * random.uniform(0.65, 1.0)
        else:
            s.wind_state, s.wind_timer = "calm", random.uniform(*WIND_DELAY)

    def _ufo(self, dt):
        """Alien ship: alarm, then it slams down over the stack and hides it
        until enough floors are placed. Every floor is a hit; the last one
        drives it off burning, for a bonus."""
        s = self.s
        s.ufo_hit += dt
        if s.status == "playing":
            if not self._events_on("ufo"):          # back below space: it leaves
                s.ufo_left, s.ufo_warn, s.ufo_timer = 0, 0.0, 2.0
            elif s.ufo_warn > 0:
                s.ufo_warn -= dt
                if s.ufo_warn <= 0:
                    self._ufo_arrive()
            elif not s.ufo_left:
                s.ufo_timer -= dt
                if s.ufo_timer <= 0:
                    s.ufo_timer = random.uniform(*UFO_DELAY)
                    if random.random() < UFO_CHANCE:
                        s.ufo_warn, s.ufo_beaten = UFO_WARNING, False
        target = 1.0 if s.ufo_left else 0.0
        rate = 7.0 if target else (1.6 if s.ufo_beaten else 3.0)   # slams in, limps out
        s.ufo_show += (target - s.ufo_show) * min(1.0, dt * rate)

    def ship_pos(self):
        """World position of the ship's centre (the renderer uses the same)."""
        s, b = self.s, self.s.building
        top = b.floors[-1] if b.floors else None
        x = (top.x + top.u if top else b.base_x) + 12 * math.sin(s.time * 0.9)
        return x, GROUND - b.count * FLOOR_H + 24

    def _ufo_arrive(self):
        s = self.s
        s.ufo_left = s.ufo_total = random.randint(*UFO_BLOCKS)
        s.ufo_hit, s.ufo_warn = 9.0, 0.0
        s.shake = max(s.shake, 12)
        s.flash = 0.25
        effects.ship_arrive(s, *self.ship_pos())

    def _check_collapse(self, b):
        """Drop every floor from a failed joint upward. True if any fell."""
        s, first = self.s, None
        # losing floors shifts the weight, so look again until it is stable
        while b.count > b.locked:
            live, base = physics.live_section(b)
            broken = physics.analyze(live, base, b.floor_w, s.rules.stab_k,
                                     b.relief).break_at
            if broken is None:
                break
            first = b.locked + broken
            side = 1 if b.floors[-1].x >= (b.floors[first - 1].x if first else b.base_x) else -1
            for i in range(first, b.count):
                fl = b.floors[i]
                s.debris.append(Falling(
                    fl.x + fl.u, GROUND - (i + 1) * FLOOR_H, fl.style,
                    vx=side * (90 + 25 * min(i - first + 1, 12)), vy=-60.0, missed=True))
            del b.floors[first:]
        if first is None:
            return False
        effects.dust(s, b.base_x, GROUND - first * FLOOR_H, 14)
        s.shake = max(s.shake, 12)
        b.amp *= 0.4
        b.kick = b.ratio = b.relief = 0.0
        b.wobbly = False
        self._lose_life("COLLAPSE!", COLLAPSE_COST)
        return True

    # ---------- landing ----------
    def _land(self, f):
        s, r = self.s, self.s.rules
        b = s.building
        n = b.count
        top_eff = b.top_x + (b.floors[-1].u if n else 0.0)
        dx = f.x - top_eff
        if physics.overlap_ratio(f.x, top_eff, r.floor_w) < r.min_overlap:
            f.missed, f.vx = True, (150 if dx > 0 else -150)
            f.y = GROUND - n * FLOOR_H - FLOOR_H
            s.debris.append(f)
            effects.dust(s, f.x, GROUND - n * FLOOR_H, 8)
            s.shake = max(s.shake, 5)
            self._lose_life("MISS!")
            return
        perfect = physics.is_perfect(dx)
        new_x = b.top_x if perfect else b.top_x + dx
        b.floors.append(Floor(new_x, f.style, perfect, s.time, 0.32 if perfect else 0.12))
        braced = physics.land_impact(b, dx, perfect, r.stab_k)
        # a good drop lowers the meter, so it can never bring the tower down
        if not braced and self._check_collapse(b):
            return
        # the combo only ends when its timer runs out; a perfect adds a link
        # and refills the timer, any other drop leaves it ticking
        if perfect:
            s.combo += 1
            s.combo_max = max(COMBO_MIN, COMBO_TIME - COMBO_STEP * (s.combo - 1))
            s.combo_t = s.combo_max
        s.score += 10 + (20 * s.combo if perfect else 0)
        cy = GROUND - n * FLOOR_H            # contact line of the new floor
        world_x = new_x + b.floors[-1].u
        if perfect:
            effects.perfect_burst(s, world_x, cy, s.combo)
            s.sounds.append("perfect")
        else:
            effects.dust(s, world_x, cy, 6)
            s.sounds.append("place")
        if perfect and s.combo % 5 == 0 and s.lives < 5:
            s.lives += 1
            self._toast("EXTRA LIFE!")
        if s.ufo_left:                      # each floor placed is a hit on the ship
            s.ufo_left -= 1
            s.sounds.append("alien_hit")
            s.ufo_hit = 0.0
            sx, sy = self.ship_pos()
            if s.ufo_left:
                effects.ship_hit(s, sx, sy)
                s.shake = max(s.shake, 7)
            else:
                bonus = UFO_BONUS * s.ufo_total
                s.score += bonus
                s.ufo_beaten = True
                s.ufo_timer = random.uniform(*UFO_DELAY)
                effects.ship_destroyed(s, sx, sy, bonus)
                s.shake, s.flash = max(s.shake, 14), 0.3
                self._toast("SHIP DRIVEN OFF!", 1.6)
        if s.mal_left:                      # each floor placed brings the repair closer
            s.mal_left -= 1
            if not s.mal_left:
                self._toast("CRANE REPAIRED!", 1.4)
        s.spawn_t = 0.3
        if b.target and b.count >= b.target:
            self._complete(b)

    def _complete(self, b):
        s = self.s
        b.done, b.ratio, b.wobbly = True, 0.0, False
        effects.confetti(s, b.base_x, GROUND - b.count * FLOOR_H - 30, 70)
        s.score += b.count * 30
        s.current += 1
        s.buildings_completed += 1
        s.mal_left = s.mal_warn = 0                 # a repair never carries over
        s.spawn_t = 0.3
        if s.mode == "city":
            self._city_next()
        elif s.current >= len(s.buildings):
            self._end("won", "CITY COMPLETE!")
        else:
            self._toast("BUILDING DONE!", 1.6)

    def _city_next(self):
        """The city never ends: when every plot is built, a fresh row appears,
        taller than the last."""
        s = self.s
        done = s.buildings_completed
        msg = "BUILDING DONE!"
        if s.current >= len(s.buildings):
            r = s.rules
            s.buildings = [Building(60 + 120 * k, r.floor_w, (done + k) % 6,
                                    city_target(done + k + 1),
                                    roof_style=ROOFS[(done + 2 * k) % len(ROOFS)])
                           for k in range(CITY_PLOTS)]
            s.current = 0
            s.district += 1
            msg = "NEW DISTRICT!"
        if done % CITY_TIER == 0:
            msg += "\nCRANE SPEEDS UP!"
        self._toast(msg, 2.0)

    def _lose_life(self, msg, hearts=1):
        s = self.s
        s.sounds.append("fail")             # a miss or a collapse
        s.lives = max(0, s.lives - hearts)
        s.spawn_t = 0.5
        self._toast(msg)
        if s.lives <= 0:
            self._end("gameover", "GAME OVER")

    def _end(self, status, msg):
        s = self.s
        s.status = status
        self.best = s.best = max(self.best, s.score)
        self._toast(msg, 99)

    def _toast(self, text, secs=1.0):
        self.s.toast, self.s.toast_t = text, secs
