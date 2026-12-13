"""Run a fresh five-format trial into a new directory; no updates to the release records."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument("boulder", type=Path)
cli.add_argument("ggml", type=Path)
cli.add_argument("candle", type=Path)
cli.add_argument("output", type=Path)
args = cli.parse_args()
if not Path(os.environ.get("OPENCODE_BIN", "")).is_file():
    cli.error("set OPENCODE_BIN to the absolute native OpenCode executable")
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=False)
env = dict(os.environ, MIGRATION_MODEL="openai/gpt-6.2-sol")


def generate(fmt):
    prompt = out / (fmt + ".txt")
    prompt.write_bytes(subprocess.check_output([sys.executable, root / "verifier/make_prompt.py",
                                               args.ggml, args.candle, fmt, "--free"]))
    for attempt in (1, 2):
        location = out / f"{fmt}-{attempt}"
        with location.with_suffix(".json").open("w") as meta:
            subprocess.run(["bun", root / "scripts/worker.ts", args.boulder.resolve(),
                            location, prompt], stdout=meta, env=env)
        events = location / "events.ndjson"
        if events.exists() and any(json.loads(line).get("type") == "text"
                                   for line in events.read_text().splitlines()):
            return


with ThreadPoolExecutor(max_workers=5) as pool:
    list(pool.map(generate, ("q4_0", "q4_1", "q5_0", "q5_1", "q8_0")))
subprocess.run([sys.executable, root / "scripts/collect_trial.py", out, args.ggml.resolve(),
                args.candle.resolve(), out / "scored"], check=True)
