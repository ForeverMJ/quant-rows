"""Re-score delivered first drafts without altering the frozen verifier."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

from lift import Unsupported, body
from native import replay
from run import HERE,compare,sources


def replace_method(source,block,new):
    where=source.index("impl GgmlType for "+block+" {")
    at=source.index("fn to_float(",where)
    start=source.index("{",at)
    old=body(source[at:],"fn to_float(")
    end=start+len(old)+2
    return source[:at]+new+source[end:],source[at:end]


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml");cli.add_argument("candle")
    args=cli.parse_args()
    subprocess.run(["sha256sum","--quiet","-c","frozen.sha256"],cwd=HERE,check=True)
    c,h,rs=sources(args.ggml,args.candle)
    rows=[]
    methods=[]
    with tempfile.TemporaryDirectory() as tmp:
        for g in ("q4_0","q4_1","q5_0","q5_1","q8_0"):
            block="Block"+g.upper()
            path=HERE/"first-drafts"/(g+".rs")
            new=path.read_text() if path.exists() else ""
            edited,original=replace_method(rs,block,new)
            methods.append((g,"upstream",original))
            if not new: continue
            methods.append((g,"draft",new))
            t=time.monotonic()
            try: verdict=compare(Path(tmp),c,h,edited,"dequantize_row_"+g,block)
            except Unsupported as e: verdict=dict(status="unsupported",reason=str(e))
            rows.append(dict(format=g,sha256=hashlib.sha256(new.encode()).hexdigest(),
                             seconds=round(time.monotonic()-t,3),**verdict))
    native=replay(args.ggml,rs,methods)
    print(json.dumps(dict(frozen_first_drafts=rows,native=native),indent=2))


if __name__=="__main__":
    main()
