"""Recheck the archived Q5_1 and controls against the pinned sources."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from check_batch import replay_group
from lift import Unsupported
from product_locals import lower_products
from run import sources
from split_trial import assess

cli = argparse.ArgumentParser(description=__doc__)
cli.add_argument("ggml")
cli.add_argument("candle")
args = cli.parse_args()
c, h, r = sources(args.ggml, args.candle)
source = (root / "fp-trial/q5_1.rs").read_text()
cases = [
    ("original", source, "proved_under_contract", "match"),
    ("renamed", source.replace("p0", "first_product").replace("p1", "second_product"), "proved_under_contract", "match"),
    ("wrong_shift", source.replace("q >> 4", "q >> 3"), "different_integer_lane", "different"),
    ("wrong_scale", source.replace("x0 * d", "x0 * m"), "unsupported", "different"),
    ("reassociated", source.replace("x0 * d", "x0 * (d + m)").replace("p0 + m", "p0"), "unsupported", "different"),
    ("shadowed", source.replace("let p1", "let d = m;\n            let p1"), "unsupported", "different"),
    ("reused", source.replace("p1 + m", "p0 + m"), "unsupported", "different"),
]
native = replay_group(args.ggml, r, [("q5_1", name, text) for name, text, _, _ in cases])
rows = []
with tempfile.TemporaryDirectory() as work:
    for name, text, expected_formal, expected_native in cases:
        try:
            _, formal = assess(c, h, r, "q5_1", lower_products(text), Path(work))
        except Unsupported as error:
            formal = dict(status="unsupported", reason=str(error))
        replay = native[name + "_q5_1"]
        rows.append(dict(case=name, formal=formal, native={k:v for k,v in replay.items() if k in ("status","rows","elements")},
                         expected=(formal["status"] == expected_formal and replay["status"] == expected_native)))
print(json.dumps(rows, indent=2))
sys.exit(0 if all(row["expected"] for row in rows) else 1)
