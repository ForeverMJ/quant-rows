"""Archive the first delivered method, then time the immutable verifier per method."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

root = Path(__file__).resolve().parents[1]
work, ggml, candle, output = map(Path, sys.argv[1:])
output.mkdir(parents=True, exist_ok=False)
verifier = root / "verifier"
prior_hashes = json.loads((root/"blind/prior-hashes.json").read_text())
report = []
for fmt in ("q4_0", "q4_1", "q5_0", "q5_1", "q8_0"):
    row = {"format": fmt, "attempts": []}
    report.append(row)
    for f in sorted(work.glob(fmt + "-*.json")):
        run = json.loads(f.read_text())
        events = [json.loads(line) for line in (work/f.stem/"events.ndjson").read_text().splitlines()]
        finish = [e["part"] for e in events if e["type"] == "step_finish"]
        row["attempts"].append({"exit": run["exit"], "ms": run["durationMs"],
                                "model": run["model"], "usage": [p.get("tokens") for p in finish]})
        text = "\n".join(e["part"]["text"] for e in events if e["type"] == "text").strip()
        if not text:
            continue
        fence = re.fullmatch(r"```(?:rust)?\s*\n(.*?)\n```", text, re.S)
        dest = output/(fmt+".rs")
        dest.write_text((fence[1] if fence else text)+"\n")
        row["prior_identical"] = prior_hashes.get(hashlib.sha256(dest.read_bytes()).hexdigest(), [])
        start = time.monotonic()
        proc = subprocess.run([sys.executable, str(verifier/"check_width.py"), str(ggml), str(candle),
                               "--candidate",fmt,str(dest)], stdout=subprocess.PIPE, text=True)
        row["verify_wall_s"] = round(time.monotonic()-start,3)
        row["verification"] = json.loads(proc.stdout)[0]
        break
(output/"results.json").write_text(json.dumps(report,indent=2)+"\n")
