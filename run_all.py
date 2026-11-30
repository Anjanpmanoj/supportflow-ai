"""Run the API and the Streamlit UI together, for ONE free hosting service.

    python run_all.py

Streamlit listens on $PORT (the public port on Render/Railway) and talks to
the FastAPI backend over localhost, so only one service is needed. That means
one cold start instead of two, and one service counting against the free
instance-hours instead of two.

If either process stops, this script stops too, so the host restarts it.
"""

import os
import signal
import subprocess
import sys
import time


def main() -> int:
    public_port = os.environ.get("PORT", "8501")
    api_port = os.environ.get("API_PORT", "8000")

    env = os.environ.copy()
    env.setdefault("SUPPORTFLOW_API_URL", f"http://127.0.0.1:{api_port}")

    api = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "main:app",
            "--host", "127.0.0.1", "--port", api_port,
        ],
        env=env,
    )
    ui = subprocess.Popen(
        [
            sys.executable, "-m", "streamlit", "run", "app.py",
            "--server.port", public_port,
            "--server.address", "0.0.0.0",
            "--server.headless", "true",
        ],
        env=env,
    )
    children = (api, ui)

    def stop(*_):
        for child in children:
            if child.poll() is None:
                child.terminate()

    signal.signal(signal.SIGTERM, lambda *a: (stop(), sys.exit(0)))

    try:
        while all(child.poll() is None for child in children):
            time.sleep(2)
    finally:
        stop()
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()

    print("A process exited; shutting down so the host can restart us.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
