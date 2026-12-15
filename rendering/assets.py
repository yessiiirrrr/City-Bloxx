"""Colours (no image files needed)."""
# Climb: street → skyline → sky → clouds → stratosphere → orbit → moon → space
SKY_TOP, SKY_BOT = (92, 168, 232), (186, 224, 250)
CLOUD_TOP, CLOUD_BOT = (168, 198, 222), (232, 236, 242)
HIGH_TOP, HIGH_BOT = (48, 118, 206), (140, 190, 230)
STRATO_TOP, STRATO_BOT = (10, 16, 48), (36, 48, 92)
ORBIT_TOP, ORBIT_BOT = (2, 4, 14), (12, 18, 36)
SPACE_TOP, SPACE_BOT = (1, 1, 6), (6, 8, 18)
DUSK_TOP, DUSK_BOT = (62, 42, 110), (255, 148, 78)
NIGHT_TOP, NIGHT_BOT = (8, 10, 38), (28, 36, 78)
SUN, SUN_HALO = "#ffe566", "#ffb347"
MOON, MOON_SHADE, MOON_DARK = "#e8eef8", "#c5cdd8", "#9aa6b4"
EARTH, EARTH_DARK, ATMO = "#2a6cb0", "#163a68", "#6ec8ff"
GRASS, GRASS_DARK, DIRT = "#4f8a3c", "#3a6a2c", "#6b4a2b"
PAVE, PAVE_EDGE = "#b7b3a8", "#8a8680"
ASPHALT, ASPHALT_LINE = "#3e3e42", "#d4c24a"
CURB = "#9a968c"
# (wall, edge, roof, trim)
PALETTES = [
    ("#e8c170", "#a8802f", "#b5452f", "#f4dc9a"),
    ("#7fb2e5", "#3f6f9f", "#555e6b", "#b7d4f2"),
    ("#e58a8a", "#a04444", "#6b3b2b", "#f0b4b4"),
    ("#9bd49a", "#4c8a4b", "#7a5a3a", "#c8e8c4"),
    ("#c9a3e0", "#7a4f94", "#4a3a5a", "#e0c8f2"),
    ("#f0e08a", "#b0a030", "#8a4a2a", "#f7efb8"),
]
WINDOW_ON, WINDOW_OFF = "#fff3a8", "#2a3544"
WINDOW_DAY = "#8ec8e8"
CRANE, ROPE = "#d9a521", "#333333"


def lerp(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def mix(a, b, t):
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def clamp01(t):
    return 0.0 if t < 0 else 1.0 if t > 1 else t


# ---- altitude backdrop ------------------------------------------------------
# Altitude is measured in tower floors.  Tune the thresholds here.
ZONES = (
    (0,  "STREET LEVEL"),
    (14, "CITY SKYLINE"),
    (20, "OPEN SKY"),
    (25, "INTO THE CLOUDS"),
    (33, "ABOVE THE CLOUDS"),
    (41, "STRATOSPHERE"),
    (51, "LOW EARTH ORBIT"),
    (61, "THE MOON"),
    (73, "DEEP SPACE"),
    (100, "PARADISO"),
    (126, "NEBULA EXPANSE"),
    (152, "THE VOID"),
)
ZONE_COL = ((222, 200, 150), (150, 172, 205), (110, 182, 242), (240, 244, 250),
            (80, 140, 232), (96, 104, 210), (96, 206, 255), (206, 210, 220),
            (170, 120, 230), (255, 228, 150), (214, 90, 200), (46, 46, 56))
# (floor, sky top, sky bottom) - the gradient is interpolated between keys
SKY_KEYS = (
    (0,  (64, 144, 226),  (172, 216, 247)),
    (14, (62, 140, 224),  (190, 225, 247)),
    (20, (72, 150, 228),  (208, 232, 249)),
    (25, (118, 176, 228), (232, 240, 248)),
    (33, (30, 94, 196),   (138, 190, 238)),
    (41, (10, 28, 104),   (54, 100, 188)),
    (46, (4, 10, 56),     (22, 48, 124)),
    (51, (2, 5, 26),      (10, 26, 74)),
    (61, (1, 2, 12),      (4, 8, 30)),
    (73, (0, 0, 5),       (3, 3, 12)),
    (95, (2, 0, 9),       (9, 3, 20)),
    (100, (74, 52, 118),  (196, 150, 120)),   # dawn of paradise
    (105, (255, 238, 196), (255, 250, 236)),  # the Empyrean: light, gold and white
    (120, (255, 232, 184), (255, 247, 226)),
    (124, (120, 86, 150), (196, 150, 150)),
    (129, (8, 3, 22),     (24, 8, 40)),       # nebula expanse
    (147, (6, 2, 16),     (16, 6, 30)),
    (156, (0, 0, 0),      (0, 0, 0)),         # the void
)
