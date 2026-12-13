"""Check the actual shipping Rust methods against immutable GGML and Candle sources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from textwrap import dedent

ROOT = Path(__file__).resolve().parents[1]
VERIFIER = ROOT / "verifier"
PINS = {
    "ggml": ("https://github.com/ggml-org/ggml.git", "4b326040f9303c302abf1ab9703261be2286b167"),
    "candle": ("https://github.com/huggingface/candle.git", "27c71477232e245c413d7f8d8ce8d466d97fe5a5"),
}


def upstream(name, provided):
    url, pin = PINS[name]
    if provided:
        repo = Path(provided).resolve()
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
        repo = cache / "quant-rows" / name
        repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", repo], check=True)
    if subprocess.run(["git", "-C", repo, "cat-file", "-e", pin + "^{commit}"],
                      stderr=subprocess.DEVNULL).returncode:
        subprocess.run(["git", "-C", repo, "fetch", "--depth=1", url, pin], check=True)
    return repo


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in PINS:
        cli.add_argument("--" + name)
    cli.add_argument("--blind", action="store_true", help="score frozen first drafts instead of shipping methods")
    args = cli.parse_args()
    for manifest in sorted(VERIFIER.glob("*.sha256")):
        subprocess.run(["sha256sum", "--quiet", "-c", manifest.name], cwd=VERIFIER, check=True)
    for line in (ROOT / "blind/freeze.sha256").read_text().splitlines():
        digest, file = line.split(maxsplit=1)
        path = ROOT / "blind/protocol.md" if file == "../../quant-rows/blind/protocol.md" else VERIFIER / file
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"frozen file changed: {file}")
    command = [sys.executable, str(VERIFIER / "check_width.py"),
               str(upstream("ggml", args.ggml)), str(upstream("candle", args.candle))]
    with tempfile.TemporaryDirectory() as tmp:
        for fmt in ("q4_0", "q4_1", "q5_0", "q5_1", "q8_0"):
            if args.blind:
                path = ROOT / "blind" / (fmt + ".rs")
            else:
                source = (ROOT / "src" / (fmt + ".rs")).read_text()
                pattern = rf"use super::\*;\s*impl Block{fmt.upper()} \{{\n(.*?)\n\}}\s*"
                wrapper = re.fullmatch(pattern, source, re.S)
                if not wrapper:
                    raise ValueError(f"unexpected module for {fmt}")
                method = dedent(wrapper[1]).removeprefix("pub(super) ")
                path = Path(tmp) / (fmt + ".rs")
                path.write_text(method + "\n")
            command.extend(["--candidate", fmt, str(path)])
        result = subprocess.run(command, stdout=subprocess.PIPE, text=True)
        rows = json.loads(result.stdout)
        print(json.dumps(rows, indent=2))
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
