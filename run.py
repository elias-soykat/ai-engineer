"""Single-command launcher for Accounting API + Invoice Intake Backend/Frontend."""

import atexit
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlparse


def _ensure_venv() -> None:
    """Re-exec with local .venv interpreter if invoked from global Python without deps."""
    root = Path(__file__).resolve().parent
    venv_python = (
        root / ".venv" / "Scripts" / "python.exe"
        if os.name == "nt"
        else root / ".venv" / "bin" / "python"
    )
    if not venv_python.exists():
        return
    try:
        current = Path(sys.executable).resolve()
        target = venv_python.resolve()
    except OSError:
        return
    if current != target and os.environ.get("INVOICE_INTAKE_REEXEC") != "1":
        env = dict(os.environ, INVOICE_INTAKE_REEXEC="1")
        completed = subprocess.run([str(target), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
        raise SystemExit(completed.returncode)


_ensure_venv()

import httpx
import uvicorn

from backend.config import BASE_DIR, get_settings


def is_port_healthy(url: str) -> bool:
    """Return True if the target /health endpoint responds 200."""
    try:
        res = httpx.get(f"{url.rstrip('/')}/health", timeout=1.5)
        return res.status_code == 200
    except httpx.HTTPError:
        return False


def ensure_accounting_api(settings) -> subprocess.Popen | None:
    """Start accounting_api.py if AUTO_START_ACCOUNTING_API is enabled and port 8080 is not yet up."""
    if is_port_healthy(settings.accounting_api_url):
        print(f"[run.py] Accounting API already running at {settings.accounting_api_url}")
        return None

    if not settings.auto_start_accounting_api:
        print(f"[run.py] Warning: Accounting API not reachable at {settings.accounting_api_url}")
        return None

    parsed = urlparse(settings.accounting_api_url)
    if parsed.hostname not in ("localhost", "127.0.0.1"):
        return None

    api_script = BASE_DIR / "accounting_api.py"
    if not api_script.exists():
        raise FileNotFoundError(f"Missing {api_script}")

    print(f"[run.py] Starting Accounting API ({api_script})...")
    proc = subprocess.Popen(
        [sys.executable, str(api_script)],
        cwd=str(BASE_DIR),
    )

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        if is_port_healthy(settings.accounting_api_url):
            print(f"[run.py] Accounting API ready at {settings.accounting_api_url}")
            return proc
        if proc.poll() is not None:
            raise RuntimeError("accounting_api.py exited unexpectedly.")
        time.sleep(0.25)

    raise RuntimeError("Timed out waiting for accounting_api.py to become healthy.")


def main() -> None:
    settings = get_settings()
    settings.ensure_directories()

    dist_index = BASE_DIR / "frontend" / "dist" / "index.html"
    if not dist_index.exists():
        print(
            "[run.py] Warning: frontend/dist not found. Run 'cd frontend && npm run build' "
            "to serve the UI from FastAPI, or run 'npm run dev' separately."
        )

    accounting_proc = ensure_accounting_api(settings)

    def _cleanup() -> None:
        if accounting_proc and accounting_proc.poll() is None:
            print("\n[run.py] Stopping Accounting API...")
            accounting_proc.terminate()
            try:
                accounting_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                accounting_proc.kill()

    atexit.register(_cleanup)

    print(f"[run.py] Starting Invoice Intake App at http://{settings.host}:{settings.port}")
    try:
        uvicorn.run(
            "backend.main:app",
            host=settings.host,
            port=settings.port,
            reload=False,
            log_level="info",
        )
    finally:
        _cleanup()


if __name__ == "__main__":
    os.chdir(str(BASE_DIR))
    main()
