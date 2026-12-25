"""Prepare the pinned, same-origin Pyodide runtime for static hosting."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

VERSION = "0.27.7"
BASE = f"https://cdn.jsdelivr.net/pyodide/v{VERSION}/full/"
FILES = {
    "pyodide-lock.json": "9c45b916001a750f4102fc287494f3eab215909c7535c626a20db80fd6333e2c",
    "pyodide.asm.js": "6b4c90de5b7172873f04f21884d0e9d2274e305fe32116558fe3e4fbe3618d51",
    "pyodide.asm.wasm": "a50dd1843f805a0b7c45b61037ee0d7b26dfe85efe0e18ef95a34ad24e401f5f",
    "pyodide.js": "b4cb23a53aba19c221659b9fb40a2f18281d685691dc06647fb0afd0681baf98",
    "python_stdlib.zip": "16611534726e5d8ac2bd8f926410b2dcb8d6f49aa24913463533b457a2115c16",
    "sqlite3-1.0.0-cp312-cp312-pyodide_2024_0_wasm32.whl": "43061928762b03482676a1e11dcef99a003148e59fe914b6a3e41180c382cfc3",
}


def prepare(destination, source=None):
    destination.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        target = destination / name
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            candidate = Path(tmp) / name
            if source:
                shutil.copyfile(source / name, candidate)
            else:
                subprocess.run(["curl", "-fsSL", "--max-time", "120", BASE + name, "-o", str(candidate)], check=True)
            if hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
                raise ValueError(f"Checksum mismatch: {name}")
            shutil.copyfile(candidate, target)
    print(f"Prepared {len(FILES)} verified Pyodide {VERSION} runtime files.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Optional local copy of the pinned runtime.")
    parser.add_argument("--destination", type=Path, default=Path(__file__).resolve().parents[1] / "playground" / "runtime")
    args = parser.parse_args()
    prepare(args.destination, args.source)
