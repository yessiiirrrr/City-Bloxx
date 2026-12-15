import gc
import tkinter as tk
from ui.window import GameWindow

if __name__ == "__main__":
    root = tk.Tk()
    GameWindow(root)
    # Tk churns through many short-lived objects; fewer, cheaper GC passes
    # avoid the occasional pause that shows up as a dropped frame.
    gc.collect()
    gc.freeze()
    gc.set_threshold(20000, 20, 100)
    root.mainloop()
