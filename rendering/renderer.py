"""Draws a GameState onto a Tk canvas. Holds no game logic."""
import math
import time
import sys
import random
from game.models import W, H, GROUND, FLOOR_H
from . import assets as A
from .backdrop import Backdrop


def speed_up(canvas):
    """Give ``canvas`` a lean create_* path.

    tkinter's create_* spends more time preparing options in Python
    (_options / _cnfmerge / _flatten) than Tk spends making the item. The
    renderer only passes plain values (numbers, strings, tuples), which Tcl
    takes as they are, so they go straight to ``tk.call``. Anything unusual
    falls back to tkinter's own path.
    """
    call, w, slow = canvas.tk.call, canvas._w, canvas._create

    def create(item_type, args, kw):
        if args and isinstance(args[-1], dict):          # cnf dict: rare, use tkinter
            return slow(item_type, args, kw)
        if len(args) == 1 and isinstance(args[0], (list, tuple)):
            args = args[0]
        opts = []
        for k, v in kw.items():
            if v is None or callable(v):
                return slow(item_type, args, kw)
            opts.append("-" + k)
            opts.append(v)
        return call(w, "create", item_type, *args, *opts)

    canvas._create = create


# eye line for the blocks' perspective (see Renderer._persp)
PERSP_EYE, PERSP_BAND = 320, 70
TOP_H, UNDER_H = 8, 7

class _Tagged:
    """Canvas proxy: every create_* call gets ``tags=self.tag``.

    Lets the existing drawing helpers build a cached group of canvas items
    without being rewritten.
    """

    def __init__(self, canvas):
        self._c = canvas
        self.tag = ("x",)
        self.extra = None          # optional callable adding one more tag per item
        for name in dir(canvas):
            if name.startswith("create_"):
                setattr(self, name, self._wrap(getattr(canvas, name)))

    def _wrap(self, fn):
        def create(*a, **k):
            k["tags"] = self.tag if self.extra is None else self.tag + (self.extra(),)
            return fn(*a, **k)
        return create

    def __getattr__(self, name):
        return getattr(self._c, name)


class _TextPool:
    """Reusable text items. Creating or re-laying-out Tk text is slow (font
    layout), so every text() call keeps its own item from frame to frame and
    only touches it when something changed.

    Items are keyed by *where* they are drawn (the calling line, plus a count
    for repeated calls from that line), not by call order: a popup appearing
    no longer shifts every HUD label into a different item, which used to
    re-lay-out all the HUD text on each perfect drop.
    """

    HELPERS = ("_otext", "_shadow")             # look through these to the real caller

    def __init__(self, canvas):
        self.c = canvas
        self.reset()

    def begin(self):
        self.count = {}

    def text(self, x, y, **kw):
        kw.setdefault("anchor", "center")
        f = sys._getframe(1)
        if f.f_code.co_name in self.HELPERS:
            f = f.f_back
        site = (f.f_code, f.f_lineno)
        k = self.count.get(site, 0)
        self.count[site] = k + 1
        key, sig = (site, k), ((x, y), kw)
        slot = self.slots.get(key)
        if slot is None:
            item = self.c.create_text(x, y, tags=("txt", "tw"), **kw)
            self.slots[key] = [item, sig, False]
        elif slot[1] != sig or slot[2]:
            self.c.coords(slot[0], x, y)
            if slot[1][1] != kw or slot[2]:       # only moved: keep the layout
                self.c.itemconfigure(slot[0], state="normal", **kw)
            slot[1], slot[2] = sig, False
        self.seen.add(key)

    def end(self):
        for key, slot in self.slots.items():
            if key not in self.seen and not slot[2]:
                self.c.itemconfigure(slot[0], state="hidden")
                slot[2] = True
        self.seen = set()
        self.c.tag_raise("txt")

    def reset(self):
        self.slots, self.seen, self.count = {}, set(), {}


class _FxPool:
    """Reusable canvas items for effects. Moving an item is far cheaper than
    deleting it and creating a new one every frame."""

    def __init__(self, canvas):
        self.c = canvas
        self.reset()

    def reset(self):
        self.items = {}        # kind -> [[item, options, hidden], ...]
        self.used = {}

    def begin(self):
        self.used = dict.fromkeys(self.items, 0)

    def draw(self, kind, coords, **options):
        """``kind`` is "line", "oval", "rectangle" or "polygon"."""
        slots = self.items.setdefault(kind, [])
        i = self.used.get(kind, 0)
        self.used[kind] = i + 1
        if i == len(slots):
            item = getattr(self.c, "create_" + kind)(*coords, tags=("fx", "tw"), **options)
            slots.append([item, options, False])
            return
        slot = slots[i]
        self.c.coords(slot[0], *coords)
        if slot[1] != options or slot[2]:        # restyle only when needed
            self.c.itemconfigure(slot[0], state="normal", **options)
            slot[1], slot[2] = options, False

    def warm(self):
        """Create hidden items up front, so the first big burst only moves
        items instead of creating a hundred of them in one frame."""
        for kind, n in FX_WARM:
            slots = self.items.setdefault(kind, [])
            make = getattr(self.c, "create_" + kind)
            coords = (0, 0, 1, 1, 2, 0) if kind == "polygon" else (0, 0, 1, 1)
            while len(slots) < n:
                slots.append([make(*coords, state="hidden", tags=("fx", "tw")), None, True])

    def end(self):
        for kind, slots in self.items.items():
            for slot in slots[self.used.get(kind, 0):]:
                if not slot[2]:
                    self.c.itemconfigure(slot[0], state="hidden")
                    slot[2] = True
        self.c.tag_raise("fx")


BD_HZ = 20.0      # backdrop rebuild rate; in between, its layers slide with the camera
FX_WARM = (("line", 90), ("polygon", 40), ("rectangle", 40), ("oval", 40))


class Renderer:
    """Frame cost is kept flat by not rebuilding what has not changed:

    * ``bd``  items - the backdrop. Rebuilt only while the camera/altitude is
      moving, otherwise at BD_HZ for ambient animation.
    * ``tw``  items - tower floors and foundations. Built once, then moved.
    * everything else (crane, falling floors, fx, HUD) is rebuilt each frame.
    """

    def __init__(self, canvas):
        speed_up(canvas)
        self.c = canvas
        self.bd = Backdrop(canvas)
        self.tg = _Tagged(canvas)
        self.pool = _TextPool(canvas)
        self.bd.pool = self.pool
        self.fx = _FxPool(canvas)
        self.cache = {}
        self._uid = 0
        self._state = None
        self._key = None
        self._bd_t = -9.0
        self._shake = (0, 0)
        self._raise = False
        self._jib, self._jib_y, self._district, self._lift = None, 0.0, 0, 0.0
        # Screen shake scrolls the view instead of moving every item: scrolling
        # is one call however many items are on the canvas.
        canvas.configure(xscrollincrement=1, yscrollincrement=1, confine=False)

    def draw(self, s):
        c = self.c
        if s is not self._state:                 # new game / mode: start clean
            c.delete("all")
            self.cache.clear()
            self.pool.reset()
            self.fx.reset()
            self.fx.warm()
            self.bd.kept.clear()
            self.bd.twinkle.clear()
            self._jib, self._jib_y, self._district = None, 0.0, 0
            self._state, self._key, self._bd_t = s, None, -9.0
        c.delete("!bd&&!tw")

        bd = self.bd
        bd.tick(s)
        # The backdrop (~400-700 items) is fully rebuilt at most BD_HZ times a
        # second. When the camera moves in between, each depth layer is slid
        # by its own parallax with one move() call instead of being redrawn.
        # Kept layers (stars, nebula, galaxy) are never rebuilt on this timer.
        key = (round(bd.a * FLOOR_H), round(s.cam_y))
        if self._key is not None and key != self._key:
            a0, cam0 = self._bd_ref
            da, dc = (bd.a - a0) * FLOOR_H, s.cam_y - cam0
            slides = list(bd.ptags.items()) + [(n, e[1]) for n, e in bd.kept.items()]
            for tag, p in slides:
                dy = dc if p == "cam" else da * p
                if abs(dy) > 0.01:
                    c.move(tag, 0, dy)
            self._key, self._bd_ref = key, (bd.a, s.cam_y)
        if self._key is None or s.time - self._bd_t >= 1.0 / BD_HZ or s.time < self._bd_t:
            c.delete("bd&&!keep")
            self.tg.tag, self.tg.extra = ("bd",), bd.ptag
            bd.c = self.tg
            try:
                bd.draw(s)
            finally:
                bd.c, self.tg.extra = c, None
            c.tag_lower("bd")
            self._key, self._bd_t, self._bd_ref = key, s.time, (bd.a, s.cam_y)
        night, space = bd.night, bd.space

        if s.district != self._district:        # city build: a fresh row of plots
            for e in self.cache.values():
                c.delete(e[3])
            self.cache.clear()
            self._district = s.district
        used, order, late = set(), [], []
        for i, b in enumerate(s.buildings):
            self._building(s, b, i, i == s.current and s.status != "won",
                           night, space, used, order, late)
        self._sweep(s, used)
        if self._raise:
            for tag in order:
                c.tag_raise(tag)
            self._raise = False
        for fn in late:
            fn()
        self._jib_group(night)

        for d in s.debris:
            self._floor(d.x - s.rules.floor_w / 2, d.y + s.cam_y, s.rules.floor_w, d.style,
                        pal=self._block_pal(s), night=night)
        if s.falling:
            f = s.falling
            self._floor(f.x - s.rules.floor_w / 2, f.y + s.cam_y, s.rules.floor_w, f.style,
                        pal=self._block_pal(s), night=night)
        self._fx_world(s)
        self._crane(s, night)
        self._alien_ship(s)
        shake = ((round(random.uniform(-1, 1) * s.shake), round(random.uniform(-1, 1) * s.shake))
                 if s.shake > 0 else (0, 0))
        if shake != self._shake:
            c.xview_scroll(self._shake[0] - shake[0], "units")
            c.yview_scroll(self._shake[1] - shake[1], "units")
            self._shake = shake
        if s.flash > 0:                       # edge flash: no full-screen overlay
            c.create_rectangle(5, 5, W - 5, H - 5, outline="#fff6b0", width=10)
        self.pool.begin()
        self._start_marker(s)
        self._popups(s)
        self._hud(s)
        self.bd.draw_hud(s)
        self._overlay(s)
        self.pool.end()

    # ---------- cached item groups ----------
    def _group(self, key, sig, x, y, build, used, order):
        """Show the cached group ``key`` at (x, y); (re)build it if its look changed."""
        c = self.c
        e = self.cache.get(key)
        if e is None or e[2] != sig:
            if e:
                c.delete(e[3])
            tag = "g%d" % self._uid
            self._uid += 1
            self.tg.tag = (tag, "tw")
            self.c = self.tg
            try:
                build(x, y)
            finally:
                self.c = c
            e = self.cache[key] = [x, y, sig, tag, True]
            self._raise = True
        else:
            if abs(x - e[0]) > 0.01 or abs(y - e[1]) > 0.01:
                c.move(e[3], x - e[0], y - e[1])
                e[0], e[1] = x, y
            if not e[4]:
                c.itemconfigure(e[3], state="normal")
                e[4] = True
        used.add(key)
        order.append(e[3])

    def _sweep(self, s, used):
        """Hide cached groups that are off-screen, delete ones whose floor is gone."""
        c = self.c
        for key in list(self.cache):
            if key in used:
                continue
            e = self.cache[key]
            bi, i = key
            gone = bi >= len(s.buildings) or (i != "f" and i >= len(s.buildings[bi].floors))
            if gone:
                c.delete(e[3])
                del self.cache[key]
            elif e[4]:
                c.itemconfigure(e[3], state="hidden")
                e[4] = False

    # ---------- buildings ----------
    @staticmethod
    def _block_pal(s):
        """City Build paints every floor of a building in that building's colour,
        so blocks that are hanging or falling must use it too."""
        return s.building.palette if s.mode == "city" else None

    def _persp(self, cy):
        """Perspective of a block whose centre is at screen height ``cy``.

        The eye is level with PERSP_EYE: a block above it is seen from below
        (underside shows, top hidden), a block below it is seen from above (top
        shows, underside hidden), and at the eye line neither shows. Returns
        (top face height, underside height, vertical shift of the far edge)."""
        k = max(-1.0, min(1.0, (cy - PERSP_EYE) / PERSP_BAND))
        top, under = TOP_H * max(k, 0.0), UNDER_H * max(-k, 0.0)
        return top, under, under - top

    def _floor(self, x, y, w, style, pal=None, door=False, sq=0.0, glow=0.0, shine=-1.0,
               night=0.0, placed=False):
        """Draw one floor block. ``placed`` floors are part of the tower, which
        is always below the eye line, so they only ever show their top."""
        idx = style % len(A.PALETTES) if pal is None else pal
        wall, edge, roof_c, trim = A.PALETTES[idx]
        c = self.c
        hh = FLOOR_H * (1 - sq)
        y += FLOOR_H - hh
        w2 = w * (1 + sq * 0.5)
        x -= (w2 - w) / 2
        if y > H + 8 or y + hh < -12:
            return
        wall_rgb, edge_rgb = A.hex_rgb(wall), A.hex_rgb(edge)
        shadow = A.mix(wall_rgb, (20, 16, 12), 0.42)
        under = A.mix(wall_rgb, (10, 8, 6), 0.58)
        hi = A.mix(wall_rgb, (255, 255, 255), 0.22)
        top_c = A.mix(A.hex_rgb(trim), (255, 255, 255), 0.12)
        mortar = A.mix(wall_rgb, edge_rgb, 0.4)
        d = 12
        up, dn, sh = (TOP_H, 0.0, -TOP_H) if placed else self._persp(y + hh / 2)

        if glow > 0:
            on = int(glow * 12) % 2
            c.create_rectangle(x - 5, y + min(0, sh) - 4, x + w2 + d + 4, y + hh + max(0, sh) + 4,
                               fill="", outline="#ffd700" if on else "#fff6b0", width=3)

        # Right face: its far edge sits higher (seen from above) or lower (from below)
        c.create_polygon(x + w2, y,
                         x + w2 + d, y + sh,
                         x + w2 + d, y + hh + sh,
                         x + w2, y + hh,
                         fill=shadow, outline=edge, width=2)
        if dn > 0.5:       # underside, only for a block above the eye line
            c.create_polygon(x, y + hh,
                             x + w2, y + hh,
                             x + w2 + d, y + hh + sh,
                             x + d, y + hh + sh,
                             fill=under, outline=edge, width=2)
        if up > 0.5:       # top, only for a block below the eye line
            c.create_polygon(x, y,
                             x + w2, y,
                             x + w2 + d, y + sh,
                             x + d, y + sh,
                             fill=top_c, outline=edge, width=2)
            c.create_line(x + d * 0.35, y - up * 0.35, x + w2 + d * 0.35, y - up * 0.35, fill=hi)
        # Front face: wall, shade toward the bottom, corner pilasters
        c.create_rectangle(x, y, x + w2, y + hh, fill=wall, outline=edge, width=2)
        c.create_rectangle(x + 1, y + hh * 0.6, x + w2 - 1, y + hh - 1,
                           fill=A.mix(wall_rgb, (20, 16, 12), 0.1), outline="")
        c.create_rectangle(x + 1, y + 1, x + 5, y + hh - 1, fill=hi, outline="")
        c.create_rectangle(x + w2 - 5, y + 1, x + w2 - 1, y + hh - 1,
                           fill=A.mix(wall_rgb, (20, 16, 12), 0.22), outline="")
        # Brick courses
        for row in range(1, 4):
            by = y + 6 + (hh - 8) * row / 4
            c.create_line(x + 2, by, x + w2 - 1, by, fill=mortar)
            offset = (w2 / 5) if row % 2 else 0
            bx = x + 4 + offset
            while bx < x + w2 - 3:
                c.create_line(bx, by - (hh - 8) / 4, bx, by, fill=mortar)
                bx += w2 / 2.6
        # floor slab at the bottom and a cornice ledge at the top
        c.create_rectangle(x + 1, y + hh - 4, x + w2 - 1, y + hh - 1, fill=mortar, outline="")
        c.create_rectangle(x - 2, y, x + w2 + 2, y + 5, fill=top_c, outline=edge)
        c.create_line(x + 1, y + 7, x + w2 - 1, y + 7, fill=shadow)

        kind = style % 3
        lit_bias = 0.25 + 0.75 * night
        if door:
            self._door(c, x, y, w2, hh, edge)
        else:
            self._windows(c, x, y, w2, hh, edge, style, kind, lit_bias)

        if shine >= 0:
            bx = x - 16 + (w2 + 32) * shine
            l, r = max(x, bx), min(x + w2, bx + 16)
            if r > l:
                c.create_rectangle(l, y, r, y + hh, fill="white", stipple="gray50", outline="")

    def _windows(self, c, x, y, w2, hh, edge, style, kind, lit_bias):
        n_win = 2 if w2 < 50 else 3
        margin = w2 * 0.14
        span = w2 - 2 * margin
        ww = min(13, span / n_win * 0.55)
        top, bot = y + hh * 0.22, y + hh * 0.78
        for k in range(n_win):
            cx = x + margin + span * (k + 0.5) / n_win
            lit = ((style * 7 + k * 3) % 5) < (2 + 2 * lit_bias)
            fill = A.WINDOW_ON if lit else (A.WINDOW_DAY if lit_bias < 0.45 else A.WINDOW_OFF)
            if kind == 1:
                # arched
                pts = (cx - ww / 2, bot, cx - ww / 2, top + 6, cx, y + hh * 0.12,
                       cx + ww / 2, top + 6, cx + ww / 2, bot)
                c.create_polygon(*pts, fill=fill, outline=edge, width=2)
                c.create_line(cx, top + 2, cx, bot - 1, fill=edge)
            elif kind == 2:
                # ribbon / office
                c.create_rectangle(cx - ww / 2, top, cx + ww / 2, bot, fill=fill, outline=edge, width=2)
                c.create_line(cx - ww / 2, y + hh * 0.5, cx + ww / 2, y + hh * 0.5, fill=edge)
            else:
                c.create_rectangle(cx - ww / 2, top, cx + ww / 2, bot, fill=fill, outline=edge, width=2)
                c.create_line(cx, top + 1, cx, bot - 1, fill=edge)
                c.create_line(cx - ww / 2 + 1, y + hh * 0.5, cx + ww / 2 - 1, y + hh * 0.5, fill=edge)
            if kind != 1:                                         # lintel
                c.create_rectangle(cx - ww / 2 - 2, top - 3, cx + ww / 2 + 2, top,
                                   fill=edge, outline="")
            if not lit:                                           # glass glint
                c.create_line(cx - ww / 2 + 2, top + 6, cx - ww / 2 + 5, top + 3, fill="#ffffff")
            c.create_rectangle(cx - ww / 2 - 3, bot, cx + ww / 2 + 3, bot + 3,  # sill
                               fill="#ece6d8", outline=edge)
            # occasional balcony
            if kind == 0 and (style + k) % 4 == 0:
                c.create_rectangle(cx - ww / 2 - 3, bot - 3, cx + ww / 2 + 3, bot + 3,
                                   fill="", outline=edge, width=1)

    def _door(self, c, x, y, w2, hh, edge):
        dx = x + w2 * 0.5
        dw = min(16, w2 * 0.26)
        top = y + hh * 0.42
        # steps
        c.create_rectangle(dx - dw / 2 - 4, y + hh - 5, dx + dw / 2 + 4, y + hh,
                           fill="#9a9a92", outline=edge)
        c.create_rectangle(dx - dw / 2, top, dx + dw / 2, y + hh - 1,
                           fill="#5a3a22", outline=edge, width=2)
        c.create_arc(dx - dw / 2, top - dw / 2, dx + dw / 2, top + dw / 2,
                     start=0, extent=180, style="arc", outline=edge, width=2)
        c.create_oval(dx + dw / 2 - 5, (top + y + hh) / 2, dx + dw / 2 - 2,
                      (top + y + hh) / 2 + 3, fill="#d4b45a", outline="")
        # transom window
        tw = dw * 0.7
        c.create_rectangle(dx - tw / 2, y + hh * 0.18, dx + tw / 2, y + hh * 0.34,
                           fill=A.WINDOW_DAY, outline=edge, width=1)

    def _building(self, s, b, bi, active, night, space, used, order, late):
        c, cam, w = self.c, s.cam_y, b.floor_w
        gy = GROUND + cam
        pal = b.palette if s.mode == "city" else None
        nq = round(night * 5) / 5.0           # quantised: windows re-light in 5 steps
        # Foundation (cached group, moved with the camera)
        if gy < H + 20 and space < 0.85:
            bw = b.base_w

            def build_found(x, y, b=b, bw=bw):
                cc = self.c
                cc.create_polygon(b.base_x - bw / 2, y - 6, b.base_x + bw / 2, y - 6,
                                  b.base_x + bw / 2 + 8, y + 8, b.base_x - bw / 2 - 4, y + 8,
                                  fill="#7a7a74", outline="#4a4a46", width=2)
                cc.create_rectangle(b.base_x - bw / 2, y - 8, b.base_x + bw / 2, y - 2,
                                    fill="#9a9a92", outline="#555", width=2)
            self._group((bi, "f"), (bw, b.base_x), 0, gy, build_found, used, order)
            if s.mode == "city" and active:
                late.append(lambda x=b.base_x, y=gy: c.create_text(
                    x, y + 22, text="\u25B2", fill="#ffe14d", font=("Arial", 14, "bold")))
        n = b.count
        # floors still animating (squash / glow / shine) and everything above them
        # are drawn directly each frame; settled floors come from the cache.
        first_anim = n
        for i in range(n - 1, -1, -1):
            fl = b.floors[i]
            age = s.time - fl.born
            if (i == n - 1 and age < 1.0) or (fl.perfect and age < 0.7):
                first_anim = i
            elif i < n - 1 and age >= 1.0:
                break
        for i, fl in enumerate(b.floors):
            y = GROUND - (i + 1) * FLOOR_H + cam
            if y > H + 8 or y + FLOOR_H < -12:        # same limits as _floor
                continue
            x = fl.x + fl.u - w / 2
            door = (i == 0)
            if i < first_anim:
                def build(px, py, fl=fl, door=door, nq=nq):
                    self._floor(px, py, w, fl.style, pal, door, 0.0, 0.0, -1.0, nq, placed=True)
                    if fl.perfect:
                        self.c.create_oval(px + 3, py + 3, px + 8, py + 8,
                                           fill="#ffd700", outline="")
                self._group((bi, i), (fl.style, pal, door, nq, w, fl.perfect), x, y,
                            build, used, order)
            else:
                age = s.time - fl.born
                sq = (fl.amp * math.exp(-7 * age) * math.cos(20 * age)
                      if (i == n - 1 and age < 1.0) else 0.0)
                glow = (0.7 - age) if (fl.perfect and age < 0.7) else 0.0
                shine = age / 0.5 if (fl.perfect and age < 0.5) else -1.0

                def live(x=x, y=y, fl=fl, door=door, sq=sq, glow=glow, shine=shine):
                    self._floor(x, y, w, fl.style, pal, door, sq, glow, shine, night,
                                placed=True)
                    if fl.perfect:
                        c.create_oval(x + 3, y + 3, x + 8, y + 8, fill="#ffd700", outline="")
                late.append(live)
        if b.done and n:
            late.append(lambda: self._roof(b, cam, pal if pal is not None else b.palette, night))
        elif n and active and space > 0.2:
            top = b.floors[-1]
            x, y = top.x + top.u, GROUND - n * FLOOR_H + cam

            def antenna(x=x, y=y):
                c.create_line(x, y, x, y - 18, fill="#cfd6de", width=2)
                c.create_line(x - 6, y - 10, x + 6, y - 10, fill="#cfd6de")
            late.append(antenna)

    def _roof(self, b, cam, pal, night):
        w = b.floor_w
        x = b.floors[-1].x + b.floors[-1].u - w / 2
        y = GROUND - b.count * FLOOR_H + cam
        colours = A.PALETTES[pal % len(A.PALETTES)]
        draw = getattr(self, "_roof_" + b.roof_style, self._roof_gable)
        draw(x, y, w, *colours, night)

    def _roof_gable(self, x, y, w, wall, edge, roof, trim, night):
        c = self.c
        c.create_polygon(x - 8, y + 2, x + w + 16, y + 2, x + w / 2 + 4, y - 26,
                         fill=roof, outline="#222", width=2)
        c.create_polygon(x - 8, y + 2, x + w / 2 + 4, y - 26, x - 2, y + 2,
                         fill=trim, outline="")
        c.create_rectangle(x + w * 0.7, y - 22, x + w * 0.7 + 8, y - 4, fill="#6a4636", outline="#222")
        c.create_rectangle(x + w * 0.7 - 1, y - 25, x + w * 0.7 + 9, y - 21, fill="#4a3228", outline="#222")
        if night > 0.4:
            c.create_rectangle(x + w * 0.7 + 2, y - 32, x + w * 0.7 + 6, y - 25,
                               fill="#8899aa", outline="")

    def _roof_pyramid(self, x, y, w, wall, edge, roof, trim, night):
        c, cx = self.c, x + w / 2 + 5
        dark = A.mix(A.hex_rgb(roof), (10, 8, 6), 0.35)
        c.create_polygon(x - 8, y + 2, x + w + 16, y + 2, cx, y - 38, fill=roof, outline="#222", width=2)
        c.create_polygon(cx, y - 38, x + w + 16, y + 2, cx + 7, y + 2, fill=dark, outline="")
        c.create_line(cx, y - 38, x - 8, y + 2, fill=trim, width=2)
        c.create_line(cx, y - 38, cx, y - 48, fill="#444", width=2)
        c.create_oval(cx - 3, y - 52, cx + 3, y - 46, fill="#f2c43c", outline="#7a5a10")

    def _roof_dome(self, x, y, w, wall, edge, roof, trim, night):
        c, cx = self.c, x + w / 2 + 5
        c.create_arc(x - 4, y - 40, x + w + 14, y + 40, start=0, extent=180, style="chord",
                     fill=roof, outline="#222", width=2)
        for k in (1, 2, 3):                                   # ribs
            r = w * 0.19 * k
            c.create_arc(cx - r, y - 40, cx + r, y + 40, start=0, extent=180, style="arc",
                         outline=trim, width=1)
        c.create_arc(x + 4, y - 34, x + w * 0.5, y + 24, start=70, extent=60, style="arc",
                     outline="#ffffff", width=2)
        c.create_rectangle(cx - 4, y - 48, cx + 4, y - 38, fill=trim, outline="#222")
        c.create_line(cx, y - 48, cx, y - 58, fill="#444", width=2)
        c.create_oval(cx - 3, y - 62, cx + 3, y - 56, fill="#f2c43c", outline="#7a5a10")

    def _roof_flat(self, x, y, w, wall, edge, roof, trim, night):
        c = self.c
        c.create_rectangle(x - 3, y - 5, x + w + 15, y + 2, fill=trim, outline="#222", width=2)
        c.create_rectangle(x + 6, y - 22, x + 28, y - 5, fill=wall, outline=edge, width=2)   # stairwell
        c.create_rectangle(x + 14, y - 16, x + 20, y - 5, fill="#4a3a2a", outline="")
        tx = x + w * 0.62                                                                     # water tank
        for dx in (-6, 6):
            c.create_line(tx + dx, y - 5, tx + dx, y - 18, fill="#3a2e28", width=2)
        c.create_rectangle(tx - 9, y - 34, tx + 9, y - 18, fill="#8a5a3a", outline="#3a2418")
        c.create_polygon(tx - 10, y - 34, tx + 10, y - 34, tx, y - 42, fill="#6a4228", outline="#3a2418")
        c.create_rectangle(x + w * 0.3, y - 12, x + w * 0.3 + 14, y - 5, fill="#9aa2aa", outline="#555")
        c.create_line(x + w + 8, y - 5, x + w + 8, y - 30, fill="#333", width=2)
        c.create_line(x + w + 2, y - 24, x + w + 14, y - 24, fill="#333")

    def _roof_tower(self, x, y, w, wall, edge, roof, trim, night):
        c, cx = self.c, x + w / 2 + 5
        c.create_rectangle(x - 3, y - 5, x + w + 15, y + 2, fill=trim, outline="#222", width=2)
        c.create_rectangle(cx - 15, y - 36, cx + 15, y - 5, fill=wall, outline=edge, width=2)
        c.create_oval(cx - 8, y - 32, cx + 8, y - 16, fill="#f8f4e4", outline="#333", width=2)
        c.create_line(cx, y - 24, cx, y - 30, fill="#222", width=2)
        c.create_line(cx, y - 24, cx + 4, y - 22, fill="#222", width=2)
        c.create_polygon(cx - 18, y - 36, cx + 18, y - 36, cx, y - 60, fill=roof, outline="#222", width=2)
        c.create_line(cx, y - 60, cx, y - 70, fill="#444", width=2)
        c.create_polygon(cx, y - 70, cx + 12, y - 66, cx, y - 62, fill="#d8342c", outline="")

    def _roof_helipad(self, x, y, w, wall, edge, roof, trim, night):
        c = self.c
        c.create_rectangle(x - 3, y - 4, x + w + 15, y + 2, fill=trim, outline="#222", width=2)
        c.create_oval(x + 2, y - 15, x + w + 10, y + 1, fill="#5a5f68", outline="#2a2e34", width=2)
        c.create_oval(x + 10, y - 12, x + w + 2, y - 2, outline="#ffffff", width=2)
        c.create_line(x + w * 0.4 + 1, y - 11, x + w * 0.4 + 1, y - 3, fill="#fff", width=2)
        c.create_line(x + w * 0.6 + 5, y - 11, x + w * 0.6 + 5, y - 3, fill="#fff", width=2)
        c.create_line(x + w * 0.4 + 1, y - 7, x + w * 0.6 + 5, y - 7, fill="#fff", width=2)
        lit = int(time.monotonic() * 3) % 2
        for k in range(6):                                    # edge lights
            lx = x + 4 + k * (w + 4) / 5
            c.create_oval(lx - 2, y - 2 + (k % 2) * 0, lx + 2, y + 2,
                          fill="#ff5a3c" if lit else "#7a2a20", outline="")
        c.create_line(x + w + 12, y - 4, x + w + 12, y - 24, fill="#555", width=2)
        c.create_polygon(x + w + 12, y - 24, x + w + 4, y - 20, x + w + 12, y - 16, fill="#f2f2f2", outline="#555")

    def _roof_solar(self, x, y, w, wall, edge, roof, trim, night):
        c = self.c
        c.create_rectangle(x - 3, y - 5, x + w + 15, y + 2, fill=trim, outline="#222", width=2)
        for k in range(3):                                    # tilted solar panels
            px = x + 3 + k * (w + 8) / 3
            c.create_line(px + 4, y - 5, px + 6, y - 9, fill="#444", width=2)
            c.create_polygon(px, y - 8, px + 18, y - 8, px + 22, y - 22, px + 4, y - 22,
                             fill="#27508a", outline="#c8d4e4", width=2)
            c.create_line(px + 9, y - 8, px + 13, y - 22, fill="#6f94c8")
            c.create_line(px + 2, y - 15, px + 20, y - 15, fill="#6f94c8")
        c.create_rectangle(x + 4, y - 14, x + 12, y - 5, fill="#9aa2aa", outline="#555")
        c.create_oval(x + w + 4, y - 14, x + w + 12, y - 6, fill="#7aa86a", outline="#3a5a30")

    def _roof_spire(self, x, y, w, wall, edge, roof, trim, night):
        c, cx = self.c, x + w / 2 + 5
        for k, half in enumerate((w / 2 + 6, w / 2 - 6, w / 2 - 18)):    # stepped crown
            base = y - 14 * k
            c.create_rectangle(cx - half, base - 14, cx + half, base, fill=wall if k % 2 == 0 else trim,
                               outline=edge, width=2)
        c.create_line(cx, y - 40, cx, y - 78, fill="#cfd6de", width=3)
        c.create_line(cx - 7, y - 62, cx + 7, y - 62, fill="#cfd6de", width=2)
        lit = int(time.monotonic() * 1.5) % 2
        c.create_oval(cx - 3, y - 82, cx + 3, y - 76, fill="#ff3b30" if lit else "#7a1a14", outline="")

    # ---------- effects ----------
    def _fx_world(self, s):
        fx, cam = self.fx, s.cam_y
        fx.begin()
        for r in s.rings:
            frac, prog = r.life / r.max_life, 1 - r.life / r.max_life
            y = r.y + cam
            if r.kind == "rays":
                for k in range(10):
                    a = k * math.pi / 5 + 0.2
                    r0, r1 = 12 + 50 * prog, 30 + 130 * prog
                    fx.draw("line", (r.x + math.cos(a) * r0, y + math.sin(a) * r0,
                                     r.x + math.cos(a) * r1, y + math.sin(a) * r1),
                            fill=r.color, width=max(1, round(4 * frac)))
            else:
                fx.draw("oval", (r.x - r.r, y - r.r * 0.45, r.x + r.r, y + r.r * 0.45),
                        fill="", outline=r.color, width=max(1, round(r.width * frac)))
        for p in s.particles:
            frac, y = p.life / p.max_life, p.y + cam
            if y < -40 or y > H + 40:                 # off screen: skip
                continue
            if p.kind == "spark":
                L = 0.035 * frac
                fx.draw("line", (p.x, y, p.x - p.vx * L, y - p.vy * L), fill=p.color, width=2)
            elif p.kind == "star":
                r = p.size * 2.5 * frac
                k = r * 0.35
                fx.draw("polygon", (p.x, y - r, p.x + k, y - k, p.x + r, y, p.x + k, y + k,
                                    p.x, y + r, p.x - k, y + k, p.x - r, y, p.x - k, y - k),
                        fill=p.color, outline="")
            elif p.kind == "gust":
                L = abs(p.vx) * 0.07 * min(1.0, frac * 2)
                d = 1 if p.vx > 0 else -1
                curl = 7 * math.sin(p.life * 9 + p.size * 4)
                fx.draw("line", (p.x, y, p.x - d * L * 0.35, y + curl,
                                 p.x - d * L * 0.7, y - curl * 0.5, p.x - d * L, y),
                        fill=p.color, width=max(1, round(p.size)), smooth=True)
            elif p.kind == "leaf":
                a = p.life * 9 + p.size                 # tumbling
                ax, ay = math.cos(a) * p.size, math.sin(a) * p.size
                fx.draw("polygon", (p.x - ax, y - ay, p.x + ay * 0.45, y - ax * 0.45,
                                    p.x + ax, y + ay, p.x - ay * 0.45, y + ax * 0.45),
                        fill=p.color, outline="")
            elif p.kind == "wisp":                    # thin solid streak, no stipple
                r = p.size
                fx.draw("oval", (p.x - r * 2.2, y - r * 0.25, p.x + r * 2.2, y + r * 0.25),
                        fill=p.color, outline="", width=1)
            elif p.kind == "conf":
                wd = p.size * abs(math.cos(p.life * 12 + p.x))
                fx.draw("rectangle", (p.x - wd / 2, y - p.size * .3,
                                      p.x + wd / 2, y + p.size * .3), fill=p.color, outline="")
            else:
                r = p.size * (1 + (1 - frac) * 1.5)
                fx.draw("oval", (p.x - r, y - r, p.x + r, y + r),
                        fill=p.color, outline="", width=1)
        fx.end()

    def _popups(self, s):
        for q in s.popups:
            # one fixed font size: it bounces in instead of rescaling
            age = q.max_life - q.life
            bounce = 14 * max(0.0, 1 - age / 0.2)
            x, y = round(q.x), round(q.y + s.cam_y + bounce)
            f = ("Arial", q.size, "bold")
            self.pool.text(x + 2, y + 2, text=q.text, font=f, fill="#3a2a00")
            self.pool.text(x, y, text=q.text, font=f, fill=q.color)

    # ---------- crane / hud ----------
    def _crane(self, s, night=0.0):
        """Lattice jib with a trolley, double-fall rope and a striped hook block."""
        c, cr = self.c, s.crane
        hx, hy = cr.hook
        px, py = cr.pivot_x + cr.slide, cr.pivot_y     # malfunction: the trolley runs about
        # (the jib itself is a cached group, see _jib_group)
        # trolley riding the bottom chord
        c.create_rectangle(px - 15, 13, px + 15, 24, fill="#4a4e56", outline="#22252a", width=2)
        for wx in (px - 9, px + 9):
            c.create_oval(wx - 4, 11, wx + 4, 19, fill="#2a2d32", outline="#8a9099")
        c.create_rectangle(px - 3, 16, px + 3, 20,
                           fill="#ffcf40" if int(s.time * 2) % 2 else "#8a6a20", outline="")
        if s.mal_left and int(s.time * 9) % 3 == 0:    # electrical sparks on the trolley
            for _ in range(4):
                sx, sy = px + random.uniform(-18, 18), 24 + random.uniform(0, 14)
                c.create_line(sx, sy, sx + random.uniform(-7, 7), sy + random.uniform(2, 9),
                              fill=random.choice(("#ffe14d", "#ffffff", "#ff7b00")), width=2)
        # rope: two falls from the trolley sheave to the hook block
        ang = cr.angle
        dx, dy = math.sin(ang), math.cos(ang)
        bx, by = hx - dx * 26, hy - dy * 26          # top of the hook block
        for off in (-2.5, 2.5):
            ox, oy = dy * off, -dx * off
            c.create_line(px + ox, 22 + oy, bx + ox, by + oy, fill=A.ROPE, width=1)
        c.create_oval(px - 4, 18, px + 4, 26, fill="#9aa0a8", outline="#333")
        # hook block (kept upright, hangs at the rope end)
        c.create_rectangle(bx - 9, by, bx + 9, by + 14, fill="#f2c230", outline="#222", width=2)
        for k in range(3):
            sx = bx - 9 + k * 7
            c.create_polygon(sx, by + 14, sx + 4, by + 14, sx + 9, by + 1, sx + 5, by + 1,
                             fill="#222", outline="")
        c.create_oval(bx - 4, by + 3, bx + 4, by + 11, fill="#c8ccd2", outline="#333")
        c.create_line(bx, by + 14, bx, by + 18, fill="#555", width=3)
        if s.has_floor:
            w = s.rules.floor_w
            c.create_line(bx, by + 18, hx - w / 2 + 3, hy - 1, fill=A.ROPE, width=2)
            sh = self._persp(hy + FLOOR_H / 2)[2]       # far corner follows the perspective
            c.create_line(bx, by + 18, hx + w / 2 + 9, hy + sh - 1, fill=A.ROPE, width=2)
            c.create_line(bx, by + 18, hx + w / 2 - 3, hy - 1, fill=A.ROPE, width=2)
            self._floor(hx - w / 2, hy, w, s.next_style, pal=self._block_pal(s), night=night)
        else:                                          # empty hook
            c.create_arc(bx - 7, by + 15, bx + 5, by + 27, start=180, extent=200,
                         style="arc", outline="#555", width=3)
        c.create_line(bx - 2, by + 18, bx + 2, by + 18, fill="#888")

    def _jib_group(self, night):
        """The crane's lattice jib never moves: ~45 items built once (again only
        when night dims its colours a step), instead of every frame."""
        c, dim = self.c, round(night * 0.35 * 8) / 8
        if self._jib != dim:
            c.delete("jib")
            yel = A.mix((236, 178, 34), (80, 70, 40), dim)
            dark = A.mix((122, 88, 14), (40, 34, 20), dim)
            tags = ("jib", "tw")
            # stippling is slow to paint, so the see-through backing is a plain line
            c.create_line(-12, 9, W + 12, 9, fill=A.mix((40, 36, 30), (10, 10, 14), 0.5 + dim / 2),
                          width=1, tags=tags)
            for x in range(-24, W + 24, 24):
                for x0, y0, x1, y1 in ((x, 3, x + 12, 15), (x + 12, 15, x + 24, 3)):
                    c.create_line(x0, y0, x1, y1, fill=dark, width=3, tags=tags)
                    c.create_line(x0, y0, x1, y1, fill=yel, width=1, tags=tags)
            for y0 in (0, 15):
                c.create_rectangle(-12, y0, W + 12, y0 + 4, fill=yel, outline=dark, tags=tags)
            self._jib, self._jib_y = dim, 0.0
        c.tag_raise("jib")

    def _otext(self, x, y, **kw):
        for dx, dy in ((-1, 1), (1, 1), (0, 2)):
            self.pool.text(x + dx, y + dy, **dict(kw, fill="#101828"))
        self.pool.text(x, y, **kw)

    def _hud(self, s):
        c, b = self.c, s.building
        f = ("Arial", 13, "bold")
        T = self._otext
        T(10, 26, anchor="w", text=f"Score {s.score}", font=f, fill="white")
        T(10, 46, anchor="w", text=f"Best {max(s.best, s.score)}", font=("Arial", 10), fill="white")
        info = (f"Floors {b.count}" if s.mode == "classic"
                else f"Building {s.buildings_completed + 1}  floors {b.count}/{b.target}")
        T(W - 10, 48, anchor="e", text=info, font=("Arial", 10), fill="white")
        self._meter(b.ratio, s.time)
        self._hearts(s)
        if s.ufo_warn > 0 or s.ufo_left:    # alien alert, top centre
            if (s.time * 3.0) % 1.0 < 0.7:
                self._warning_sign(W / 2, 54)
            if s.ufo_left:                  # floors still needed to drive it off
                n, done = s.ufo_total, s.ufo_total - s.ufo_left
                x0 = W / 2 - (n - 1) * 8
                for i in range(n):
                    c.create_rectangle(x0 + i * 16 - 6, 75, x0 + i * 16 + 6, 81,
                                       fill="#ff3b30" if i < done else "#2a3550",
                                       outline="#ffffff")
        if s.mal_warn > 0 or s.mal_left:    # city build: crane malfunction
            if (s.time * 4.0) % 1.0 < 0.7:
                T(W / 2, H - 82, text="\u26A0 CRANE MALFUNCTION", fill="#ff9d2e",
                  font=("Arial", 11, "bold"))
            if s.mal_left:                  # floors still needed to repair it
                n, done = s.mal_total, s.mal_total - s.mal_left
                x0 = W / 2 - (n - 1) * 8
                for i in range(n):
                    c.create_rectangle(x0 + i * 16 - 6, H - 68, x0 + i * 16 + 6, H - 62,
                                       fill="#ff9d2e" if i < done else "#2a3550",
                                       outline="#ffffff")
        self._combo_meter(s)
        if s.wind_state != "calm" and s.status == "playing":
            self._wind_sign(s)
        if b.wobbly and s.status == "playing":
            T(W / 2, 330, text="\u26A0 WOBBLY", fill="#ff7b00", font=("Arial", 12, "bold"))
        if s.toast and s.toast_t > 0 and s.status in ("playing", "ready"):
            T(W / 2, 300 - 20 * (1 - min(1, s.toast_t)), text=s.toast,
                          fill="#fff", font=("Arial", 22, "bold"))

    def _warning_sign(self, x, y):
        """Small red attention triangle centred on (x, y)."""
        c = self.c
        c.create_polygon(x, y - 17, x + 18, y + 14, x - 18, y + 14,
                         fill="#e5252a", outline="#ffffff", width=2)
        c.create_line(x, y - 6, x, y + 3, fill="#ffffff", width=4, capstyle="round")
        c.create_oval(x - 2, y + 7, x + 2, y + 11, fill="#ffffff", outline="")

    def _wind_sign(self, s):
        """Flashing sign low on the side the wind is coming from."""
        warning = s.wind_state == "warning"
        # quick flashing as a warning, a slower blink while it blows
        if (s.time * (3.0 if warning else 1.2)) % 1.0 > (0.65 if warning else 0.8):
            return
        c, d, y = self.c, s.wind_dir, H - 112
        x = 44 if d > 0 else W - 44          # blowing right means it comes from the left
        self._warning_sign(x, y)
        for i in range(3):                   # chevrons pointing the way it blows
            ax = x + (i - 1) * 10
            c.create_line(ax - 3 * d, y + 21, ax + 3 * d, y + 26, ax - 3 * d, y + 31,
                          fill="#e5252a", width=3, capstyle="round")
        self._otext(x, y + 42, text="WIND", font=("Arial", 10, "bold"), fill="#ffffff")

    def _vial(self, x, level, color, rim, t, top=150, bottom=330):
        """A rounded, open glass vial, filled from the bottom to ``level``."""
        c, r = self.c, 11

        def capsule(rr, color):
            c.create_oval(x - rr, top - rr + r, x + rr, top + rr + r, fill=color, outline="")
            c.create_oval(x - rr, bottom - rr - r, x + rr, bottom + rr - r, fill=color, outline="")
            c.create_rectangle(x - rr, top + r, x + rr, bottom - r, fill=color, outline="")

        capsule(r + 2, rim)                      # glass wall
        capsule(r, "#16213a")
        inner = r - 2
        h = (bottom - top - 4) * max(0.0, min(1.0, level))
        low = bottom - 2                         # lowest point of the liquid
        if h > 0.5:
            mid = low - inner                    # centre of the round bottom
            if h < inner:
                ang = math.degrees(math.acos(1 - h / inner))
                c.create_arc(x - inner, mid - inner, x + inner, mid + inner, start=270 - ang,
                             extent=2 * ang, style="chord", fill=color, outline="")
            else:
                c.create_oval(x - inner, mid - inner, x + inner, mid + inner,
                              fill=color, outline="")
                surface = max(low - h, top + r)
                c.create_rectangle(x - inner, surface, x + inner, mid, fill=color, outline="")
                wave = 1.6 * math.sin(t * 4)
                c.create_oval(x - inner, surface - 3 - wave, x + inner, surface + 3 + wave,
                              fill=color, outline="")
                for i in range(3):               # bubbles
                    rise = (t * 0.45 + i / 3) % 1.0
                    by = mid - rise * (mid - surface - 4)
                    if by > surface + 3:
                        bx = x + (-4, 3, 0)[i]
                        c.create_oval(bx - 2, by - 2, bx + 2, by + 2, outline="#ffffff")
        for mark in (0.25, 0.5, 0.75):
            y = bottom - (bottom - top) * mark
            c.create_line(x + 3, y, x + r, y, fill="#ffffff")
        c.create_line(x - 6, top + 14, x - 6, bottom - 18, fill="#dce8ff", width=3,
                      capstyle="round")          # glass shine
        # open glass lip
        c.create_line(x - 10, top - 1, x + 10, top - 1, fill=rim, width=5, capstyle="round")

    def _meter(self, level, t):
        """Wobble vial on the left edge; full means collapse."""
        level = max(0.0, min(1.0, level))
        color = "#4cd964" if level < 0.5 else "#ffb300" if level < 0.75 else "#ff3b30"
        self._vial(22, level, color, "#cfe0ff", t)

    def _combo_meter(self, s):
        """Combo vial on the right edge: time left to keep the combo."""
        from game.effects import COMBO_COL
        on = s.combo > 0
        left = max(0.0, min(1.0, s.combo_t / s.combo_max)) if on else 0.0
        col = COMBO_COL[min(len(COMBO_COL) - 1, s.combo // 2)] if on else "#ffffff"
        fill = "#ff3b30" if on and left < 0.3 and int(s.time * 8) % 2 else col
        x = W - 22
        self._vial(x, left, fill, col if on else "#7c869c", s.time)
        self._otext(x, 118, text="\u2605", font=("Arial", 12, "bold"),
                    fill=col if on else "#8b98b0")
        if on:
            self._otext(x, 348, text=f"x{s.combo}", font=("Arial", 13, "bold"), fill=col)

    def _hearts(self, s):
        """Lives, in a rounded tray at the bottom of the screen."""
        c, slots = self.c, max(3, s.lives)
        y, gap = H - 24, 32
        x0 = W / 2 - gap * (slots - 1) / 2
        c.create_line(x0, y, x0 + gap * (slots - 1), y, fill="#101828", width=34, capstyle="round")
        for i in range(slots):
            x, full = x0 + i * gap, i < s.lives
            beat = 1 + (0.12 * max(0.0, math.sin(s.time * 7)) if full and s.lives == 1 else 0)
            pts = []
            for k in range(24):                  # classic heart curve
                a = k * math.tau / 24
                pts += [x + 16 * math.sin(a) ** 3 * 0.75 * beat,
                        y - (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a)
                             - math.cos(4 * a)) * 0.75 * beat - 1]
            c.create_polygon(pts, fill="#ff3d62" if full else "#3a4256",
                             outline="#ffffff" if full else "#6b7590", width=2)
            if full:
                c.create_oval(x - 8, y - 8, x - 3, y - 3, fill="#ffc2cf", outline="")

    def _start_marker(self, s):
        """Where a building's first floor goes: a bouncing arrow pointing down at
        the foundation, so the player knows what to aim for."""
        b = s.building
        if b.count or s.falling or s.status not in ("ready", "playing"):
            return
        c, x = self.c, b.base_x
        ground = GROUND + s.cam_y - 8                    # top of the foundation
        bob = 0.5 + 0.5 * math.sin(s.time * 5.5)         # 0..1, smooth up and down
        tip = ground - 4 - 22 * bob                      # the tip dips toward the base
        c.create_polygon(x - 9, tip - 44, x + 9, tip - 44, x + 9, tip - 22, x + 22, tip - 22,
                         x, tip, x - 22, tip - 22, x - 9, tip - 22,
                         fill="#ffe14d", outline="#101828", width=2)
        self._otext(x, tip - 58, text="DROP HERE", font=("Arial", 12, "bold"), fill="#ffe14d")

    def _alien_ship(self, s):
        """Alien ship event: alarm, slam-down, a solid murk that hides the stack
        (no glimpses), damage with every hit, and a burning retreat."""
        c, t, b = self.c, s.time, s.building
        if s.ufo_warn > 0:                               # incoming: alarm + searchlights
            on = int(t * 7) % 2
            c.create_rectangle(4, 4, W - 4, H - 4, outline="#7dff6b" if on else "#ff3b30", width=8)
            for k in (-1, 1):
                sx = W / 2 + k * 140 * math.sin(t * 2.6)
                c.create_line(sx, 0, sx - 70, H, fill="#7dff6b", width=2)
                c.create_line(sx, 0, sx + 70, H, fill="#7dff6b", width=2)
        if s.ufo_show < 0.01 or not b.count:
            return
        top = b.floors[-1]
        show, h = s.ufo_show, s.ufo_hit
        leaving = not s.ufo_left
        jolt = 16 * math.exp(-7 * h) * math.sin(h * 55) if h < 0.8 else 0.0
        x = top.x + top.u + 12 * math.sin(t * 0.9) + jolt
        y = GROUND - b.count * FLOOR_H + s.cam_y + 24 + 14 * math.sin(t * 2.1) - (1 - show) * 520
        total = max(1, s.ufo_total)
        dmg = 1.0 if (leaving and s.ufo_beaten) else (total - s.ufo_left) / total
        if leaving and s.ufo_beaten:                     # limps off sideways, burning
            x += (1 - show) * 300
            for i in range(7):
                k = (t * 3 + i / 7) % 1.0
                r = 8 + 18 * k
                sx, sy = x - 40 - 70 * k, y + 10 + 50 * k
                c.create_oval(sx - r, sy - r, sx + r, sy + r,
                              fill=("#3a3a42", "#55555e", "#ff7b00")[i % 3], outline="")
        if show > 0.5 and not leaving:                   # solid murk: hides every floor below
            c.create_polygon(x - 70, y + 34, x + 70, y + 34, x + 140, H + 20, x - 140, H + 20,
                             fill="#1c0f38", outline="")
            for i in range(5):                           # light bands rising up the beam
                k = (t * 0.4 + i / 5) % 1.0
                by = H - k * (H - y - 40)
                bw = 70 + 70 * (by - y - 34) / max(1.0, H - y - 34)
                c.create_line(x - bw, by, x + bw, by, fill="#3d2a78", width=5)
            if show < 0.95:                              # touchdown: tractor burst
                c.create_line(x, y + 30, x, H, fill="#b8ff9e", width=int(10 * (1 - show)) + 2)
        hit = h < 0.12
        # dome and pilot
        c.create_oval(x - 58, y - 70, x + 58, y + 14, fill="#ffffff" if hit else "#4fb8ac",
                      outline="#143f3c", width=3)
        c.create_oval(x - 22, y - 54, x + 22, y - 8, fill="#6fcf4a", outline="#24521a", width=2)
        for side in (-1, 1):                             # eyes narrow as it gets hurt
            ey = y - 36
            c.create_oval(x + side * 4, ey - 6 + 4 * dmg, x + side * 17, ey + 7 - 2 * dmg,
                          fill="#101010", outline="")
            if dmg > 0:                                  # angry brows
                c.create_line(x + side * 3, ey - 10 + 2 * dmg, x + side * 18, ey - 14 - 2 * dmg,
                              fill="#101010", width=3)
        c.create_arc(x - 46, y - 62, x + 6, y - 4, start=100, extent=60, style="arc",
                     outline="#ffffff", width=3)
        # hull
        hull = "#ffffff" if hit else A.mix((141, 150, 173), (70, 60, 60), dmg * 0.5)
        c.create_oval(x - 88, y + 2, x + 88, y + 58, fill="#3a3f56", outline="#15182a", width=3)
        c.create_oval(x - 135, y - 18, x + 135, y + 38, fill=hull, outline="#262a40", width=3)
        c.create_oval(x - 100, y - 18, x + 100, y + 8, fill="#bcc3d4", outline="#5d637c")
        for i in range(int(round(dmg * 4))):             # scorch marks and cracks
            cx = x + (-90, 60, -30, 95)[i]
            c.create_oval(cx - 16, y + 4, cx + 16, y + 26, fill="#3a3030", outline="")
            c.create_line(cx - 12, y + 8, cx - 3, y + 18, cx + 4, y + 10, cx + 13, y + 22,
                          fill="#15182a", width=2)
        if dmg > 0 and not leaving:                      # smoke from the damage
            for i in range(1 + int(dmg * 3)):
                k = (t * 0.9 + i / 4) % 1.0
                sx = x + (-90, 60, -30, 95)[i] + 10 * math.sin(t * 2 + i)
                sy, r = y - 4 - 70 * k, 6 + 14 * k
                c.create_oval(sx - r, sy - r, sx + r, sy + r, fill="#4a4a52", outline="")
        for i in range(9):                               # running lights, red when hurt
            ang = math.pi * (0.1 + 0.1 * i)
            lx, ly = x - 120 * math.cos(ang), y + 10 + 20 * math.sin(ang)
            cols = ("#ff3b30", "#5a1010") if dmg >= 0.6 else ("#ffe14d", "#ff4d6d", "#4dd2ff")
            c.create_oval(lx - 6, ly - 5, lx + 6, ly + 5,
                          fill=cols[(i + int(t * 6)) % len(cols)], outline="#222")

    def _overlay(self, s):
        c = self.c
        msg = {"ready": "SPACE / click to drop floors",
               "paused": "PAUSED  (P to resume)",
               "gameover": "GAME OVER",
               "won": "CITY COMPLETE!"}.get(s.status)
        if not msg:
            return
        c.create_rectangle(0, 360, W, 440, fill="black", stipple="gray50", outline="")
        self.pool.text(W / 2, 400, text=msg, fill="white", font=("Arial", 16, "bold"))
