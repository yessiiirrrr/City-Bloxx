"""Altitude-driven backdrop: street -> skyline -> sky -> clouds -> above the
clouds -> stratosphere -> orbit -> moon -> deep space.

Everything is keyed to one smoothed value, ``self.a`` = altitude in tower
floors.  Scenery objects live at a world altitude and a parallax factor ``p``
(1.0 = moves with the tower, small = far away), so the climb feels continuous.
No game logic in here: it only reads the GameState.
"""
import math
import random
from game.models import W, H, GROUND, FLOOR_H
from . import assets as A

EYE = 300           # screen y of "eye level" (where the tower top sits)
N_BANDS = 40


def ramp(lo, hi, x):
    return A.clamp01((x - lo) / (hi - lo))


def smooth(t):
    t = A.clamp01(t)
    return t * t * (3 - 2 * t)


def hexc(rgb):
    r, g, b = rgb                       # called thousands of times a rebuild: keep it flat
    r = 0 if r < 0 else 255 if r > 255 else int(r)
    g = 0 if g < 0 else 255 if g > 255 else int(g)
    b = 0 if b < 0 else 255 if b > 255 else int(b)
    return "#%02x%02x%02x" % (r, g, b)


def lerpc(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def mixc(a, b, t):
    return hexc(lerpc(a, b, t))


def kf(keys, a):
    """Interpolate keyframes ((a, v1, v2, ...), ...) -> tuple of values."""
    if a <= keys[0][0]:
        return keys[0][1:]
    for i in range(len(keys) - 1):
        if a <= keys[i + 1][0]:
            t = smooth((a - keys[i][0]) / (keys[i + 1][0] - keys[i][0]))
            return tuple(keys[i][j] + (keys[i + 1][j] - keys[i][j]) * t
                         for j in range(1, len(keys[i])))
    return keys[-1][1:]


MOON_KEYS = ((44, 150, 90, 6), (52, 175, 84, 17), (58, 200, 104, 38), (62, 215, 145, 72),
             (66, 232, 230, 135), (70, 230, 560, 330), (73, 240, 760, 340),
             (77, 250, 900, 300), (81, 270, 1100, 200))
# (floor, y of the horizon, radius): always centred under the tower, because we
# are leaving it. It starts almost flat, curves into a globe, then drops away.
EARTH_KEYS = ((37, H + 60, 2600), (43, 565, 2000), (48, 480, 950), (54, 455, 520),
              (58, 475, 340), (62, 515, 240), (66, 575, 180), (71, H + 30, 140))

ALT_KEYS = ((0, 0), (14, 60), (20, 900), (25, 2500), (33, 9000), (41, 22000),
            (51, 4.0e5), (61, 5.0e7), (70, 3.84e8), (73, 6e8), (100, 1.5e11), (126, 9.5e16),
            (152, 9.5e19), (190, 9.5e22))

LAND = ((-100, 45, 22), (-110, 55, 18), (-85, 35, 14), (-120, 38, 8), (-95, 62, 15),
        (-75, 46, 10), (-100, 22, 8), (-85, 14, 5), (-60, -5, 16), (-65, -22, 12),
        (-70, -40, 7), (-52, -12, 12), (10, 50, 9), (25, 58, 8), (-3, 40, 6), (20, 5, 18),
        (15, 25, 16), (25, -15, 12), (30, -28, 6), (60, 55, 22), (100, 55, 20),
        (90, 35, 17), (120, 35, 12), (78, 22, 9), (105, 15, 8), (134, -25, 12),
        (-40, 72, 8), (0, -85, 20), (0, 88, 14))


STREET_TOP = 12         # floors: below this the scenery is (nearly) motionless

class Backdrop:
    def __init__(self, canvas):
        self.c = canvas
        self.a = 0.0
        self.t_prev = 0.0
        self.px = 0.0      # sideways parallax: fixed, scenery reacts to height only
        self.zone = -1
        self.banner_t0 = -99.0
        self.night = 0.0
        self.space = 0.0
        self.bands = [(0, 0, 0)] * N_BANDS
        self._build()

    # ------------------------------------------------------------------ setup
    def _build(self):
        r = random.Random(3)
        self.star_layers = []
        self.kept, self.kept_used, self.twinkle, self.tw_i = {}, set(), {}, 0
        self.ptags = {}
        for p, n in ((0.05, 110), (0.11, 80), (0.22, 56)):
            self.star_layers.append((p, [(r.uniform(0, W), r.uniform(0, H),
                                          r.choice((1, 1, 2, 2, 3)), r.random(),
                                          r.uniform(0, 6.28)) for _ in range(n)]))
        self._build_nebula()
        h = random.Random(29)
        self.heaven_clouds = [(h.uniform(100, 126), h.uniform(0, W + 260), h.uniform(0.6, 1.5),
                               h.uniform(2, 7)) for _ in range(18)]
        # (floor, x, size, phase, plays a trumpet): kept clear of the tower
        self.angels = ((102, 76, 1.2, 0.0, True), (105, 398, 1.0, 2.1, False),
                       (109, 60, 0.85, 4.0, False), (112, 410, 1.3, 1.2, True),
                       (115, 96, 1.05, 5.1, False), (118, 384, 0.9, 3.3, True),
                       (121, 70, 1.2, 0.8, True))
        self.feathers = [(h.uniform(0, W), h.uniform(0, 6.28), h.uniform(14, 30)) for _ in range(16)]
        r = random.Random(5)
        self.galaxy = []
        for arm in range(2):
            for i in range(46):
                rad = 6 + i * 2.1
                th = arm * math.pi + i * 0.19
                self.galaxy.append((rad, th, r.choice((1, 1, 2)), r.random()))
        self.asteroids = [(r.uniform(76, 96), r.uniform(10, W - 10), r.uniform(3, 10),
                           r.uniform(1.0, 1.7), r.uniform(0, 6.28)) for _ in range(22)]
        # far wispy clouds, passing clouds
        self.far_clouds = [(r.uniform(0, 40), r.uniform(0, W), r.uniform(0.35, 0.7),
                            r.uniform(0.12, 0.3), r.uniform(2, 6)) for _ in range(14)]
        self.pass_clouds = [(r.uniform(23, 34), r.uniform(0, W), r.uniform(0.8, 1.9),
                             r.uniform(0.55, 1.3), r.uniform(5, 16)) for _ in range(24)]
        self.sea = [(i * 62 - 60 + r.uniform(-14, 14), r.uniform(46, 90), r.uniform(0, 30))
                    for i in range(11)]
        # distant skyline layers (parallax per floor, horizontal parallax, h, w, depth)
        rr = random.Random(11)
        cfg = ((0.05, 0.03, (150, 300), (26, 50), 0.25),
               (0.09, 0.06, (130, 270), (32, 60), 0.55),
               (0.14, 0.10, (100, 230), (38, 70), 0.85))
        self.layers = []
        for li, (p, fx, (h0, h1), (w0, w1), depth) in enumerate(cfg):
            x, blds = -120, []
            while x < W + 140:
                w, h = rr.randint(w0, w1), rr.randint(h0, h1)
                roof = rr.choice(("flat", "flat", "antenna", "slope", "step", "spire"))
                if li == 2 and len(blds) in (3, 9):
                    roof, h = "deco", rr.randint(240, 300)
                rows = []
                if depth > 0.7:
                    for dy in range(14, h - 10, 12):
                        if rr.random() < 0.55:
                            rows.append((dy, rr.random() < 0.18))
                blds.append((x, w, h, roof, rows))
                x += w - rr.randint(2, 6)        # overlap: no slivers of sky
            self.layers.append((p, fx, depth, blds))
        # a few far buildings become tower cranes stacking up a new tower:
        # site -> jib side (+1 right / -1 left)
        self.sites = {}
        for li, targets in ((0, (92, 352)), (1, (214, 438))):
            blds = self.layers[li][3]
            for k, tx in enumerate(targets):
                i = min(range(len(blds)), key=lambda j: abs(blds[j][0] + blds[j][1] / 2 - tx))
                bx, w, h, roof, rows = blds[i]
                self.sites[(li, i)] = 1 if (k + li) % 2 == 0 else -1
                blds[i] = (bx, max(w, 34), rr.randint(70, 100), "crane", [])
        # low-rise neighbourhood on the horizon
        rr = random.Random(23)
        x, self.lowrise = -30, []
        while x < W + 40:
            kind = rr.choice(("house", "house", "block", "tree", "tree"))
            w = rr.randint(22, 40) if kind != "tree" else rr.randint(16, 26)
            h = rr.randint(26, 64) if kind != "tree" else rr.randint(24, 40)
            self.lowrise.append((x, w, h, kind))
            x += w + rr.randint(-4, 6)
        # street-level flanking buildings (3..9 floors) - they scroll past as you climb
        rr = random.Random(7)
        pal = ((176, 108, 84), (196, 160, 118), (150, 152, 160), (120, 144, 170),
               (168, 96, 100), (204, 184, 140), (132, 122, 150))
        self.flank = []
        for x0, x1 in ((-30, 150), (330, W + 30)):
            x = x0
            while x < x1:
                w = rr.randint(46, 72)
                fl = rr.randint(3, 9)
                self.flank.append((x, w, fl * FLOOR_H - rr.randint(0, 20), rr.choice(pal),
                                   rr.choice(("tank", "ac", "antenna", "flat", "flat")),
                                   rr.randrange(50)))
                x += w + rr.randint(-4, 3)
        # earth: pre-computed 3D outlines (unit sphere)
        rr = random.Random(41)
        self.land = []
        for lon, lat, rho in LAND:
            col = (rr.choice(((66, 134, 70), (88, 142, 72), (178, 152, 98), (110, 128, 70)))
                   if abs(lat) < 80 else (236, 242, 248))
            self.land.append((self._cap(lon, lat, rho), col))
        self.ecl = [(self._cap(rr.uniform(-180, 180), rr.uniform(-62, 62), rr.uniform(3, 9)))
                    for _ in range(26)]
        # moon surface
        self.maria = ((-0.25, -0.2, 0.28), (0.2, -0.38, 0.18), (0.05, 0.12, 0.22), (-0.4, 0.2, 0.14))
        self.craters = [(rr.uniform(-0.8, 0.8), rr.uniform(-0.8, 0.8), rr.uniform(0.04, 0.12))
                        for _ in range(26)]
        self.craters = [q for q in self.craters if q[0] ** 2 + q[1] ** 2 < 0.62]

    @staticmethod
    def _cap(lon, lat, rho, n=10):
        lo, la, ro = math.radians(lon), math.radians(lat), math.radians(rho)
        ctr = (math.cos(la) * math.sin(lo), math.sin(la), math.cos(la) * math.cos(lo))
        east = (math.cos(lo), 0.0, -math.sin(lo))
        north = (-math.sin(la) * math.sin(lo), math.cos(la), -math.sin(la) * math.cos(lo))
        pts = []
        for i in range(n):
            th = 2 * math.pi * i / n
            ce, sn = math.cos(th) * math.sin(ro), math.sin(th) * math.sin(ro)
            pts.append(tuple(ctr[k] * math.cos(ro) + east[k] * ce + north[k] * sn
                             for k in range(3)))
        return pts

    # ----------------------------------------------------------------- update
    def _build_nebula(self):
        """Shapes are made once; drawing only moves and tints them."""
        r = random.Random(17)

        def blob(rx, ry, n=15):
            return [(math.cos(i * math.tau / n) * rx * r.uniform(0.45, 1.45),
                     math.sin(i * math.tau / n) * ry * r.uniform(0.45, 1.45)) for i in range(n)]

        hues = (((170, 40, 150), (255, 120, 200)), ((70, 50, 190), (150, 130, 255)),
                ((20, 120, 160), (110, 235, 225)), ((190, 60, 90), (255, 170, 130)))
        # (altitude, x, radius): a diagonal river of gas across the zone
        spots = ((124, 70, 130), (129, 360, 150), (134, 150, 120), (139, 420, 110),
                 (143, 90, 140), (148, 300, 150), (154, 130, 120))
        self.nebula = []
        for i, (alt, x, size) in enumerate(spots):
            base, glow = hues[i % len(hues)]
            tilt = r.uniform(-0.35, 0.35)
            ox, oy = r.uniform(-25, 25), r.uniform(-15, 15)
            layers = [[(px, py + px * tilt) for px, py in blob(size * f, size * f * 0.55)]
                      for f in (1.25, 0.85, 0.48, 0.2)]
            layers[2] = [(px + ox, py + oy) for px, py in layers[2]]
            layers[3] = [(px + ox, py + oy) for px, py in layers[3]]
            wisps = []
            for _ in range(3):                      # glowing filaments
                y0, bow = r.uniform(-0.3, 0.3) * size, r.uniform(-0.35, 0.35) * size
                wisps.append([(t * size, y0 + t * size * tilt + bow * (1 - t * t)
                               + r.uniform(-9, 9)) for t in (-1.0, -0.5, 0.0, 0.5, 1.0)])
            low = r.uniform(0.22, 0.34) * size      # a thin lane below the core
            dust = [(t * size * 0.8, low + t * size * tilt * 0.6 + r.uniform(-14, 14))
                    for t in (-1.0, -0.6, -0.2, 0.2, 0.6, 1.0)]
            self.nebula.append((alt, x, size, base, glow, layers, wisps, dust))
        self.newborn = [(r.uniform(122, 156), r.uniform(8, W - 8), r.random(),
                         r.uniform(0, 6.28)) for _ in range(46)]

    def _update(self, s):
        t = s.time
        dt = t - self.t_prev
        self.t_prev = t
        target = float(s.building.count)
        if dt < 0 or dt > 1.0 or t < 0.05:
            self.a = target
            self.zone = -1
        else:
            self.a += (target - self.a) * min(1.0, dt * 2.5)
            if abs(target - self.a) < 1 / 128:     # under half a pixel: arrive, so
                self.a = target                   # the backdrop can stop rebuilding
        a = self.a
        self.night = ramp(36, 50, a)
        self.space = ramp(51, 60, a)
        zi = 0
        for i, (start, _) in enumerate(A.ZONES):
            if a >= start + 0.4:
                zi = i
        if zi != self.zone:
            self.zone = zi
            self.banner_t0 = t

    def sy(self, alt, p):
        self.cur_p = p                      # items drawn next share this parallax
        return EYE + (self.a - alt) * FLOOR_H * p

    def _kept(self, name, p, sig, build):
        """A layer that stays on the canvas across backdrop rebuilds.

        Space layers (stars, nebula, galaxy) are hundreds of items that barely
        change; rebuilding them 20 times a second caused the frame drops in the
        nebula. They are built once, slid with the camera by the renderer like
        any layer, and only rebuilt when ``sig`` (their look) changes.
        """
        c = self.c
        self.kept_used.add(name)
        if name in self.kept and self.kept[name][0] == sig:
            c.tag_raise(name)                 # keep its place in the depth order
            return False
        c.delete(name)
        tag, extra = c.tag, c.extra
        c.tag, c.extra = ("bd", "keep", name), None
        try:
            build()
        finally:
            c.tag, c.extra = tag, extra
        self.kept[name] = (sig, p)
        return True

    def ptag(self):
        """Tag for an item by parallax, so the renderer can slide whole depth
        layers with the camera between rebuilds instead of redrawing them."""
        p = self.cur_p
        tag = "pcam" if p == "cam" else "p%d" % round(p * 100)
        self.ptags[tag] = p
        return tag

    def bg(self, y):
        return self.bands[int(A.clamp01(y / H) * (N_BANDS - 1))]

    def altitude_m(self):
        a = self.a
        if a <= 14:
            return a / 14 * 60
        v = kf(tuple((k, math.log10(m + 1)) for k, m in ALT_KEYS), a)[0]
        return 10 ** v - 1

    def alt_text(self):
        m = self.altitude_m()
        if m < 1000:
            return "%d m" % round(m)
        if m < 1e6:
            return "%.1f km" % (m / 1e3)
        if 100 <= self.a < 126:
            return "\u221e"                     # paradise is beyond measure
        if m < 1e10:
            return "{:,} km".format(int(m / 1e3))
        if m < 9.46e15:
            return "%.2f AU" % (m / 1.496e11)
        return "{:,} ly".format(int(m / 9.46e15))

    # ------------------------------------------------------------------- main
    def tick(self, s):
        """Advance altitude/zone state. Cheap; call every frame."""
        self._update(s)

    def draw(self, s):
        """Draw the world behind the tower (call tick() first)."""
        a = self.a
        self.cur_p, self.ptags, self.kept_used = 0.0, {}, set()
        self._gradient()
        if 34 < a < 162:
            self._stars(s.time)
        if 120 < a < 158:
            self._nebula(s.time)
        if 124 < a < 158:
            self._galaxy(s.time)
        if a < 86:
            self._sun(s.time)
        if 76 < a < 102:
            self._planets()
            self._asteroids()
        if 96 < a < 130:
            self._paradise(s.time)
        self._drop_unused_kept()
        if 124 < a < 160:
            self._ufos(s.time)
        if 43 < a < 84:
            self._moon()
        if 37 < a < 72:
            self._earth(s.time)
        if a > 44:
            self._orbit_objects(s.time)
        # from here on, farthest first: anything drawn later covers what came before
        self._far_clouds(s.time)
        if 4 < a < 30:
            self._skyline(s.time)
        if a < 22:
            self.cur_p = 0.1
            self._lowrise()
        if 24 < a < 48:                       # cloud sea: we are above the city now
            self._sea(s.time)
        if 18 < a < 36:
            self._pass_clouds(s.time)                 # far puffs
        if 22 < a < 36:
            self._airliner(s.time)                    # flies between cloud layers
        if 18 < a < 36:
            self._pass_clouds(s.time, front=True)     # near puffs drift in front of it
        if s.cam_y < 700:
            self.cur_p = "cam"                # the street is fixed to the ground
            self._street(s)
        # flying things go in front of the clouds and buildings
        if 30 < a < 47:
            self._strato_objects(s.time)

    # --------------------------------------------------------------- gradient
    def _gradient(self):
        top, bot = self._pair()
        c = self.c
        for i in range(N_BANDS):
            col = lerpc(top, bot, i / (N_BANDS - 1))
            self.bands[i] = col
            y0 = i * H / N_BANDS - (12 if i == 0 else 0)
            y1 = (i + 1) * H / N_BANDS + (14 if i == N_BANDS - 1 else 1)
            c.create_rectangle(-12, y0, W + 12, y1, fill=hexc(col), outline="")

    def _pair(self):
        keys, a = A.SKY_KEYS, self.a
        if a <= keys[0][0]:
            return keys[0][1], keys[0][2]
        for i in range(len(keys) - 1):
            if a <= keys[i + 1][0]:
                t = smooth((a - keys[i][0]) / (keys[i + 1][0] - keys[i][0]))
                return (lerpc(keys[i][1], keys[i + 1][1], t),
                        lerpc(keys[i][2], keys[i + 1][2], t))
        return keys[-1][1], keys[-1][2]

    # ------------------------------------------------------------ small helpers
    def _ball(self, cx, cy, r, base, light, lx=0.55, ly=-0.65, steps=5, outline=""):
        c = self.c
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=hexc(base), outline=outline)
        step = max(1.2, min(r * 0.06, 12))
        n = math.hypot(lx, ly)
        for k in range(1, steps + 1):
            rk = r - k * step
            if rk < 1:
                break
            off = (r - rk) * 0.9
            ox, oy = cx + lx / n * off, cy + ly / n * off
            c.create_oval(ox - rk, oy - rk, ox + rk, oy + rk,
                          fill=mixc(base, light, k / steps * 0.9), outline="")

    def _band(self, cx, cy, r, v1, v2, col):
        pts, n = [], 5
        for i in range(n + 1):
            v = v1 + (v2 - v1) * i / n
            pts += [cx - r * math.sqrt(max(0.0, 1 - v * v)), cy + v * r]
        for i in range(n, -1, -1):
            v = v1 + (v2 - v1) * i / n
            pts += [cx + r * math.sqrt(max(0.0, 1 - v * v)), cy + v * r]
        self.c.create_polygon(pts, fill=col, outline="")

    def _puff(self, x, y, sc, top, shade):
        c = self.c
        parts = ((-28, 4, 22), (0, 0, 30), (30, 6, 20), (12, -10, 16), (-8, -6, 14))
        for dx, dy, rad in parts:
            r = rad * sc
            c.create_oval(x + dx * sc - r, y + (dy + 6) * sc - r * 0.5,
                          x + dx * sc + r, y + (dy + 6) * sc + r * 0.5, fill=shade, outline="")
        for dx, dy, rad in parts:
            r = rad * sc
            c.create_oval(x + dx * sc - r, y + dy * sc - r * 0.55,
                          x + dx * sc + r, y + dy * sc + r * 0.5, fill=top, outline="")

    # ------------------------------------------------------------------ space
    def _drop_unused_kept(self):
        for name in [n for n in self.kept if n not in self.kept_used]:
            self.c.delete(name)
            del self.kept[name]

    def _stars(self, t):
        a = self.a
        vis = (ramp(34, 50, a) * (1 - 0.9 * ramp(98, 104, a) * (1 - ramp(121, 127, a)))
               * (1 - ramp(150, 160, a)))
        if vis < 0.02:
            return
        visq = round(vis * 10) / 10
        for li, (p, stars) in enumerate(self.star_layers):
            name = "stars%d" % li

            def build(p=p, stars=stars, name=name):
                shift = a * FLOOR_H * p
                n = int(len(stars) * (0.25 + 0.75 * visq))
                items = self.twinkle[name] = []
                for sx, sy, r, br, ph in stars[:n]:
                    y0 = (sy + shift) % H
                    base = (255, 255, 255) if br > 0.4 else (186, 204, 255)
                    amt = visq * (0.45 + 0.55 * br)
                    # copies just off the top / bottom so sliding never opens a gap
                    for y in (y0, y0 - H) if y0 > H - 60 else (y0, y0 + H) if y0 < 40 else (y0,):
                        item = self.c.create_rectangle(sx, y, sx + r, y + r, outline="",
                                                       fill=mixc(self.bg(min(H - 1, max(0, y))), base, amt))
                        items.append((item, y, base, amt, ph))
            self._kept(name, p, (int(a), visq), build)
            # twinkle: recolour a few stars per rebuild instead of rebuilding all
            items = self.twinkle.get(name, ())
            if items:
                start = self.tw_i % len(items)
                for item, y, base, amt, ph in items[start:start + 14]:
                    tw = 0.65 + 0.35 * math.sin(t * 2.2 + ph)
                    self.c.itemconfigure(item, fill=mixc(self.bg(min(H - 1, max(0, y))), base, amt * tw))
        self.tw_i += 14

    def _nebula(self, t):
        k = ramp(122, 130, self.a) * (1 - ramp(150, 157, self.a))
        if k < 0.02:
            return
        self._kept("nebula", 0.3, (round(k * 16), int(self.a / 2)),
                   lambda: self._nebula_clouds(round(k * 16) / 16))
        self._newborn(t, k)

    def _nebula_clouds(self, k):
        c = self.c
        seen = []
        for alt, x, size, base, glow, layers, wisps, dust in self.nebula:
            y = self.sy(alt, 0.3)
            if -size * 1.3 - 160 < y < H + size * 1.3 + 160:     # margin for sliding
                seen.append((x - self.px * 0.04, y, base, glow, layers, wisps, dust,
                             self.bg(max(0, min(H - 1, y)))))

        def shape(x, y, pts):
            return [v for px, py in pts for v in (x + px, y + py)]

        # all outer haze first, then brighter layers, so neighbouring clouds merge
        for depth, mix in enumerate((0.16, 0.34, 0.55, 0.8)):
            for x, y, base, glow, layers, _, _, bgc in seen:
                col = lerpc(base, glow, max(0, depth - 1) / 2)
                c.create_polygon(shape(x, y, layers[depth]), smooth=True, splinesteps=8,
                                 fill=mixc(bgc, col, mix * k), outline="")
        for x, y, base, glow, _, wisps, dust, bgc in seen:
            for n, line in enumerate(wisps):
                c.create_line(shape(x, y, line), smooth=True, width=3 - n,
                              fill=mixc(bgc, glow, (0.75 - 0.12 * n) * k))
            c.create_line(shape(x, y, dust), smooth=True, width=3,
                          fill=mixc(bgc, base, 0.1 * k))

    def _newborn(self, t, k):
        c = self.c
        for i, (alt, x, br, ph) in enumerate(self.newborn):     # young stars
            y = self.sy(alt, 0.3)
            if y < -8 or y > H + 8:
                continue
            tw = 0.7 + 0.3 * math.sin(t * 2.5 + ph)
            col = mixc(self.bg(max(0, min(H - 1, y))), (235, 240, 255), k * tw)
            size = 1 + br * 1.6
            c.create_oval(x - size, y - size, x + size, y + size, fill=col, outline="")
            if i % 6 == 0:                                      # bright ones flare
                ray = 6 + 9 * br * tw
                c.create_line(x - ray, y, x + ray, y, fill=col)
                c.create_line(x, y - ray, x, y + ray, fill=col)

    def _galaxy(self, t):
        cy = self.sy(138, 0.25)
        if cy < -80 or cy > H + 80:
            return
        # turns very slowly: rebuilt twice a second, slid in between
        self._kept("galaxy", 0.25, (int(t * 2), int(self.a / 2)), lambda: self._galaxy_draw(t))

    def _galaxy_draw(self, t):
        cx, cy = 150, self.sy(138, 0.25)
        c = self.c
        c.create_oval(cx - 26, cy - 12, cx + 26, cy + 12, fill=mixc(self.bg(cy), (255, 226, 170), 0.4),
                      outline="")
        for rad, th, sz, br in self.galaxy:
            ang = th + t * 0.04
            x, y = cx + math.cos(ang) * rad * 1.3, cy + math.sin(ang) * rad * 0.45
            c.create_rectangle(x, y, x + sz, y + sz,
                               fill=mixc(self.bg(y), (200, 215, 255), 0.35 + 0.6 * br), outline="")

    def _sun(self, t):
        a = self.a
        x, y = 410, 82
        k = ramp(52, 64, a)
        far = ramp(74, 86, a)                    # leaving the solar system
        if far >= 1:
            return
        r = (22 - 9 * k) * (1 - 0.85 * far)
        bgc = self.bg(y)
        halo = lerpc((255, 190, 90), (255, 244, 214), k)
        c = self.c
        for rr, m in ((r * 3.4, 0.10), (r * 2.3, 0.18), (r * 1.6, 0.34)):
            c.create_oval(x - rr, y - rr, x + rr, y + rr,
                          fill=mixc(bgc, halo, min(1, m * (1 + 0.7 * k)) * (1 - far)), outline="")
        if k > 0.15 and far < 0.5:
            for i in range(8):
                ang = i * math.pi / 4 + 0.2 + t * 0.05
                l1, l2 = r * 1.4, r * (2.4 + 1.2 * math.sin(t * 3 + i))
                c.create_line(x + math.cos(ang) * l1, y + math.sin(ang) * l1,
                              x + math.cos(ang) * l2, y + math.sin(ang) * l2,
                              fill=mixc(bgc, (255, 255, 255), 0.6 * k * (1 - 2 * far)), width=1)
        c.create_oval(x - r, y - r, x + r, y + r,
                      fill=mixc(bgc, lerpc((255, 229, 102), (255, 255, 248), k), 1 - far * 0.6),
                      outline="")

    def _planets(self):
        c = self.c
        # (altitude, x, radius, parallax, kind)
        for alt, x, r, p, kind in ((80, 380, 24, 0.55, "mars"), (87, 100, 58, 0.6, "jup"),
                                   (92, 360, 38, 0.9, "sat"), (95, 120, 22, 1.0, "nep")):
            y = self.sy(alt, p)
            if y < -r * 2.2 or y > H + r * 2.2:
                continue
            x += -self.px * 0.03
            if kind == "mars":
                self._ball(x, y, r, (150, 66, 40), (236, 152, 96))
                c.create_oval(x - r * 0.3, y - r * 0.95, x + r * 0.3, y - r * 0.7,
                              fill="#f2ece8", outline="")
            elif kind == "jup":
                self._ball(x, y, r, (170, 128, 90), (240, 212, 168))
                for v1, v2, col in ((-0.7, -0.5, "#b0805a"), (-0.3, -0.1, "#c89a70"),
                                    (0.15, 0.4, "#a8744e"), (0.6, 0.75, "#bf9068")):
                    self._band(x, y, r, v1, v2, col)
                c.create_oval(x + r * 0.1, y + r * 0.25, x + r * 0.45, y + r * 0.42,
                              fill="#b4503c", outline="")
            elif kind == "sat":
                c.create_oval(x - r * 2.1, y - r * 0.5, x + r * 2.1, y + r * 0.5,
                              outline="#b8a47a", width=5)
                c.create_oval(x - r * 1.6, y - r * 0.38, x + r * 1.6, y + r * 0.38,
                              outline="#8a7a58", width=3)
                self._ball(x, y, r, (190, 160, 110), (244, 224, 176))
                c.create_arc(x - r * 2.1, y - r * 0.5, x + r * 2.1, y + r * 0.5, start=180,
                             extent=180, style="arc", outline="#b8a47a", width=5)
            else:
                self._ball(x, y, r, (40, 80, 190), (130, 190, 255))

    def _asteroids(self):
        c = self.c
        for alt, x, r, p, ph in self.asteroids:
            y = self.sy(alt, p)
            if y < -20 or y > H + 20:
                continue
            c.create_polygon(x - r, y, x - r * 0.4, y - r * 0.9, x + r * 0.7, y - r * 0.7,
                             x + r, y + r * 0.2, x + r * 0.2, y + r * 0.9, x - r * 0.8, y + r * 0.6,
                             fill="#6e6a66", outline="#3e3a38")
            c.create_oval(x - r * 0.1, y - r * 0.3, x + r * 0.4, y + r * 0.2, fill="#524e4a", outline="")

    def _moon(self):
        a = self.a
        if a < 44 or a > 82:
            return
        cx, cy, R = kf(MOON_KEYS, a)
        if R < 2.5 or cy - R > H or cy + R < 0:
            return
        cx -= self.px * 0.02
        c = self.c
        self._ball(cx, cy, R, (116, 122, 134), (238, 240, 246), outline="#c4cad6")
        if R > 14:
            for u, v, r in self.maria:
                rr = r * R
                c.create_oval(cx + u * R - rr, cy + v * R - rr * 0.85,
                              cx + u * R + rr, cy + v * R + rr * 0.85, fill="#8a919f", outline="")
            for u, v, r in self.craters:
                rr = r * R
                x, y = cx + u * R, cy + v * R
                if y < -rr or y > H + rr:
                    continue
                c.create_oval(x - rr, y - rr, x + rr, y + rr, fill="#a8afbc", outline="#7a8190")
                c.create_arc(x - rr, y - rr, x + rr, y + rr, start=30, extent=110, style="arc",
                             outline="#e4e8f0")
        if a > 69 and R > 200:           # flag + lander on the horizon
            fx = cx - 150
            fy = cy - math.sqrt(R * R - 150 * 150)
            c.create_line(fx, fy, fx, fy - 26, fill="#e8e8e8", width=2)
            c.create_rectangle(fx, fy - 26, fx + 14, fy - 17, fill="#d8403c", outline="")
            lx = cx - 105
            ly = cy - math.sqrt(R * R - 105 * 105)
            c.create_rectangle(lx - 8, ly - 14, lx + 8, ly - 5, fill="#d4aa3c", outline="#6a5a20")
            c.create_line(lx - 8, ly - 5, lx - 13, ly, fill="#999")
            c.create_line(lx + 8, ly - 5, lx + 13, ly, fill="#999")

    def _earth(self, t):
        horizon, R = kf(EARTH_KEYS, self.a)
        if horizon > H + 8:
            return
        c = self.c
        cx, cy = W / 2 - self.px * 0.02, horizon + R
        bgc = self.bg(max(0, min(H - 1, horizon - 20)))
        glow = (120, 195, 255)
        for k in range(6, 0, -1):          # atmosphere glow, outside in
            rr = R + k * 5
            c.create_oval(cx - rr, cy - rr, cx + rr, cy + rr,
                          fill=mixc(bgc, glow, 0.08 + 0.55 * (1 - k / 6) ** 1.5), outline="")
        self._ball(cx, cy, R, (24, 78, 160), (60, 140, 220), lx=0.2, ly=-1.0, steps=4)

        view = min(R, 300.0)               # how much of the surface spans the screen
        squash = min(1.0, 300.0 / R)

        def surface(u, v):
            """Map u (-1..1 across) and v (depth below the horizon) onto the globe."""
            dx = max(-0.985, min(0.985, u)) * view
            half = math.sqrt(max(0.0, R * R - dx * dx))
            return cx + dx, cy - half + max(0.02, v) * half * squash

        def patch(u, v, ru, rv, color, drift):
            u = (u + t * drift + 1.4) % 2.8 - 1.4      # slow rotation, wraps unseen
            if abs(u) - ru > 0.98:
                return
            pts = []
            for i in range(12):
                ang = i * math.tau / 12
                wob = 1 + 0.35 * math.sin(i * 2.3 + v * 17)
                pts += surface(u + math.cos(ang) * ru * wob, v + math.sin(ang) * rv * wob)
            c.create_polygon(pts, smooth=True, fill=color, outline="")

        for u, v, ru, rv, color in ((-0.7, 0.20, 0.30, 0.11, "#4f9a55"),
                                    (-0.45, 0.42, 0.18, 0.16, "#6fa552"),
                                    (0.20, 0.14, 0.34, 0.08, "#5a9c58"),
                                    (0.42, 0.34, 0.22, 0.18, "#b9a566"),
                                    (0.85, 0.62, 0.30, 0.15, "#4f9a55"),
                                    (-0.15, 0.78, 0.26, 0.14, "#6fa552"),
                                    (1.25, 0.24, 0.24, 0.12, "#b9a566")):
            patch(u, v, ru, rv, color, 0.006)
        for u, v, ru, rv in ((-0.9, 0.10, 0.28, 0.025), (-0.2, 0.30, 0.36, 0.035),
                             (0.55, 0.12, 0.24, 0.022), (0.75, 0.48, 0.34, 0.04),
                             (-0.55, 0.66, 0.30, 0.035), (0.1, 0.55, 0.18, 0.03)):
            patch(u, v, ru, rv, "#e8f0fa", 0.014)
        c.create_oval(cx - R, cy - R, cx + R, cy + R, outline=mixc(bgc, (190, 235, 255), 0.85), width=2)

    def _orbit_objects(self, t):
        a, c = self.a, self.c
        if 44 < a < 64:
            y = self.sy(55, 1.0)
            if -30 < y < H + 30:                                  # space station
                x = (60 + t * 14) % (W + 160) - 80
                c.create_rectangle(x - 36, y - 1.5, x + 36, y + 1.5, fill="#b8c0cc", outline="")
                for dx in (-31, -21, 21, 31):
                    for sgn in (-1, 1):
                        c.create_rectangle(x + dx - 4, y + (2 if sgn > 0 else -17),
                                           x + dx + 4, y + (17 if sgn > 0 else -2),
                                           fill="#3f6fb8", outline="#9ab8e8")
                c.create_rectangle(x - 10, y - 4, x + 10, y + 4, fill="#e6e9ee", outline="#8a93a0")
                c.create_rectangle(x - 3, y - 9, x + 3, y + 9, fill="#cfd4dc", outline="")
            y = self.sy(52, 0.9)
            if -20 < y < H + 20:                                  # satellite
                x = (W + 60 - t * 9) % (W + 120) - 60
                c.create_rectangle(x - 6, y - 3, x + 6, y + 3, fill="#d4aa3c", outline="#6a5a20")
                c.create_rectangle(x - 18, y - 4, x - 8, y + 4, fill="#4a7ec8", outline="#234")
                c.create_rectangle(x + 8, y - 4, x + 18, y + 4, fill="#4a7ec8", outline="#234")
            y = self.sy(58, 0.8)
            if -20 < y < H + 20:                                  # tiny first satellite
                x = (t * 20 + 200) % (W + 120) - 60
                c.create_oval(x - 4, y - 4, x + 4, y + 4, fill="#dfe3ea", outline="#888")
                for dx, dy in ((-14, -6), (-14, 6), (14, -6), (14, 6)):
                    c.create_line(x, y, x + dx, y + dy, fill="#cfd6de")
        if 48 < a < 98:                                           # shooting stars
            for k in range(2):
                ph = (t * 0.55 + k * 1.7) % 3.4
                if ph < 0.36:
                    u = ph / 0.36
                    x, y = 40 + k * 180 + u * 220, 30 + k * 50 + u * 90
                    c.create_line(x, y, x - 42, y - 16, fill="#ffffff", width=2)
                    c.create_line(x - 8, y - 3, x - 50, y - 18, fill="#a8c8ff")
        if 80 < a < 100:                                          # comet
            y = self.sy(90, 0.8)
            if -40 < y < H + 40:
                x = (t * 24) % (W + 200) - 100
                for i in range(7):
                    c.create_line(x - i * 16, y - i * 6, x - i * 16 - 14, y - i * 6 - 5,
                                  fill=mixc(self.bg(y), (170, 220, 255), 0.9 - i * 0.12), width=max(1, 6 - i))
                c.create_oval(x - 5, y - 5, x + 5, y + 5, fill="#eaf6ff", outline="")

    # -------------------------------------------------------------- paradise
    def _paradise(self, t):
        """Heaven: sunburst, rainbow, the golden gates, cloud banks and angels."""
        a = self.a
        k = ramp(98, 105, a) * (1 - ramp(120, 127, a))
        if k < 0.03:
            return
        c, tau = self.c, math.tau
        px = self.px

        def tint(col, y, m=1.0):
            return mixc(self.bg(max(0, min(H - 1, y))), col, m * k)

        cx, cy = W / 2 - px * 0.03, self.sy(112, 0.3)
        for i in range(14):                                  # sunburst
            ang = i * tau / 14 + t * 0.04
            c.create_polygon(cx, cy - 40,
                             cx + math.cos(ang - 0.07) * 520, cy - 40 + math.sin(ang - 0.07) * 520,
                             cx + math.cos(ang + 0.07) * 520, cy - 40 + math.sin(ang + 0.07) * 520,
                             fill=tint((255, 214, 130), cy, 0.28), outline="")
        for rr, m in ((120, 0.25), (86, 0.45), (56, 0.7), (30, 1.0)):
            c.create_oval(cx - rr, cy - 40 - rr, cx + rr, cy - 40 + rr,
                          fill=tint((255, 252, 232), cy, m), outline="")
        for i, col in enumerate(((255, 150, 150), (255, 190, 120), (255, 232, 130),
                                 (160, 222, 150), (140, 196, 240), (186, 160, 232))):
            r = 262 - i * 9                                  # rainbow
            c.create_arc(cx - r, cy + 40 - r, cx + r, cy + 40 + r, start=14, extent=152,
                         style="arc", outline=tint(col, cy - r, 0.55), width=9)
        self._gates(cx, cy + 60, tint)

        for alt, x0, sc, v in self.heaven_clouds:            # cloud banks
            y = self.sy(alt, 0.4)
            if -60 < y < H + 60:
                x = (x0 + t * v - px * 0.08) % (W + 260) - 130
                self._puff(x, y, sc, tint((255, 255, 252), y, 0.97), tint((240, 200, 150), y, 0.75))

        for alt, x, sc, ph, horn in self.angels:
            y = self.sy(alt, 0.5) + 7 * math.sin(t * 1.3 + ph)
            if -50 < y < H + 50:
                self._angel(x + 12 * math.sin(t * 0.5 + ph) - px * 0.06, y, sc,
                            math.sin(t * 3.2 + ph), 1 if x < W / 2 else -1, horn, tint)

        for x0, ph, sp in self.feathers:                     # drifting feathers
            y = (ph * 110 + t * sp + a * 20) % (H + 40) - 20
            x = x0 + 22 * math.sin(t * 0.8 + ph)
            lean = math.sin(t * 0.8 + ph + 1.4) * 5
            c.create_polygon(x - 8, y + lean, x, y - 3, x + 8, y - lean, x, y + 3,
                             smooth=True, fill=tint((255, 255, 255), y), outline=tint((226, 188, 128), y))

    def _gates(self, cx, base, tint):
        """Golden gates on a bank of cloud, framing the tower."""
        c = self.c
        if base < -80 or base > H + 260:
            return
        gold, dark = (232, 180, 62), (150, 104, 30)
        for side in (-1, 1):
            x = cx + side * 132                              # pillar
            c.create_rectangle(x - 17, base - 175, x + 17, base,
                               fill=tint((255, 250, 236), base - 90), outline=tint(gold, base - 90), width=2)
            for dx in (-8, 0, 8):
                c.create_line(x + dx, base - 165, x + dx, base - 8, fill=tint((226, 208, 170), base - 90))
            for y0, y1 in ((base - 190, base - 175), (base - 8, base + 6)):
                c.create_rectangle(x - 23, y0, x + 23, y1, fill=tint(gold, y0), outline=tint(dark, y0))
            c.create_oval(x - 10, base - 212, x + 10, base - 192, fill=tint((255, 226, 120), base - 200),
                          outline=tint(dark, base - 200))
            for i in range(1, 6):                            # bars
                bx = cx + side * (115 - i * 17)
                height = 120 + 46 * i / 5 if i < 5 else 166
                height = 168 - i * 9
                c.create_line(bx, base, bx, base - 205 + height * 0.25 + i * 3,
                              fill=tint(gold, base - 90), width=3)
                c.create_oval(bx - 3, base - 205 + height * 0.25 + i * 3 - 5, bx + 3,
                              base - 205 + height * 0.25 + i * 3 + 1, fill=tint(gold, base - 150), outline="")
            for dy in (24, 76):                              # rails
                c.create_line(cx + side * 25, base - dy, cx + side * 115, base - dy,
                              fill=tint(dark, base - dy), width=3)
        for r, w, col in ((132, 7, dark), (132, 4, gold), (112, 3, gold)):
            c.create_arc(cx - r, base - 175 - r * 0.62, cx + r, base - 175 + r * 0.62, start=0,
                         extent=180, style="arc", outline=tint(col, base - 220), width=w)
        for i in range(-4, 5):
            self._puff(cx + i * 46, base + 14 + (i % 2) * 8, 1.05,
                       tint((255, 255, 250), base, 0.98), tint((236, 196, 148), base, 0.8))

    def _angel(self, x, y, sc, flap, face, horn, tint):
        c = self.c
        white, edge, gold = tint((255, 255, 255), y), tint((196, 150, 96), y), tint((235, 178, 40), y)

        def poly(pts, fill, **kw):
            c.create_polygon([v for px, py in pts for v in (x + px * sc, y + py * sc)],
                             fill=fill, outline=edge, **kw)

        lift = flap * 11
        for side in (-1, 1):                                  # wings
            poly(((side * 4, -6), (side * 20, -22 - lift), (side * 40, -20 - lift * 1.5),
                  (side * 34, -8 - lift), (side * 37, -4 - lift * 0.8), (side * 26, 0 - lift * 0.4),
                  (side * 28, 5 - lift * 0.3), (side * 15, 6), (side * 4, 4)), white)
        poly(((-5, -8), (5, -8), (9, 8), (13, 26), (0, 22), (-13, 27), (-9, 8)),
             tint((250, 240, 214), y))                        # robe
        c.create_line(x - 8 * sc, y + 4 * sc, x + 8 * sc, y + 4 * sc, fill=gold, width=2)
        c.create_oval(x - 7 * sc, y - 23 * sc, x + 7 * sc, y - 8 * sc,
                      fill=tint((222, 164, 70), y), outline="")      # hair
        c.create_oval(x - 5 * sc, y - 20 * sc, x + 5 * sc, y - 9 * sc,
                      fill=tint((248, 208, 176), y), outline=edge)
        c.create_oval(x - 9 * sc, y - 31 * sc, x + 9 * sc, y - 25 * sc, outline=gold, width=2)
        if horn:                                              # trumpet
            c.create_line(x + face * 4 * sc, y - 12 * sc, x + face * 30 * sc, y - 18 * sc,
                          fill=gold, width=3)
            poly(((face * 28, -18), (face * 39, -26), (face * 39, -10)), gold)

    # -------------------------------------------------------- nebula expanse
    def _ufos(self, t):
        a, c = self.a, self.c
        k = ramp(126, 131, a) * (1 - ramp(150, 156, a))
        if k < 0.05:
            return
        for alt, speed, d, ph in ((130, 40, 1, 0.0), (138, 26, -1, 2.0), (146, 52, 1, 4.0)):
            y = self.sy(alt, 0.9) + 6 * math.sin(t * 1.5 + ph)
            if y < -40 or y > H + 80:
                continue
            x = (ph * 90 + d * t * speed) % (W + 160) - 80
            if int(t * 0.6 + ph) % 3 == 0:                        # tractor beam
                c.create_polygon(x - 10, y + 6, x + 10, y + 6, x + 30, y + 70, x - 30, y + 70,
                                 fill="#b8ffcc", stipple="gray25", outline="")
            c.create_oval(x - 14, y + 1, x + 14, y + 9, fill="#4e5664", outline="")
            c.create_oval(x - 11, y - 14, x + 11, y + 2, fill="#8fe0d8", outline="#3a6a70")
            c.create_oval(x - 27, y - 6, x + 27, y + 6, fill="#a4aebc", outline="#4a5260", width=2)
            for j in range(5):
                lx = x - 18 + j * 9
                on = int(t * 6 + j + ph) % 3 == 0
                c.create_oval(lx - 2, y - 2, lx + 2, y + 2,
                              fill=("#ffe066" if on else "#ff5a5a") if j % 2 else
                              ("#7dff9a" if on else "#5ab0ff"), outline="")

    def _strato_objects(self, t):
        a, c = self.a, self.c
        y = self.sy(42, 0.9)                                      # weather balloon
        if -80 < y < H + 40:
            x = 380 + 10 * math.sin(t * 0.6) - self.px * 0.05
            c.create_line(x, y + 26, x, y + 46, fill="#dfe6f2")
            c.create_rectangle(x - 4, y + 46, x + 4, y + 52, fill="#c8884a", outline="#5a3a1a")
            c.create_oval(x - 17, y - 24, x + 17, y + 26, fill="#eef2f8", outline="#9aa6b8")
            c.create_oval(x - 9, y - 18, x - 2, y - 4, fill="#ffffff", outline="")
        y = self.sy(36, 1.0)                                      # high jet + contrail
        if -20 < y < H + 20:
            x = (t * 55) % (W + 360) - 180
            bgc = self.bg(y)
            c.create_line(x - 4, y + 1, x - 190, y + 1, fill=mixc(bgc, (255, 255, 255), 0.85), width=3)
            c.create_line(x - 4, y + 4, x - 150, y + 4, fill=mixc(bgc, (255, 255, 255), 0.5), width=2)
            self._plane(x, y, 0.8, 1)

    def _plane(self, x, y, sc, d):
        c = self.c
        c.create_polygon(x - 8 * sc * d, y, x + 14 * sc * d, y - 2 * sc, x + 18 * sc * d, y,
                         x + 14 * sc * d, y + 3 * sc, x - 8 * sc * d, y + 3 * sc,
                         fill="#f2f4f8", outline="#8a94a4")
        c.create_polygon(x + 2 * sc * d, y + 2 * sc, x - 6 * sc * d, y + 13 * sc, x - 9 * sc * d, y + 13 * sc,
                         x - 4 * sc * d, y + 2 * sc, fill="#d4d9e2", outline="#8a94a4")
        c.create_polygon(x - 6 * sc * d, y, x - 10 * sc * d, y - 8 * sc, x - 12 * sc * d, y - 8 * sc,
                         x - 10 * sc * d, y, fill="#c84a3c", outline="")

    # -------------------------------------------------------------- sky layer
    def _far_clouds(self, t):
        vis = (1 - ramp(30, 40, self.a)) * 0.9
        if vis < 0.05:
            return
        for alt, x0, sc, p, v in self.far_clouds:
            y = self.sy(alt, p)
            if y < -30 or y > H * 0.8:
                continue
            drift = t * v * 0.5 if self.a >= STREET_TOP else 0.0   # still at street level
            x = (x0 + drift - self.px * p * 0.2) % (W + 200) - 100
            bgc = self.bg(y)
            self._puff(x, y, sc, mixc(bgc, (255, 255, 255), 0.6 * vis),
                       mixc(bgc, (205, 218, 238), 0.45 * vis))

    def _pass_clouds(self, t, front=False):
        """Passing puffs. Far ones are drawn before the airliner, near ones after,
        so the plane flies between cloud layers rather than over or under them."""
        a = self.a
        vis = ramp(18, 24, a) * (1 - ramp(31, 35, a))
        if vis < 0.03:
            return
        for alt, x0, sc, p, v in self.pass_clouds:
            if (p >= 1.05) != front:
                continue
            y = self.sy(alt, p)
            if y < -70 or y > H + 60:
                continue
            x = (x0 + t * v - self.px * p * 0.25) % (W + 300) - 150
            bgc = self.bg(y)
            self._puff(x, y, sc, mixc(bgc, (255, 255, 255), min(1, 0.55 + 0.4 * p) * vis),
                       mixc(bgc, (176, 192, 216), min(1, 0.5 + 0.3 * p) * vis))

    def _sea(self, t):
        a = self.a
        k = ramp(25, 30, a) * (1 - ramp(41, 46, a))
        if k < 0.03:
            return
        top = self.sy(31, 0.35)
        if top > H + 20:
            return
        c = self.c
        for i in range(5):                                         # body, lighter at the top
            y0 = top + 20 + i * 40
            c.create_rectangle(-10, y0, W + 10, H + 20 if i == 4 else y0 + 41,
                               fill=mixc(self.bg(min(H - 1, y0)), lerpc((250, 252, 255), (150, 176, 214), i / 4), k),
                               outline="")
        for row, (dy, col) in enumerate(((10, (186, 204, 228)), (0, (250, 252, 255)))):
            for x0, r, ph in self.sea:
                x = (x0 + t * 3 * (1 + row * 0.5)) % (W + 200) - 100
                y = top + dy + 6 * math.sin(t * 0.3 + ph)
                c.create_oval(x - r, y - r * 0.55, x + r, y + r * 0.5,
                              fill=mixc(self.bg(max(0, min(H - 1, y))), col, k), outline="")

    def _airliner(self, t):
        """An airliner crossing the cloud layer. It is drawn before the passing
        clouds, so puffs drift in front of it and it flies *through* them."""
        y = self.sy(29, 1.0)
        if -20 < y < H + 20:
            x = (W + 140 - t * 30) % (W + 300) - 150
            self.c.create_line(x + 14, y + 1, x + 190, y + 1,
                               fill=mixc(self.bg(y), (255, 255, 255), 0.55), width=3)
            self._plane(x, y, 1.35, -1)

    # ---------------------------------------------------------------- skyline
    def _skyline(self, t):
        a, c = self.a, self.c
        reveal = smooth(ramp(5, 14, a))
        alpha = reveal * (1 - ramp(21, 28, a))
        if alpha < 0.03:
            return
        base_cols = ((176, 198, 226), (138, 162, 198), (100, 124, 164))
        for li, (p, fx, depth, blds) in enumerate(self.layers):
            base = 600 + p * FLOOR_H * (a - 14) + (1 - reveal) * 420
            self.cur_p = p
            shift = -self.px * fx
            if base - 320 > H:
                continue
            col_rgb = lerpc(self.bg(base - 100), base_cols[li], alpha)
            col = hexc(col_rgb)
            # solid city mass under the layer so no sky shows below the rooftops
            c.create_rectangle(-12, base - 40, W + 12, H + 20, fill=col, outline="")
            for bi, (bx, w, h, roof, rows) in enumerate(blds):
                x0, top = bx + shift, base - h
                if top > H + (200 if roof == "crane" else 0) or x0 > W + 40 or x0 + w < -50:
                    continue
                c.create_rectangle(x0, top, x0 + w, min(H + 20, base + 20), fill=col, outline="")
                if depth > 0.7:
                    c.create_rectangle(x0 + w - 5, top, x0 + w, min(H + 20, base + 20),
                                       fill=hexc(lerpc(col_rgb, (30, 40, 70), 0.25)), outline="")
                mid = x0 + w / 2
                if roof == "crane":
                    self._site_crane(li, bi, x0, w, base, h, col_rgb)
                elif roof == "antenna":
                    c.create_line(mid, top, mid, top - 18, fill=col, width=2)
                elif roof == "slope":
                    c.create_polygon(x0 - 2, top, x0 + w + 2, top, mid, top - 18, fill=col, outline="")
                elif roof == "step":
                    c.create_rectangle(x0 + w * 0.2, top - 14, x0 + w * 0.8, top, fill=col, outline="")
                elif roof == "spire":
                    c.create_polygon(mid - 6, top, mid + 6, top, mid, top - 30, fill=col, outline="")
                elif roof == "deco":
                    c.create_rectangle(x0 + w * 0.12, top - 20, x0 + w * 0.88, top, fill=col, outline="")
                    c.create_rectangle(x0 + w * 0.25, top - 38, x0 + w * 0.75, top - 20, fill=col, outline="")
                    c.create_rectangle(x0 + w * 0.38, top - 54, x0 + w * 0.62, top - 38, fill=col, outline="")
                    c.create_line(mid, top - 54, mid, top - 84, fill=col, width=2)
                if li >= 1 and roof in ("antenna", "spire", "deco") and int(t * 1.4 + bx) % 2:
                    ty = top - (18 if roof == "antenna" else 30 if roof == "spire" else 84)
                    c.create_oval(mid - 2, ty - 2, mid + 2, ty + 2, fill="#ff3b30", outline="")
                if rows and top < H:
                    for dy, warm in rows:
                        y = top + dy
                        if y > H:
                            break
                        wc = lerpc(col_rgb, (255, 226, 150) if warm else (214, 232, 255), 0.5 * alpha)
                        c.create_line(x0 + 4, y, x0 + w - 7, y, fill=hexc(wc), width=3, dash=(3, 5))

    def _site_crane(self, li, bi, x0, w, base, h, col_rgb):
        """A still tower crane beside a half-built tower, in the skyline's tint:
        a few stacked blocks, a block hanging from the hook above the tower."""
        c = self.c
        d = self.sites[(li, bi)]
        seg, blocks = 13, 2
        body = hexc(col_rgb)
        ink = hexc(lerpc(col_rgb, (24, 34, 64), 0.42))
        blk = hexc(lerpc(col_rgb, (255, 255, 255), 0.3))
        for i in range(blocks):                          # the stack so far
            y1 = base - h - i * seg
            c.create_rectangle(x0, y1 - seg, x0 + w, y1 + 1, fill=body, outline=blk)
        mx = x0 + w + 5 if d > 0 else x0 - 5
        ym = base - max(h + 5 * seg + 46, 320 if li == 0 else 285)    # clear of the rooftops
        c.create_line(mx - 2, base, mx - 2, ym, fill=ink, width=2)            # mast
        c.create_line(mx + 2, base, mx + 2, ym, fill=ink, width=2)
        zig = []
        for j in range(int((base - ym) // 9) + 1):
            zig += [mx + (2 if j % 2 else -2), base - j * 9]
        c.create_line(zig, fill=ink)
        xj, xc = mx + d * (w + 48), mx - d * 20
        c.create_rectangle(min(xj, xc), ym, max(xj, xc), ym + 4, fill=ink, outline="")   # jib
        c.create_rectangle(xc - 5, ym + 3, xc + 5, ym + 14, fill=ink, outline="")        # counterweight
        c.create_polygon(mx - 3, ym, mx + 3, ym, mx, ym - 16, fill=ink, outline="")
        c.create_line(mx, ym - 16, xj, ym, fill=ink)
        c.create_line(mx, ym - 16, xc, ym, fill=ink)
        xt = x0 + w / 2                                   # hook over the tower, block hanging
        y_b = base - h - blocks * seg - 30
        c.create_line(xt, ym + 4, xt, y_b - seg, fill=ink)
        c.create_rectangle(xt - 7, y_b - seg, xt + 7, y_b, fill=blk, outline=ink)

    def _lowrise(self):
        a, c = self.a, self.c
        vis = 1 - ramp(10, 18, a)
        if vis < 0.05:
            return
        base = GROUND - 6 + 0.1 * FLOOR_H * a
        if base - 70 > H:
            return
        shift = -self.px * 0.12
        c.create_rectangle(-12, base - 4, W + 12, H + 20,
                           fill=mixc(self.bg(base), (124, 136, 150), 0.85 * vis), outline="")
        for x, w, h, kind in self.lowrise:
            x0, top = x + shift, base - h
            if kind == "tree":
                col = mixc(self.bg(top), (86, 128, 100), 0.8 * vis)
                c.create_oval(x0, top, x0 + w, top + h * 0.8, fill=col, outline="")
                continue
            col = mixc(self.bg(top), (132, 150, 176) if kind == "block" else (150, 136, 140), 0.85 * vis)
            c.create_rectangle(x0, top, x0 + w, base + 10, fill=col, outline="")
            if kind == "house":
                c.create_polygon(x0 - 3, top, x0 + w + 3, top, x0 + w / 2, top - 14,
                                 fill=mixc(self.bg(top), (110, 84, 84), 0.85 * vis), outline="")

    # ----------------------------------------------------------------- street
    def _street(self, s):
        """A simple, still construction site: half-built towers that scroll past
        as you climb, on a plain dirt yard behind a row of concrete barriers."""
        gy = GROUND + s.cam_y
        for b in self.flank:
            if gy - b[2] > H:
                continue
            self._site_building(gy, *b)
        if gy > H + 12:
            return
        self._yard(gy)

    def _site_building(self, gy, x, w, h, rgb, roof, seed):
        """Glass on the finished lower storeys, a bare concrete frame above."""
        c = self.c
        sh = 32                                          # storey height
        n = max(4, int(h // sh))
        clad = min(n - 2, max(1, int(n * (0.3 + 0.1 * (seed % 5)))))
        conc = (178, 176, 170)
        edge = mixc(conc, (30, 28, 26), 0.55)
        slab = hexc(lerpc(conc, (255, 255, 255), 0.25))
        y_clad, y_top = gy - clad * sh, gy - n * sh
        glass = lerpc((92, 138, 182), (136, 176, 208), (seed % 4) / 4)
        c.create_rectangle(x, y_clad, x + w, gy + 4, fill=hexc(glass), outline=edge, width=2)
        for i in range(1, clad):
            c.create_line(x, gy - i * sh, x + w, gy - i * sh, fill=mixc(glass, (255, 255, 255), 0.4))
        cols = 3 if w >= 56 else 2
        for k in range(cols + 1):                        # columns, with a rebar stub on top
            cx = x + 3 + k * (w - 6) / cols
            c.create_rectangle(cx - 2.5, y_top, cx + 2.5, y_clad, fill=hexc(conc), outline=edge)
            c.create_line(cx, y_top, cx, y_top - 10, fill="#8a4a2a", width=2)
        for i in range(clad, n + 1):                     # floor slabs
            ys = gy - i * sh
            c.create_rectangle(x - 3, ys, x + w + 3, ys + 6, fill=slab, outline=edge)

    def _yard(self, gy):
        """Plain dirt ground deepening toward the viewer, with concrete barriers."""
        c = self.c
        c.create_rectangle(-12, gy - 6, W + 12, gy + 5, fill="#a89a82", outline="")
        for x in range(-20, W + 30, 34):                 # precast concrete barriers
            c.create_polygon(x, gy + 5, x + 3, gy - 8, x + 25, gy - 8, x + 28, gy + 5,
                             fill="#bdbab2" if (x // 34) % 2 else "#a9a69e", outline="#6a6862")
        far, near = (182, 156, 118), (92, 66, 42)
        y = gy + 5
        for i, hgt in enumerate((6, 8, 11, 15, 20, 27, 70)):
            c.create_rectangle(-12, y, W + 12, y + hgt + 1,
                               fill=mixc(far, near, (i / 6) ** 0.8), outline="")
            y += hgt

    # -------------------------------------------------------------------- hud
    def _shadow(self, x, y, text, font, fill, anchor="center", shadow="#101828"):
        for dx, dy in ((-1, 1), (1, 1), (0, 2)):
            self.pool.text(x + dx, y + dy, text=text, font=font, fill=shadow, anchor=anchor)
        self.pool.text(x, y, text=text, font=font, fill=fill, anchor=anchor)

    def draw_hud(self, s):
        c, a = self.c, self.a
        name = A.ZONES[max(0, self.zone)][1]
        # zone banner
        age = s.time - self.banner_t0
        if 0 <= age < 2.8 and s.status != "paused":
            slide = 1 - smooth(age / 0.35)
            fade = 1 - ramp(2.0, 2.8, age)
            y = 128 - slide * 18
            bgc = self.bg(y)
            f = ("Arial", 20, "bold")
            self._shadow(W / 2, y, "\u25B2 " + name, f, mixc(bgc, (255, 255, 255), fade),
                         shadow=mixc(bgc, (16, 24, 40), fade))
