"""Check original candidates with the frozen verifier and the width extension."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from lift import Unsupported
from run import HERE, sources
from split_trial import assess
from width_rows import normalize_width


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml")
    cli.add_argument("candle")
    cli.add_argument("--candidate", nargs=2, action="append", required=True)
    args = cli.parse_args()
    command = [sys.executable, str(HERE / "check_products.py"), args.ggml, args.candle]
    for fmt, name in args.candidate:
        command.extend(["--candidate", fmt, name])
    prior = subprocess.run(command, stdout=subprocess.PIPE, text=True)
    if prior.returncode not in (0, 1, 2):
        prior.check_returncode()
    rows = json.loads(prior.stdout)
    pinned = sources(args.ggml, args.candle)
    with tempfile.TemporaryDirectory() as work:
        for row, (fmt, name) in zip(rows, args.candidate, strict=True):
            if row.get("formal", {}).get("status") != "unsupported":
                continue
            method = Path(name).read_text()
            if hashlib.sha256(method.encode()).hexdigest() != row["sha256"]:
                raise RuntimeError(f"candidate changed during verification: {name}")
            try:
                normalized = normalize_width(pinned[2], fmt, method)
            except Unsupported as err:
                row["width_diagnostic"] = str(err)
                continue
            _, proof = assess(*pinned, fmt, normalized, Path(work))
            row["formal"] = dict(route="width", **proof)
            if row["native"]["status"] == "match":
                row["status"] = proof["status"]
    print(json.dumps(rows, indent=2))
    if any(row["status"] in ("different", "different_integer_lane") for row in rows):
        return 1
    return 0 if all(row["status"] == "proved_under_contract" for row in rows) else 2


if __name__ == "__main__":
    raise SystemExit(main())
