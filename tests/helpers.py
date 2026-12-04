import os
import sys
import time

# Make the project files (detector.py, storage.py, gui.py) importable.
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_DIR)

# Shared counters for all test files.
results = {"passed": 0, "failed": 0}


def check(name, condition):
    """Print OK or FAIL for one check and count the result."""
    if condition:
        results["passed"] += 1
        print("  OK  ", name)
    else:
        results["failed"] += 1
        print("  FAIL", name)


def pump(root, seconds):
    """Let Tkinter run its events (and after() calls) for the given time."""
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.02)


def close_window(root):
    """Cancel all waiting after() calls, then close the window without error messages."""
    for job in root.tk.call("after", "info"):
        root.after_cancel(job)
    root.destroy()


def wait_until(root, condition, timeout=2.0):
    """Run Tkinter events until condition() is True or the timeout passes."""
    end = time.time() + timeout
    while time.time() < end:
        root.update()
        if condition():
            return True
        time.sleep(0.02)
    return condition()
