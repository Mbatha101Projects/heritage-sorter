"""
STEP 5 - Live sorting: drop files OR folders into the Inbox; they are sorted within seconds.
  python watch.py
Leave the window open. Stop with Ctrl+C. The dashboard (output/dashboard.html) refreshes itself.
"""
import queue
import sys
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hs.pipeline import Engine  # noqa: E402
from hs.report import write_outputs  # noqa: E402

SWEEP_SECONDS = 5
work, pending, lock = queue.Queue(), set(), threading.Lock()


def wait_until_copied(path, checks=3, pause=1.0):
    """Wait until a file or folder stops growing (copy finished)."""
    last, stable = None, 0
    for _ in range(1800):
        try:
            if path.is_dir():
                files = [f for f in path.rglob("*") if f.is_file()]
                snap = (len(files), sum(f.stat().st_size for f in files))
            else:
                if time.time() - path.stat().st_mtime > 3:
                    return True
                snap = path.stat().st_size
        except (FileNotFoundError, PermissionError):
            if not path.exists():
                return False
            snap = None
        stable = stable + 1 if snap == last and snap is not None else 0
        if stable >= checks:
            return True
        last = snap
        time.sleep(pause)
    return True


def main():
    engine = Engine()
    inbox = engine.cfg.inbox
    if engine.ai:
        print(f"[AI] {engine.ai.available()[1]}")

    def enqueue(p):
        p = Path(p)
        if p.parent != inbox or p.name.startswith("~$"):
            return
        with lock:
            if p in pending:
                return
            pending.add(p)
        work.put(p)

    def worker():
        while True:
            p = work.get()
            try:
                if p.exists() and wait_until_copied(p):
                    engine.process_inbox_item(p)
                    write_outputs(engine, live=True)
            except Exception as ex:
                print(f"[ERROR] {p.name}: {type(ex).__name__}: {ex}")
            finally:
                with lock:
                    pending.discard(p)

    def sweeper():
        while True:
            time.sleep(SWEEP_SECONDS)
            for item in inbox.iterdir():
                enqueue(item)

    class Handler(FileSystemEventHandler):
        def on_created(self, ev):
            enqueue(ev.src_path)

        def on_moved(self, ev):
            enqueue(ev.dest_path)

    threading.Thread(target=worker, daemon=True).start()
    for item in inbox.iterdir():
        enqueue(item)
    obs = PollingObserver(timeout=1) if engine.cfg.raw.get("use_polling") else Observer()
    obs.schedule(Handler(), str(inbox), recursive=False)
    obs.start()
    threading.Thread(target=sweeper, daemon=True).start()
    write_outputs(engine, live=True)
    print(f"Watching {inbox}\nDrop files or folders there. Dashboard: {engine.cfg.database.parent / 'dashboard.html'}"
          f"\nPress Ctrl+C to stop.\n")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        obs.stop()
    obs.join()


if __name__ == "__main__":
    main()
