# run_gui.py — launcher used for PyInstaller
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")

print("run_gui: CWD =", os.getcwd())
print("run_gui: HERE =", HERE)
print("run_gui: SRC =", SRC)
print("run_gui: sys.path[0] before =", sys.path[0] if sys.path else None)

# When running as a PyInstaller frozen app, sys._MEIPASS is used for bundled resources.
frozen = getattr(sys, "frozen", False)
if frozen:
    print("run_gui: running frozen (PyInstaller). sys._MEIPASS=", getattr(sys, "_MEIPASS", None))
else:
    # Only insert local src into sys.path in development (not when frozen)
    if os.path.isdir(SRC) and SRC not in sys.path:
        sys.path.insert(0, SRC)
        print("run_gui: inserted SRC into sys.path")

print("run_gui: sys.path[0] after =", sys.path[0])
print("run_gui: first 5 sys.path entries:", sys.path[:5])

# Debug: list src contents if available
print("run_gui: src exists?", os.path.isdir(SRC))
if os.path.isdir(SRC):
    try:
        print("run_gui: src contents:", os.listdir(SRC))
    except Exception as e:
        print("run_gui: failed listing src:", e)

# Import package entrypoint
try:
    # import as package so relative imports inside photo_watermark work
    from photo_watermark import gui
except Exception as e:
    print("run_gui: import failed:", repr(e))
    raise

if __name__ == "__main__":
    gui.main()
