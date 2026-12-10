"""Fetch fixed, checksum-verified public assets. Downloads can resume."""

import argparse
import hashlib
import shutil
# Downloads use a fixed curl command with pinned assets and output paths.
import subprocess  # nosec B404
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
E5 = "https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx"
QWEN = "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9"
SMOL = "https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/resolve/09816acd5d99df7be770d85ea30822623dab342c"
LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b11553/llama-b11553-bin-win-cpu-x64.zip"
RUNTIME = (LLAMA, "llama.zip", "5b1d1648f176d981a22e45e069eb52732437f824ea6a6159ca78e4a4bf792b07")
ASSETS = {
    "encoder": [
        (f"{E5}/model_qint8_avx512_vnni.onnx", "e5/model.onnx", "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"),
        (f"{E5}/tokenizer.json", "e5/tokenizer.json", "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
    ],
    "offline": [
        (f"{QWEN}/qwen2.5-1.5b-instruct-q4_k_m.gguf", "qwen/qwen2.5-1.5b-instruct-q4_k_m.gguf", "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"),
        RUNTIME,
    ],
    "small": [
        (f"{SMOL}/SmolLM2-135M-Instruct-Q4_K_M.gguf", "small/smollm2-135m-instruct-q4_k_m.gguf", "2e8040ceae7815abe0dcb3540b9995eaa1fa0d2ca9e797d0a635ae4433c68c2d"),
        RUNTIME,
    ],
}
SIZES = {"e5/model.onnx": 118346824, "e5/tokenizer.json": 17082730,
         "qwen/qwen2.5-1.5b-instruct-q4_k_m.gguf": 1117320736,
         "small/smollm2-135m-instruct-q4_k_m.gguf": 105454432}


def checksum(path):
    if path.is_file():
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    return ""


def download_segments(curl, url, partial, total, workers):
    size = 4 * 1024 * 1024
    directory = partial.with_suffix(".segments")
    directory.mkdir(exist_ok=True)

    def transfer(start):
        end = min(start + size, total) - 1
        expected = end - start + 1
        path = directory / str(start)
        incoming = path.with_suffix(".incoming")
        if path.exists() and path.stat().st_size > expected:
            path.unlink()
        for attempt in range(4):
            length = path.stat().st_size if path.exists() else 0
            if length == expected:
                return path
            offset = start + length
            incoming.unlink(missing_ok=True)
            result = subprocess.run(  # nosec B603
                [curl, "--fail", "--location", "--max-time", "180", "--connect-timeout", "15",
                 "--speed-limit", "500", "--speed-time", "60", "--silent", "--show-error",
                 "--range", f"{offset}-{end}", "--output", str(incoming), "--write-out", "%{http_code}",
                 f"{url}?download=true&part={offset}&attempt={attempt}"],
                capture_output=True, text=True, check=False,
            )
            if result.stdout == "206" and incoming.exists() and incoming.stat().st_size <= expected - length:
                with path.open("ab") as sink, incoming.open("rb") as stream:
                    shutil.copyfileobj(stream, sink)
        if path.exists() and path.stat().st_size == expected:
            return path
        raise RuntimeError(f"Unfinished download segment at byte {start}. Run the same command to resume.")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        with partial.open("wb") as sink:
            for path in pool.map(transfer, range(0, total, size)):
                with path.open("rb") as source:
                    shutil.copyfileobj(source, sink)
    return directory


def download(curl, url, relpath, expected, workers):
    target = MODELS / relpath
    target.parent.mkdir(parents=True, exist_ok=True)
    if checksum(target) == expected:
        print(f"Verified {relpath}", flush=True)
        return target
    partial = target.with_name(target.name + ".part")
    print(f"Downloading {relpath}", flush=True)
    segments = None
    if workers > 1 and relpath in SIZES:
        segments = download_segments(curl, url, partial, SIZES[relpath], workers)
    else:
        command = [curl, "--fail", "--location", "--retry", "2", "--connect-timeout", "15",
                   "--speed-limit", "500", "--speed-time", "90", "--silent", "--show-error",
                   "--output", str(partial), url]
        # Commands use fixed public asset URLs and a path contained in the project.
        if partial.exists():
            resumed = subprocess.run([*command, "--continue-at", "-"], check=False)  # nosec B603
            if resumed.returncode:
                partial.unlink(missing_ok=True)
                subprocess.run(command, check=True)  # nosec B603
        else:
            subprocess.run(command, check=True)  # nosec B603
    if segments is not None:
        for entry in segments.iterdir():
            entry.unlink()
        segments.rmdir()
    if checksum(partial) != expected:
        partial.unlink(missing_ok=True)
        raise RuntimeError(f"SHA-256 verification failed for {relpath}")
    partial.replace(target)
    print(f"Verified {relpath}", flush=True)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("all", *ASSETS), default="all", nargs="?")
    parser.add_argument("--workers", type=int, choices=range(1, 25), default=1, help="Parallel HTTP range streams for model files")
    args = parser.parse_args()
    curl = shutil.which("curl.exe" if sys.platform == "win32" else "curl")
    if not curl:
        parser.error("curl is required")
    groups = {key: ASSETS[key] for key in ("encoder", "offline")} if args.group == "all" else {args.group: ASSETS[args.group]}
    for group, assets in groups.items():
        paths = [download(curl, *asset, args.workers) for asset in assets]
        if group in ("offline", "small"):
            if sys.platform != "win32":
                parser.error("The bundled llama.cpp runtime download is for x64 Windows.")
            destination = MODELS / "llama"
            destination.mkdir(exist_ok=True)
            with zipfile.ZipFile(paths[-1]) as archive:
                for entry in archive.infolist():
                    # The verified distribution uses flat filenames.
                    if not entry.is_dir() and entry.filename == Path(entry.filename).name:
                        archive.extract(entry, destination)
            if not (destination / "llama-server.exe").is_file():
                raise RuntimeError("Verified archive did not contain llama-server.exe")


if __name__ == "__main__":
    main()

