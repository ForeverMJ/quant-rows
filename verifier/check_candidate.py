"""Check one trusted local to_float method against a pinned GGML row kernel."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from drafts import replace_method
from lift import body
from native import replay
from run import HERE, Unsupported, compare, sources
from score_iterators import score
from split_rows import split_score


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml");cli.add_argument("candle")
    cli.add_argument("format",choices=["q4_0","q4_1","q5_0","q5_1","q8_0"])
    cli.add_argument("submission",type=Path)
    args=cli.parse_args()
    for file in ("frozen.sha256","v2.sha256","v3.sha256"):
        subprocess.run(["sha256sum","--quiet","-c",file],cwd=HERE,check=True)
    c,h,r=sources(args.ggml,args.candle)
    g=args.format
    candidate=args.submission.read_text()
    block="Block"+g.upper()
    signature = "fn to_float(xs: &[Self], ys: &mut [f32])"
    if not candidate.strip().startswith(signature):
        print(json.dumps(dict(status="unsupported",reason="expected one to_float method")))
        return 2
    try:
        method_body = body(candidate, signature)
    except (ValueError, Unsupported):
        print(json.dumps(dict(status="unsupported",reason="invalid method body")))
        return 2
    if candidate[candidate.index("{"):].strip() != "{"+method_body+"}":
        print(json.dumps(dict(status="unsupported",reason="trailing code outside method")))
        return 2
    updated,_=replace_method(r,block,candidate)
    with tempfile.TemporaryDirectory() as tmp:
        try: result=compare(Path(tmp),c,h,updated,"dequantize_row_"+g,block)
        except Unsupported:
            result=score(c,h,r,g,candidate,Path(tmp))
            if result["status"]=="unsupported" and ".split_at_mut(" in candidate:
                result=split_score(c,h,r,g,candidate,Path(tmp))
    # Only an original method that compiles and passes the independent native
    # checks is eligible for a final success. Native-only success cannot promote it.
    try:
        observed=replay(args.ggml,r,[(g,"input",candidate)])["input_"+g]
    except subprocess.CalledProcessError as err:
        print(json.dumps(dict(status="build_or_replay_error",exit=err.returncode)))
        return 2
    if observed["status"]=="different":
        # The native comparison exits on its first failed row.
        observed={"status":"different"}
    status=result["status"] if observed["status"]=="match" else "native_difference"
    print(json.dumps(dict(status=status,formal=result,native=observed),indent=2))
    if status=="proved_under_contract":return 0
    return 1 if status in ("different_integer_lane","native_difference") else 2


if __name__=="__main__":raise SystemExit(main())
