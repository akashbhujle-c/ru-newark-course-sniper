"""Start the Course Sniper server:  python run.py   (works on macOS, Windows and Linux)."""
import os
import sys
import webbrowser
import threading

import uvicorn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import config  # noqa: E402

if __name__ == "__main__":
    s = config.settings
    url = f"http://{'localhost' if s.host in ('127.0.0.1', '0.0.0.0') else s.host}:{s.port}"
    print(f"\n  RU-Newark Course Sniper → {url}\n  (Ctrl+C to stop; keep this window open to keep monitoring)\n")
    if "--no-browser" not in sys.argv and os.getenv("OPEN_BROWSER", "1") == "1" and s.host in ("127.0.0.1", "localhost"):
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("app.main:app", host=s.host, port=s.port, log_level="info", proxy_headers=True)
