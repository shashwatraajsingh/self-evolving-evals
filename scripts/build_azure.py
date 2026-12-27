"""Create an additive Azure Static Web Apps deployment from the existing portfolio."""
import argparse
import json
from pathlib import Path
import shutil

from prepare_runtime import prepare

ROOT = Path(__file__).resolve().parents[1]
CSP = "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; style-src 'self'; img-src 'self' data:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'"


def build(source, destination, runtime_source=None):
    source, destination = source.resolve(), destination.resolve()
    if destination.exists():
        raise ValueError("Use a new output directory; do not overwrite an existing site.")
    if not all((source / name).is_file() for name in ("index.html", "staticwebapp.config.json", "evals/index.html", "grounded/index.html")):
        raise ValueError("Source is not the existing portfolio layout.")
    shutil.copytree(source, destination)
    target = destination / "evals" / "playground"
    if target.exists():
        shutil.rmtree(target)  # inside the newly created output only
    shutil.copytree(ROOT / "playground", target, ignore=shutil.ignore_patterns("runtime", "__pycache__"))
    shutil.copyfile(ROOT / "verify_eval_contract.py", destination / "evals" / "verify_eval_contract.py")
    prepare(target / "runtime", runtime_source)
    replay = destination / "evals" / "index.html"
    text = replay.read_text()
    if 'href="playground/"' not in text:
        marker = '</section>\n<section class="panel"'
        if marker not in text:
            raise ValueError("Replay layout changed; inspect and add the navigation link manually.")
        text = text.replace(marker, '<p class="note"><a href="playground/"><strong>Open the interactive playground →</strong></a> Create a regression and run the actual Python harness in your browser.</p>' + marker, 1)
        replay.write_text(text)
    config = destination / "staticwebapp.config.json"
    settings = json.loads(config.read_text())
    # Azure normalizes directory routes and rejects slash/no-slash pairs.
    # Auto normalizes folder URLs; an exact index rule also matches the folder.
    paths = {"/evals/playground", "/evals/playground/", "/evals/playground/index.html", "/evals/playground/*", "/grounded", "/grounded/", "/evals", "/evals/"}
    settings["trailingSlash"] = "auto"
    settings["routes"] = [
        {"route": "/evals/playground/index.html", "headers": {"Content-Security-Policy": CSP}},
        {"route": "/evals/playground/*", "headers": {"Content-Security-Policy": CSP}},
        *[route for route in settings.get("routes", []) if route.get("route") not in paths],
    ]
    settings.setdefault("mimeTypes", {}).update({".wasm": "application/wasm", ".py": "text/plain", ".whl": "application/octet-stream"})
    config.write_text(json.dumps(settings, indent=2) + "\n")
    print(f"Prepared Azure deployment: {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("portfolio", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--runtime-source", type=Path)
    args = parser.parse_args()
    build(args.portfolio, args.output, args.runtime_source)
