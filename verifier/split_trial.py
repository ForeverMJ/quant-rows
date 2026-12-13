"""Score the archived methods with the frozen front end, then with row-contract rules."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from drafts import replace_method
from native import replay
from row_contract import normalize_contract
from run import HERE, Unsupported, compare, sources
from score_iterators import score
from split_rows import split_score


def assess(c,h,r,g,method,w):
    block="Block"+g.upper()
    with_method,_=replace_method(r,block,method)
    try:
        first=compare(w,c,h,with_method,"dequantize_row_"+g,block)
    except Unsupported:
        first=score(c,h,r,g,method,w)
        if first["status"]=="unsupported" and ".split_at_mut(" in method:
            first=split_score(c,h,r,g,method,w)
    if first["status"]!="unsupported":
        return first,first
    try:
        lowered=normalize_contract(r,g,method)
        second=score(c,h,r,g,lowered,w)
    except Unsupported as err:
        second=dict(status="unsupported",reason=str(err))
    return first,second


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml");cli.add_argument("candle")
    args=cli.parse_args()
    for f in ("frozen.sha256","v2.sha256","v3.sha256"):
        subprocess.run(["sha256sum","--quiet","-c",f],cwd=HERE,check=True)
    c,h,r=sources(args.ggml,args.candle)
    suite=HERE/"split-trial"
    methods=[]; cases={}
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        for path in sorted(suite.glob("*.rs")):
            g=path.stem
            method=path.read_text()
            first,second=assess(c,h,r,g,method,w)
            cases[g]=dict(frozen=first,retrospective=second)
            methods.append((g,"draft",method))
        ref=(suite/"q4_1.rs").read_text()
        controls={}
        for old,new in [("ys.len() % qk, 0","ys.len() % qk, 1"),
                        ("let half = qk / 2","let half = qk / 4"),
                        ("q >> 4","q >> 3")]:
            if ref.count(old)!=1: raise RuntimeError("unexpected control input")
            _,res=assess(c,h,r,"q4_1",ref.replace(old,new),w)
            controls[new]=res
        if [v["status"] for v in controls.values()]!=["unsupported","unsupported","different_integer_lane"]:
            raise RuntimeError(controls)
    native=replay(args.ggml,r,methods)
    for g,case in cases.items():
        case["native"]=native["draft_"+g]
    print(json.dumps(dict(cases=cases,controls=controls),indent=2))


if __name__=="__main__":main()
