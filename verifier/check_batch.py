"""Verify trusted local Rust methods together; pass FORMAT FILE for each candidate."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

from lift import Unsupported, body
from native import replay
from run import HERE, sources
from split_trial import assess

FORMATS = {"q4_0","q4_1","q5_0","q5_1","q8_0"}
SIGNATURE = "fn to_float(xs: &[Self], ys: &mut [f32])"


def replay_group(repo, source, methods):
    if not methods:
        return {}
    try:
        return replay(repo, source, methods)
    except subprocess.CalledProcessError as err:
        if len(methods)==1:
            fmt,tag,_ = methods[0]
            return {tag+"_"+fmt: {"status":"build_or_replay_error","exit":err.returncode}}
        cut=len(methods)//2
        return replay_group(repo,source,methods[:cut]) | replay_group(repo,source,methods[cut:])


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml")
    cli.add_argument("candle")
    cli.add_argument("--candidate",nargs=2,action="append",metavar=("FORMAT","FILE"),required=True)
    args=cli.parse_args()
    started=time.monotonic()
    for manifest in ("frozen.sha256","v2.sha256","v3.sha256","batch.sha256"):
        subprocess.run(["sha256sum","--quiet","-c",manifest],cwd=HERE,check=True)
    c,h,r=sources(args.ggml,args.candle)
    cases=[]; methods=[]
    with tempfile.TemporaryDirectory() as tmp:
        for index,(fmt,filename) in enumerate(args.candidate):
            if fmt not in FORMATS:
                cli.error("unsupported format "+fmt)
            path=Path(filename); text=path.read_text()
            case=dict(format=fmt,file=path.name,sha256=hashlib.sha256(text.encode()).hexdigest())
            cases.append(case)
            try:
                if not text.strip().startswith(SIGNATURE) or text[text.index("{"):].strip()!="{"+body(text,SIGNATURE)+"}":
                    raise Unsupported("expected one complete to_float method")
                before=time.monotonic()
                _,proof=assess(c,h,r,fmt,text,Path(tmp))
                case.update(formal=proof,formal_seconds=round(time.monotonic()-before,3))
                methods.append((fmt,"case"+str(index),text))
            except (Unsupported,ValueError) as err:
                case.update(status="unsupported",reason=str(err))
    seen=replay_group(args.ggml,r,methods)
    for index,case in enumerate(cases):
        if "formal" not in case: continue
        native=seen["case"+str(index)+"_"+case["format"]]
        case["native"]=native if native["status"]=="match" else {"status":native["status"]}
        case["status"]=case["formal"]["status"] if native["status"]=="match" else native["status"]
    print(json.dumps(dict(cases=cases,elapsed_seconds=round(time.monotonic()-started,3)),indent=2))
    if any(c["status"] in ("different_integer_lane","different") for c in cases): return 1
    return 0 if all(c["status"]=="proved_under_contract" for c in cases) else 2


if __name__=="__main__":raise SystemExit(main())
