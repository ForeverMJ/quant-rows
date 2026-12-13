"""Batch-check local Rust methods, including single-use floating products."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from lift import Unsupported
from product_locals import lower_products
from run import HERE, sources
from split_trial import assess


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml")
    cli.add_argument("candle")
    cli.add_argument("--candidate", nargs=2, action="append", required=True,
                     metavar=("FORMAT", "FILE"))
    args = cli.parse_args()
    # Snapshot candidates so the prior checker and extension see the same source.
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        command = [sys.executable, str(HERE / "check_fp.py"), args.ggml, args.candle]
        methods = []
        for index, (fmt, file) in enumerate(args.candidate):
            source = Path(file).read_bytes()
            snapshot = work / f"case{index}.rs"
            snapshot.write_bytes(source)
            command.extend(["--candidate", fmt, str(snapshot)])
            methods.append(source.decode())
        prior = subprocess.run(command, stdout=subprocess.PIPE, text=True)
        if prior.returncode not in (0, 1, 2):
            prior.check_returncode()
        rows = json.loads(prior.stdout)
        pinned = sources(args.ggml, args.candle)
        for row, (fmt, file), method in zip(rows, args.candidate, methods, strict=True):
            row["file"] = Path(file).name
            if row.get("formal", {}).get("status") != "unsupported":
                continue
            try:
                normalized = lower_products(method)
            except Unsupported:
                continue
            _, proof = assess(*pinned, fmt, normalized, work)
            row["formal"] = dict(route="product_local", **proof)
            if row["native"]["status"] == "match":
                row["status"] = proof["status"]
    print(json.dumps(rows, indent=2))
    if any(row["status"] in ("different", "different_integer_lane") for row in rows):
        return 1
    return 0 if all(row["status"] == "proved_under_contract" for row in rows) else 2


if __name__ == "__main__":
    raise SystemExit(main())
