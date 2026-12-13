import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import time

from drafts import replace_method
from iterators import normalize
from run import HERE, Unsupported, compare, sources


def score(c,h,r,g,method,w):
    block="Block"+g.upper()
    t=time.monotonic()
    try:
        normalized=normalize(r,block,method)
        synthetic,_=replace_method(r,block,normalized)
        verdict=compare(w,c,h,synthetic,"dequantize_row_"+g,block)
    except Unsupported as e:
        verdict=dict(status="unsupported",reason=str(e))
    return dict(format=g,seconds=round(time.monotonic()-t,3),**verdict)


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("ggml");cli.add_argument("candle")
    args=cli.parse_args()
    subprocess.run(["sha256sum","--quiet","-c","frozen.sha256"],cwd=HERE,check=True)
    c,h,r=sources(args.ggml,args.candle)
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        for path in sorted((HERE/"first-drafts").glob("*.rs")):
            rows.append(score(c,h,r,path.stem,path.read_text(),w))
        ref=(HERE/"first-drafts/q5_0.rs").read_text()
        mutations=[("j + 12","j + 11"),("from_le_bytes","from_be_bytes"),
                   ("y[j + half]","y[j]"),("Self::BLCK_SIZE))","16))")]
        controls=[]
        for old,new in mutations:
            if ref.count(old)!=1: raise RuntimeError("outdated control")
            controls.append(dict(change=new,**score(c,h,r,"q5_0",ref.replace(old,new),w)))
        if [c["status"] for c in controls] != ["different_integer_lane"]+["unsupported"]*3:
            raise RuntimeError(controls)
    print(json.dumps(dict(retrospective=True,rows=rows,controls=controls),indent=2))


if __name__=="__main__":main()
