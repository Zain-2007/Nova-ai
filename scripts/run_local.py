"""Start the Nova services and clean up their processes on exit."""

import os
import secrets
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path
from time import sleep

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
LLAMA = ROOT / "models" / "llama" / "llama-server.exe"
VITE = FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"
LOCAL_MODELS = (
    ("qwen/qwen2.5-1.5b-instruct-q4_k_m.gguf", 1117320736, "Qwen2.5-1.5B-Instruct Q4_K_M"),
    ("small/smollm2-135m-instruct-q4_k_m.gguf", 105454432, "SmolLM2-135M-Instruct Q4_K_M"),
)


def find_model(allow_small):
    if LLAMA.is_file():
        for relative, size, name in LOCAL_MODELS if allow_small else LOCAL_MODELS[:1]:
            path = ROOT / "models" / relative
            if path.is_file() and path.stat().st_size == size:
                return path, name
    return None


def main():
    load_dotenv(ROOT / ".env")
    node = shutil.which("node.exe" if sys.platform == "win32" else "node")
    if not node or not VITE.is_file():
        print("Run setup.bat first to install Nova's dependencies.", file=sys.stderr)
        return 1
    backend_env = dict(os.environ)
    public_env = {key: value for key, value in os.environ.items() if key.upper() not in {
        "GEMINI_API_KEY", "GOOGLE_API_KEY", "NOVA_LOCAL_API_KEY", "LLAMA_API_KEY", "NOVA_ADMIN_PASSWORD",
    }}
    allow_small = os.getenv("NOVA_ALLOW_SMALL_MODEL", "0") == "1"
    local_enabled = os.getenv("NOVA_LOCAL_MODEL", "1").lower() not in ("0", "false", "off")
    optional_model = find_model(allow_small) if local_enabled else None
    children = []
    try:
        if optional_model:
            path, name = optional_model
            shared_key = secrets.token_urlsafe(32)
            backend_env["NOVA_LOCAL_API_KEY"] = shared_key
            runner = subprocess.Popen(  # nosec B603
                [str(LLAMA), "-m", str(path), "--alias", name, "--host", "127.0.0.1", "--port", "8091",
                 "-ngl", "0", "-t", "4", "-c", "2048", "--parallel", "1", "--no-ui"],
                cwd=ROOT, env={**public_env, "LLAMA_API_KEY": shared_key},
            )
            children.append(runner)
        backend = subprocess.Popen(  # nosec B603
            [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1",
             "--port", "8000", "--no-server-header"], cwd=ROOT, env=backend_env,
        )
        children.append(backend)
        # Resolve Node from the user's installation and invoke the pinned Vite entrypoint.
        frontend = subprocess.Popen([node, str(VITE), "--strictPort"], cwd=FRONTEND, env=public_env)  # nosec B603
        children.append(frontend)
        print("Frontend http://localhost:5173 | Backend http://localhost:8000 | Swagger http://localhost:8000/docs", flush=True)
        while backend.poll() is None and frontend.poll() is None:
            sleep(.5)
        return backend.returncode or frontend.returncode or 0
    except KeyboardInterrupt:
        return 0
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    raise SystemExit(main())

