"""Small drawings for the help pages. They mirror the sprites used in the game,
so what the player sees here is what they will see on screen."""
import math


def wind_icon(c, cx, cy, scale=1.0, d=1):
    """The red warning sign with chevrons pointing the way the wind blows."""
    s = scale
    x, y = cx, cy - 14 * s
    c.create_polygon(x, y - 17 * s, x + 18 * s, y + 14 * s, x - 18 * s, y + 14 * s,
                     fill="#e5252a", outline="#ffffff", width=max(1, round(2 * s)))
    c.create_line(x, y - 6 * s, x, y + 3 * s, fill="#ffffff", width=max(1, round(4 * s)),
                  capstyle="round")
    c.create_oval(x - 2 * s, y + 7 * s, x + 2 * s, y + 11 * s, fill="#ffffff", outline="")
    for i in range(3):
        ax = x + (i - 1) * 10 * s
        c.create_line(ax - 3 * d * s, y + 21 * s, ax + 3 * d * s, y + 26 * s,
                      ax - 3 * d * s, y + 31 * s, fill="#e5252a",
                      width=max(1, round(3 * s)), capstyle="round")


def alien_icon(c, cx, cy, scale=0.34):
    """The alien ship: glass dome, green pilot, saucer hull and running lights."""
    s = scale

    def oval(x0, y0, x1, y1, **kw):
        c.create_oval(cx + x0 * s, cy + y0 * s, cx + x1 * s, cy + y1 * s, **kw)

    oval(-58, -70, 58, 14, fill="#4fb8ac", outline="#143f3c", width=2)          # dome
    oval(-22, -54, 22, -8, fill="#6fcf4a", outline="#24521a", width=1)          # pilot
    for side in (-1, 1):
        oval(side * 4, -42, side * 17, -29, fill="#101010", outline="")         # eyes
    oval(-88, 2, 88, 58, fill="#3a3f56", outline="#15182a", width=2)            # underside
    oval(-135, -18, 135, 38, fill="#8d96ad", outline="#262a40", width=2)        # hull
    oval(-100, -18, 100, 8, fill="#bcc3d4", outline="#5d637c")                  # highlight
    for i, col in zip(range(9), ("#ffe14d", "#ff4d6d", "#4dd2ff") * 3):         # lights
        ang = math.pi * (0.1 + 0.1 * i)
        lx, ly = -120 * math.cos(ang), 10 + 20 * math.sin(ang)
        oval(lx - 6, ly - 5, lx + 6, ly + 5, fill=col, outline="#222")


def crane_icon(c, cx, cy, scale=1.0):
    """The malfunctioning crane: jib, trolley, hook block and electrical sparks,
    with arrows showing it running left and right."""
    s = scale
    yel, dark = "#ecb222", "#7a580e"
    c.create_rectangle(cx - 46 * s, cy - 36 * s, cx + 46 * s, cy - 28 * s, fill=yel, outline=dark)
    for i in range(-3, 4):                                    # lattice
        x = cx + i * 13 * s
        c.create_line(x, cy - 36 * s, x + 6 * s, cy - 28 * s, fill=dark, width=max(1, round(s)))
    c.create_rectangle(cx - 9 * s, cy - 28 * s, cx + 9 * s, cy - 20 * s, fill="#4a4e56", outline="#22252a")
    c.create_line(cx - 2 * s, cy - 20 * s, cx - 2 * s, cy + 6 * s, fill="#9a8a6a")
    c.create_line(cx + 2 * s, cy - 20 * s, cx + 2 * s, cy + 6 * s, fill="#9a8a6a")
    c.create_rectangle(cx - 8 * s, cy + 6 * s, cx + 8 * s, cy + 16 * s, fill="#f2c230", outline="#222", width=2)
    for dx, dy, ex, ey in ((-14, -18, -22, -10), (12, -16, 20, -8), (-6, -14, -10, -4)):
        c.create_line(cx + dx * s, cy + dy * s, cx + ex * s, cy + ey * s, fill="#ff7b00",
                      width=max(2, round(2 * s)))                  # sparks
    y = cy + 30 * s                                          # left / right arrows
    c.create_line(cx - 36 * s, y, cx + 36 * s, y, fill="#ff9d2e", width=max(2, round(3 * s)))
    for sx in (-1, 1):
        c.create_polygon(cx + sx * 44 * s, y, cx + sx * 30 * s, y - 7 * s, cx + sx * 30 * s, y + 7 * s,
                         fill="#ff9d2e", outline="")
