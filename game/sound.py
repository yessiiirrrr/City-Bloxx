"""Plays the game's music and sound effects without extra packages (no Tk).

Windows uses the built-in media player interface (MCI), macOS uses ``afplay``,
Linux uses ``mpg123`` or ``ffplay`` if one is installed.  If a sound cannot be
played, the game carries on silently and the reason is printed once.

``play()`` fires a one-off effect.  ``set_loops()`` says which sounds should be
repeating right now; anything no longer listed is stopped.
"""
import atexit
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

# inside a PyInstaller .exe the bundled files are unpacked to sys._MEIPASS
_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
SOUND_DIR = _ROOT / "sounds"
SOUNDS = {
    "perfect": "Badge1.mp3",            # perfect / combo drop
    "place": "structureplace.mp3",      # any other floor that stays
    "fail": "miss-collapse.mp3",
    "alien_hit": "alienhit.mp3",
    "alien": "alien.mp3",
    "wind": "wind.mp3",
    "menu_music": "Mainmenu.mp3",
    "game_music": "ingame.mp3",
}
# loops that pause N seconds after finishing; any other loop repeats straight away
GAP_AFTER = {"alien": 2.0}
# 0.0 - 1.0, so the music sits underneath the effects
VOLUME = {"menu_music": 0.5, "game_music": 0.35, "wind": 0.7}


class SoundPlayer:
    def __init__(self):
        self._mci = None
        self._command = None
        self._ready = set()          # Windows: sounds already opened
        self._shots = []             # running one-off processes
        self._loops = {}             # name -> [process or None, time started, time ended]
        self._wanted = frozenset()
        self._closed = False
        self._warned = False
        if sys.platform == "win32":
            import ctypes
            self._mci = ctypes.windll.winmm.mciSendStringW
        elif sys.platform == "darwin":
            self._command = "afplay"
        elif shutil.which("mpg123"):
            self._command = "mpg123"
        elif shutil.which("ffplay"):
            self._command = "ffplay"
        # Starting a sound can block for tens of ms, so a worker thread owns
        # all playback and the game only drops a message in a queue.
        self._jobs = queue.Queue()
        self._thread = threading.Thread(target=self._worker, daemon=True, name="sound")
        self._thread.start()
        atexit.register(self.close)  # don't leave music playing after quitting

    # ---------- called from the game ----------
    def preload(self):
        self._jobs.put(("preload", None))

    def play(self, name):
        self._jobs.put(("play", name))

    def set_loops(self, names):
        """Cheap to call every frame: only changes are sent to the worker."""
        names = frozenset(names)
        if names != self._wanted:
            self._wanted = names
            self._jobs.put(("loops", names))

    def close(self):
        if not self._closed:
            self._closed = True
            self._jobs.put(("close", None))
            self._thread.join(timeout=1.0)

    # ---------- worker thread ----------
    def _worker(self):
        while True:
            try:
                job, arg = self._jobs.get(timeout=0.05)
            except queue.Empty:
                job, arg = None, None
            try:
                if job == "play":
                    self._start(arg)
                elif job == "loops":
                    self._change_loops(arg)
                elif job == "preload":
                    self._preload()
                elif job == "close":
                    self._change_loops(frozenset())
                    for proc in self._shots:
                        self._kill(proc)
                    return
                self._keep_looping()
            except Exception as err:            # never let the sound thread die
                self._warn(f"sound error: {err}")

    def _preload(self):
        for name, file in SOUNDS.items():
            path = SOUND_DIR / file
            if not path.is_file():
                self._warn(f"missing sound file: {path}")
            elif self._mci:
                self._open(name)

    def _change_loops(self, names):
        for name in list(self._loops):
            if name not in names:
                proc = self._loops.pop(name)[0]
                if self._mci:
                    self._mci(f"stop {name}", None, 0, None)
                else:
                    self._kill(proc)
        for name in names:
            if name not in self._loops:
                self._loops[name] = [self._start(name, loop=True), time.monotonic(), None]

    def _keep_looping(self):
        now = time.monotonic()
        for name, state in self._loops.items():
            proc, since, ended = state
            gap = GAP_AFTER.get(name)
            if gap:
                if ended is None:
                    if not self._playing(name, proc):
                        state[2] = now          # just finished: start the pause
                    continue
                due = now - ended >= gap
            else:   # Windows repeats by itself; elsewhere restart a finished player
                due = proc is not None and proc.poll() is not None and now - since > 0.5
            if due:
                self._kill(proc)
                self._loops[name] = [self._start(name, loop=True), now, None]

    def _playing(self, name, proc):
        if self._mci:
            import ctypes
            mode = ctypes.create_unicode_buffer(32)
            self._mci(f"status {name} mode", mode, 32, None)
            return mode.value == "playing"
        return proc is not None and proc.poll() is None

    def _open(self, name):
        """Windows: load a sound once and set its volume."""
        if name not in self._ready:
            path = SOUND_DIR / SOUNDS[name]
            if self._mci(f'open "{path}" type mpegvideo alias {name}', None, 0, None):
                self._warn(f"Windows could not open {path}")
                return False
            self._mci(f"setaudio {name} volume to {int(VOLUME.get(name, 1.0) * 1000)}",
                      None, 0, None)
            self._ready.add(name)
        return True

    def _start(self, name, loop=False):
        """Play a sound from the beginning. Returns the process, if there is one."""
        path = SOUND_DIR / SOUNDS[name]
        if not path.is_file():
            self._warn(f"missing sound file: {path}")
        elif self._mci:
            if self._open(name):
                repeat = " repeat" if loop and name not in GAP_AFTER else ""
                if self._mci(f"play {name} from 0{repeat}", None, 0, None):
                    self._warn(f"Windows could not play {path}")
        elif self._command:
            volume = VOLUME.get(name, 1.0)
            args = {"afplay": ["-v", str(volume)],
                    "mpg123": ["-q", "-f", str(int(32768 * volume))],
                    "ffplay": ["-nodisp", "-autoexit", "-loglevel", "quiet",
                               "-volume", str(int(100 * volume))]}[self._command]
            try:
                proc = subprocess.Popen([self._command, *args, str(path)],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as err:
                self._warn(f"could not start {self._command}: {err}")
                return None
            if not loop:
                self._shots = [p for p in self._shots if p.poll() is None] + [proc]
            return proc
        else:
            self._warn("install mpg123 or ffplay to hear sounds")
        return None

    @staticmethod
    def _kill(proc):
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()

    def _warn(self, message):
        if not self._warned:
            print("Sound:", message, file=sys.stderr)
            self._warned = True
