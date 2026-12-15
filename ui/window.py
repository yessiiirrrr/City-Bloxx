"""Tkinter window: main menu, game, name entry, leaderboard and game loop."""
import gc
import string
import time
import traceback
import tkinter as tk
from game.engine import (Engine, TOWER_TOP, WIND_FROM, WIND_WARNING, UFO_FROM, UFO_BONUS,
                         UFO_WARNING, UFO_BLOCKS, CITY_TIER, CITY_WIND_FROM, CITY_UFO_FROM,
                         CITY_MAL_FROM, MAL_BLOCKS, CITY_FIRST, CITY_STEP, CITY_MAX)
from game.leaderboard import Leaderboard
from game.models import W, H, GROUND, FLOOR_H, Floor
from game.sound import SoundPlayer
from rendering.assets import ZONES, ZONE_COL
from rendering.renderer import Renderer
from ui import icons

BG, FG, GOLD, DIM = "#101828", "#ffffff", "#ffd700", "#8b98b0"
LETTERS = string.ascii_uppercase + string.digits
END_DELAY = 1.5         # seconds to see the final tower before name entry


def px(size):
    """Font size in pixels, so display scaling cannot make a page outgrow the window."""
    return -size


def label(parent, text, size=19, color=FG, **kw):
    return tk.Label(parent, text=text, bg=BG, fg=color,
                    font=("Courier", px(size), "bold"), **kw)


def button(parent, text, command, **kw):
    return tk.Button(parent, text=text, command=command, takefocus=0,
                     font=("Courier", px(18), "bold"), **kw)


class GameWindow:
    FRAME = 1.0 / 60.0

    def __init__(self, root):
        self.root = root
        root.title("City Bloxx")
        root.resizable(False, False)
        self.engine = Engine("classic")
        self.board = Leaderboard()
        self.audio = SoundPlayer()
        self.screen = "menu"
        self.ended_at = None
        self.letters, self.slot = [0, 0, 0], 0

        # every screen sits in the same grid cell; show() raises one of them
        self.screens = {}
        for name in ("game", "menu", "entry", "scores", "loading", "help"):
            frame = tk.Frame(root, bg=BG)
            if name == "game":              # the only screen that sizes the window
                frame.grid(row=0, column=0)
            else:                           # the others are laid over it
                frame.place(x=0, y=0, relwidth=1, relheight=1)
            self.screens[name] = frame
        self._build_game()
        self._build_menu()
        self._build_entry()
        self._build_scores()
        self._build_loading()
        self._build_help()

        root.bind("<Key>", self.on_key)
        self.show("loading")
        self._loader = self._loading_steps()
        root.after(60, self._load_step)
        self.last = self.next = time.perf_counter()
        self.tick()

    # ---------- screens ----------
    def _build_game(self):
        game = self.screens["game"]
        bar = tk.Frame(game, bg=BG)
        bar.pack(fill="x")
        for text, cmd in (("Main Menu (Esc)", lambda: self.show("menu")),
                          ("Restart (R)", self.restart)):
            button(bar, text, cmd).pack(side="left", expand=True, fill="x")
        self.canvas = tk.Canvas(game, width=W, height=H, highlightthickness=0)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", lambda e: self.drop())
        self.renderer = Renderer(self.canvas)

    def _build_menu(self):
        menu = self.screens["menu"]
        label(menu, "CITY BLOXX", 53, GOLD).pack(pady=(100, 6))
        label(menu, "stack it high", 19, DIM).pack(pady=(0, 40))
        for text, cmd in (("Classic  (1)", lambda: self.start("classic")),
                          ("City Build  (2)", lambda: self.start("city")),
                          ("How to Play  (H)", lambda: self.show("help")),
                          ("Leaderboard  (L)", lambda: self.show_scores("classic")),
                          ("Quit  (Esc)", self.root.destroy)):
            button(menu, text, cmd, width=20).pack(pady=7, ipady=4)

    def _build_entry(self):
        entry = self.screens["entry"]
        self.entry_title = label(entry, "", 37, GOLD)
        self.entry_title.pack(pady=(100, 10))
        self.entry_score = label(entry, "", 27)
        self.entry_score.pack()
        label(entry, "ENTER YOUR NAME", 21, DIM).pack(pady=(40, 14))
        row = tk.Frame(entry, bg=BG)
        row.pack()
        self.letter_labels = []
        for i in range(3):
            col = tk.Frame(row, bg=BG)
            col.pack(side="left", padx=14)
            button(col, "\u25B2", lambda i=i: self.spin(i, 1), width=3).pack()
            lab = label(col, "A", 64, width=2)
            lab.pack(pady=6)
            self.letter_labels.append(lab)
            button(col, "\u25BC", lambda i=i: self.spin(i, -1), width=3).pack()
        label(entry, "type, or use the arrow keys", 15, DIM).pack(pady=14)
        button(entry, "Save score  (Enter)", self.save_score, width=22).pack(pady=4)
        button(entry, "Skip  (Esc)", lambda: self.show_scores(self.engine.s.mode),
               width=22).pack(pady=4)
        self.entry_error = label(entry, "", 15, "#ff4d6d", wraplength=W - 40)
        self.entry_error.pack(pady=6)

    def _build_scores(self):
        scores = self.screens["scores"]
        label(scores, "LEADERBOARD", 40, GOLD).pack(pady=(40, 14))
        tabs = tk.Frame(scores, bg=BG)
        tabs.pack()
        for text, mode in (("Classic", "classic"), ("City Build", "city")):
            button(tabs, text, lambda m=mode: self.show_scores(m), width=12).pack(side="left", padx=4)
        self.scores_mode = label(scores, "", 19, DIM)
        self.scores_mode.pack(pady=12)
        table = tk.Frame(scores, bg=BG, height=300)
        table.pack(fill="x")
        table.pack_propagate(False)
        self.rows = [label(table, "", 20) for _ in range(10)]
        for row in self.rows:
            row.pack()
        self.again = button(scores, "Play again  (Enter)", lambda: self.start(self.shown_mode), width=22)
        self.again.pack(pady=(14, 4))
        button(scores, "Main Menu  (Esc)", lambda: self.show("menu"), width=22).pack(pady=4)
        self.shown_mode, self.new_id = "classic", None

    # ---------- help: three pages (basics, events, the climb) ----------
    def _build_help(self):
        page = self.screens["help"]
        self.help_i = 0
        self.help_pages = (("HOW TO PLAY", self._help_basics),
                           ("EVENTS", self._help_events),
                           ("CITY BUILD", self._help_city),
                           ("THE CLIMB", self._help_climb))
        self.help_title = label(page, "", 35, GOLD)
        self.help_title.pack(pady=(12, 2))
        button(page, "Back  (Esc)", lambda: self.show("menu"), width=22).pack(side="bottom", pady=(0, 10))
        nav = tk.Frame(page, bg=BG)
        nav.pack(side="bottom", fill="x", pady=(6, 8))
        button(nav, "\u25C0 Prev", lambda: self.help_turn(-1), width=8).pack(side="left", padx=(26, 0))
        self.help_dots = label(nav, "", 19, DIM)
        self.help_dots.pack(side="left", expand=True)
        button(nav, "Next \u25B6", lambda: self.help_turn(1), width=8).pack(side="right", padx=(0, 26))
        self.help_body = tk.Frame(page, bg=BG)
        self.help_body.pack(fill="both", expand=True)
        self.help_turn(0)

    def help_turn(self, step):
        """Show another help page (wraps around)."""
        self.help_i = (self.help_i + step) % len(self.help_pages)
        title, build = self.help_pages[self.help_i]
        for child in self.help_body.winfo_children():
            child.destroy()
        self.help_title.config(text=title)
        self.help_dots.config(text=" ".join("\u25CF" if i == self.help_i else "\u25CB"
                                            for i in range(len(self.help_pages))))
        build(self.help_body)

    @staticmethod
    def _head(parent, text, color=GOLD):
        label(parent, text, 15, color, anchor="w").pack(fill="x", padx=26, pady=(5, 1))

    @staticmethod
    def _body(parent, text, wrap=W - 52, **pack):
        opts = {"padx": 26}
        opts.update(pack)
        tk.Label(parent, text=text, bg=BG, fg=FG, font=("Courier", px(12)), justify="left",
                 anchor="w", wraplength=wrap).pack(fill="x", **opts)

    def _help_basics(self, page):
        head, body = self._head, self._body
        head(page, "STACKING")
        body(page, "The crane swings a floor from side to side. Press SPACE or click to drop "
                   "it on top of your tower.\n"
                   "\u2022 The more the floor sits on the one below, the stronger it is. "
                   "If it hangs off too far, it falls. That is a MISS and you lose a \u2665.\n"
                   "\u2022 PERFECT: drop it exactly in the middle for extra points and a combo. "
                   "Every 5 perfects in a row gives you one more \u2665 (up to 5).\n"
                   "\u2022 COMBO METER (right side, \u2605): the time you have to make your next "
                   "perfect. Your combo only ends when this time runs out. "
                   "A normal drop keeps it going.")
        head(page, "WOBBLE METER  (left edge)")
        meter = tk.Canvas(page, width=W - 52, height=24, bg=BG, highlightthickness=0)
        meter.pack(padx=26, pady=(2, 2), anchor="w")
        span = W - 60
        for a, b, col in ((0, 0.5, "#4cd964"), (0.5, 0.75, "#ffb300"), (0.75, 1.0, "#ff3b30")):
            meter.create_rectangle(4 + span * a, 4, 4 + span * b, 18, fill=col, outline="")
        meter.create_rectangle(3, 3, 5 + span, 19, outline=FG, width=2)
        for x, text in ((0.25, "SAFE"), (0.625, "CAREFUL"), (0.875, "DANGER")):
            meter.create_text(4 + span * x, 11, text=text, fill="#101828",
                              font=("Courier", px(12), "bold"))
        body(page, "Shows how close your tower is to falling. At 100% it COLLAPSES "
                   "and you lose TWO \u2665.\n"
                   "\u2022 Drops that are off-centre raise it and shake the tower.\n"
                   "\u2022 Perfect drops lower it. Near-perfect drops help a little.\n"
                   "\u2022 After floor 20 the tower sways. Drop when it swings your way.\n"
                   "\u2022 Only the top 8 floors can fall. The floors below are solid.")
        head(page, "MODES")
        body(page, "Classic: build as high as you can, from a building site to the edge "
                   "of space.\n"
                   "City Build: build building after building, with no end "
                   "(see its page). The arrow shows where to start.")
        head(page, "CONTROLS")
        body(page, "SPACE / click  drop     P  pause\nR  restart              Esc  menu")

    def _help_event(self, page, draw_icon, title, color, text):
        row = tk.Frame(page, bg=BG)
        row.pack(fill="x", padx=26, pady=(10, 4))
        pic = tk.Canvas(row, width=104, height=92, bg=BG, highlightthickness=0)
        pic.pack(side="left", anchor="n", padx=(0, 10))
        draw_icon(pic)
        info = tk.Frame(row, bg=BG)
        info.pack(side="left", fill="x", expand=True)
        label(info, title, 17, color, anchor="w").pack(fill="x")
        self._body(info, text, wrap=W - 52 - 114, padx=0)

    def _help_events(self, page):
        self._help_event(
            page, lambda cv: icons.wind_icon(cv, 52, 56, 1.7), "WIND", "#ff6b6b",
            f"Wind can start from floor {WIND_FROM} (INTO THE CLOUDS).\n"
            f"\u2022 A red sign flashes on the side the wind comes from, "
            f"{WIND_WARNING:g} seconds before it blows.\n"
            "\u2022 The wind bends the top of the tower. It also pushes the floor on the "
            "crane and the floor that is falling, in the same direction.\n"
            "\u2022 Let go a little upwind and the wind will carry the floor onto the tower.")
        self._help_event(
            page, lambda cv: icons.alien_icon(cv, 52, 50, 0.38), "ALIEN SHIP", "#7dff6b",
            f"A ship can attack from floor {UFO_FROM} (PARADISO and beyond).\n"
            f"\u2022 The screen edge flashes and a red sign shows, "
            f"{UFO_WARNING:g} seconds before the ship lands on your tower.\n"
            "\u2022 The ship hides your tower in darkness, so you cannot see where to drop.\n"
            f"\u2022 Every floor you place hits the ship. The red bars at the top show how "
            f"many hits it needs ({UFO_BLOCKS[0]} to {UFO_BLOCKS[1]}).\n"
            f"\u2022 Beat it to win +{UFO_BONUS} points for each hit.\n"
            "\u2022 Be careful: if a floor falls off, you still lose a \u2665.")

    def _help_city(self, page):
        self._body(page, "Build one building after another, with no end. When all four "
                         "are done, a new and taller row begins.", pady=(0, 2))
        steps = (
            ("Taller", f"{CITY_FIRST}, {CITY_FIRST + CITY_STEP}, {CITY_FIRST + 2 * CITY_STEP} ... "
                       f"floors per building, up to {CITY_MAX}."),
            ("Faster", f"The crane swings faster after every {CITY_TIER} buildings."),
        )
        for head, text in steps:
            self._head(page, head.upper())
            self._body(page, text)
        self._help_event(
            page, lambda cv: icons.crane_icon(cv, 52, 46, 0.95), f"FROM BUILDING {CITY_MAL_FROM}",
            "#ff9d2e",
            "CRANE MALFUNCTION (City Build only). The crane runs left and right "
            f"by itself. Place {MAL_BLOCKS[0]} to {MAL_BLOCKS[1]} floors and it is fixed.")
        self._help_event(
            page, lambda cv: icons.wind_icon(cv, 52, 56, 1.4), f"FROM BUILDING {CITY_WIND_FROM}",
            "#ff6b6b", "WIND starts (see Events).")
        self._help_event(
            page, lambda cv: icons.alien_icon(cv, 52, 50, 0.32), f"FROM BUILDING {CITY_UFO_FROM}",
            "#7dff6b", "ALIEN SHIP comes (see Events).")

    def _help_climb(self, page):
        self._body(page, "The higher you build, the further you go. A banner shows "
                         "when you reach a new zone.", pady=(0, 4))
        notes = {0: "a construction site", 14: "cranes on the skyline",
                 WIND_FROM: "wind begins", UFO_FROM: "alien ships",
                 152: "the end of the road"}
        for (start, name), col in zip(ZONES, ZONE_COL):
            row = tk.Frame(page, bg=BG)
            row.pack(fill="x", padx=26, pady=1)
            chip = tk.Canvas(row, width=16, height=16, bg=BG, highlightthickness=0)
            chip.pack(side="left", padx=(0, 8))
            chip.create_rectangle(1, 1, 15, 15, fill="#%02x%02x%02x" % col, outline=FG)
            tk.Label(row, text=f"{start:>3}  {name}", bg=BG, fg=FG, width=22, anchor="w",
                     font=("Courier", px(14), "bold")).pack(side="left")
            if start == WIND_FROM or start == UFO_FROM:
                pic = tk.Canvas(row, width=34, height=24, bg=BG, highlightthickness=0)
                pic.pack(side="left")
                if start == WIND_FROM:
                    icons.wind_icon(pic, 17, 18, 0.62)
                else:
                    icons.alien_icon(pic, 17, 14, 0.12)
            if start in notes:
                tk.Label(row, text=notes[start], bg=BG, fg=DIM,
                         font=("Courier", px(12))).pack(side="left", padx=(4, 0))
        self._body(page, "Floor numbers count the floors in your tower.", pady=(8, 0))

    def _build_loading(self):
        page = self.screens["loading"]
        label(page, "CITY BLOXX", 53, GOLD).pack(pady=(150, 6))
        label(page, "preparing the city...", 19, DIM).pack(pady=(0, 44))
        bar = self.load_bar = tk.Canvas(page, width=320, height=28, bg=BG, highlightthickness=0)
        bar.pack()
        bar.create_rectangle(2, 2, 318, 26, outline=FG, width=2)
        self.load_fill = bar.create_rectangle(6, 6, 6, 22, fill=GOLD, outline="")
        self.load_text = label(page, "", 15, DIM)
        self.load_text.pack(pady=14)
        # Holds one hidden text item per font so Tk keeps those fonts cached.
        self.font_keep = tk.Canvas(page, width=1, height=1, bg=BG, highlightthickness=0)
        self.font_keep.pack()

    # ---------- loading ----------
    def _load_step(self):
        """Run one loading step, update the bar, then yield to Tk."""
        try:
            frac, text = next(self._loader)
        except StopIteration:
            self._loader = None
            gc.collect()
            self.show("menu")
            return
        self.load_bar.coords(self.load_fill, 6, 6, 6 + 308 * frac, 22)
        self.load_text.config(text=text)
        self.root.after(1, self._load_step)

    @staticmethod
    def _warm_state(engine, mode, floors, t):
        engine.new_game(mode)
        s = engine.s
        s.building.floors.extend(Floor(W / 2, i % 6, born=-10.0) for i in range(floors))
        s.cam_y = max(0.0, TOWER_TOP - (GROUND - floors * FLOOR_H))
        s.time, s.status = t, "playing"
        return s

    def _loading_steps(self):
        """Each yield shows progress; the work after it runs on the next step."""
        yield 0.02, "Loading sounds"
        self.audio.preload()

        yield 0.06, "Preparing fonts"
        # popups animate through every size, and a font Tk hasn't seen yet
        # costs a layout pass mid-game - so meet them all now and keep them
        fonts = [("Arial", n, "bold") for n in range(4, 49)]
        fonts += [("Arial", n) for n in (9, 10, 16)] + [("Courier", 14, "bold")]
        for f in fonts:
            self.font_keep.create_text(-99, -99, text="Ag0\u2665\u25B2\u26A0", font=f)

        # draw the whole climb once off-screen: every colour, shape and text
        # item the backdrop uses is created before the first real frame
        warm = Engine("classic")
        heights = list(range(0, 168, 3))
        for i, n in enumerate(heights):
            yield 0.12 + 0.78 * i / len(heights), f"Building the city  ({n} floors)"
            s = self._warm_state(warm, "classic", n, 10.0 + i * 3)
            for _ in range(3):
                s.time += 0.05
                self.renderer.draw(s)

        yield 0.92, "Raising the cranes"
        s = self._warm_state(warm, "city", 0, 2.0)
        s.status = "ready"
        for _ in range(3):
            s.time += 0.05
            self.renderer.draw(s)
        self.canvas.update_idletasks()

        yield 1.0, "Ready!"
        self.canvas.delete("all")                # start the first game clean
        r = self.renderer
        r.cache.clear()
        r.pool.reset()
        r._state = None

    def show(self, name):
        self.screen = name
        self.screens[name].tkraise()

    def show_scores(self, mode):
        self.shown_mode = mode
        title = "CLASSIC" if mode == "classic" else "CITY BUILD"
        try:
            top = self.board.top(mode)
        except Exception as err:
            top, title = [], f"Could not read scores: {err}"
        self.scores_mode.config(text=title)
        for i, row in enumerate(self.rows):
            if i < len(top):
                rid, name, score, date = top[i]
                row.config(text=f"{i + 1:>2}. {name:<3} {score:>7}  {date}",
                           fg=GOLD if rid == self.new_id else FG)
            else:
                row.config(text=f"{i + 1:>2}. ---       0            ", fg=DIM)
        self.show("scores")

    # ---------- game flow ----------
    def start(self, mode):
        try:
            self.engine.best = self.board.best(mode)
        except Exception:
            self.engine.best = 0
        self.engine.new_game(mode)
        self.ended_at, self.new_id = None, None
        self.show("game")

    def restart(self):
        self.start(self.engine.s.mode)

    def drop(self):
        # a finished game must not restart before the score has been entered
        if self.screen == "game" and self.engine.s.status not in ("gameover", "won"):
            self.engine.drop()

    def open_entry(self):
        s = self.engine.s
        self.entry_title.config(text="CITY COMPLETE!" if s.status == "won" else "GAME OVER")
        self.entry_score.config(text=f"SCORE  {s.score}")
        self.entry_error.config(text="")
        self.slot = 0                    # the previous name stays pre-filled
        self.paint_letters()
        self.show("entry")

    def spin(self, i, step):
        self.slot = i
        self.letters[i] = (self.letters[i] + step) % len(LETTERS)
        self.paint_letters()

    def paint_letters(self):
        for i, lab in enumerate(self.letter_labels):
            lab.config(text=LETTERS[self.letters[i]], fg=GOLD if i == self.slot else FG)

    def save_score(self):
        s = self.engine.s
        name = "".join(LETTERS[n] for n in self.letters)
        try:
            self.new_id = self.board.add(s.mode, name, s.score)
        except Exception as err:        # stay here so the score is not lost
            self.entry_error.config(text=f"Could not save: {err}")
            return
        self.show_scores(s.mode)

    # ---------- input ----------
    def on_key(self, event):
        key, char = event.keysym, event.char.upper()
        if self.screen == "game":
            if key in ("space", "Return"):
                self.drop()
            elif key == "Escape":
                self.show("menu")
            elif char == "R":
                self.restart()
            elif char == "P":
                self.engine.toggle_pause()
        elif self.screen == "menu":
            if key == "Escape":
                self.root.destroy()
            elif char in ("1", "2"):
                self.start("classic" if char == "1" else "city")
            elif char == "L":
                self.show_scores("classic")
            elif char == "H":
                self.show("help")
        elif self.screen == "help":
            if key in ("Escape", "Return") or char == "H":
                self.show("menu")
            elif key in ("Left", "Right"):
                self.help_turn(-1 if key == "Left" else 1)
        elif self.screen == "entry":
            if key == "Return":
                self.save_score()
            elif key == "Escape":
                self.show_scores(self.engine.s.mode)
            elif key in ("Up", "Down"):
                self.spin(self.slot, 1 if key == "Up" else -1)
            elif key in ("Left", "Right", "BackSpace"):
                self.slot = (self.slot + (1 if key == "Right" else -1)) % 3
                self.paint_letters()
            elif len(char) == 1 and char in LETTERS:
                self.letters[self.slot] = LETTERS.index(char)
                self.slot = min(2, self.slot + 1)
                self.paint_letters()
        elif self.screen == "scores":
            if key == "Return":
                self.start(self.shown_mode)
            elif key == "Escape":
                self.show("menu")

    # ---------- sound ----------
    def _sync_audio(self):
        """Say which music and ambience should be looping right now."""
        loops = set()
        if self.screen == "game":
            s = self.engine.s
            loops.add("game_music")
            if s.status in ("playing", "ready"):
                if s.wind_state != "calm":
                    loops.add("wind")
                if s.ufo_warn > 0 or s.ufo_left:
                    loops.add("alien")
        elif self.screen != "loading":
            loops.add("menu_music")
        self.audio.set_loops(loops)

    # ---------- loop ----------
    def tick(self):
        now = time.perf_counter()
        dt, self.last = min(now - self.last, 0.05), now
        try:
            if self.screen == "game":
                self.engine.update(dt)
                for name in self.engine.s.sounds:
                    self.audio.play(name)
                self.engine.s.sounds.clear()
                self.renderer.draw(self.engine.s)
                if self.engine.s.status in ("gameover", "won"):
                    if self.ended_at is None:
                        self.ended_at = now
                    elif now - self.ended_at >= END_DELAY:
                        self.open_entry()
        except Exception:       # report it, but never let the loop die
            traceback.print_exc()
        self._sync_audio()
        # Deadline-based pacing: the time spent drawing is subtracted from the
        # wait, so a slow frame doesn't push every later frame back with it.
        self.next += self.FRAME
        done = time.perf_counter()
        if self.next < done - self.FRAME:      # fell behind: skip, don't spiral
            self.next = done
        self.root.after(max(1, int((self.next - done) * 1000)), self.tick)
