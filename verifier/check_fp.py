"""Batch-check local methods with the archived rules plus the FP-local front end."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from check_batch import FORMATS, SIGNATURE, replay_group
from fp_locals import verdict
from lift import body, require, Unsupported
from run import HERE, sources


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml")
    cli.add_argument("candle")
    cli.add_argument("--candidate",nargs=2,action="append",required=True,metavar=("FORMAT","FILE"))
    args=cli.parse_args()
    for manifest in ("frozen.sha256","v2.sha256","v3.sha256","batch.sha256","fp.sha256"):
        subprocess.run(["sha256sum","--quiet","-c",manifest],cwd=HERE,check=True)
    c,h,r=sources(args.ggml,args.candle)
    rows=[]; methods=[]
    with tempfile.TemporaryDirectory() as tmp:
        for i,(fmt,filename) in enumerate(args.candidate):
            if fmt not in FORMATS:cli.error(f"unknown format {fmt}")
            method=Path(filename).read_text()
            row=dict(format=fmt,file=Path(filename).name,sha256=hashlib.sha256(method.encode()).hexdigest())
            rows.append(row)
            try:
                require(method.strip().startswith(SIGNATURE) and
                        method[method.index("{"):].strip()=="{"+body(method,SIGNATURE)+"}",
                        "expected exactly one to_float method")
                row["formal"]=verdict(c,h,r,fmt,method,Path(tmp))
                methods.append((fmt,"case"+str(i),method))
            except (ValueError,Unsupported) as err:
                row.update(status="unsupported",reason=str(err))
    native=replay_group(args.ggml,r,methods)
    for i,row in enumerate(rows):
        if "formal" not in row:continue
        result=native["case"+str(i)+"_"+row["format"]]
        row["native"]=result if result["status"]=="match" else {"status":result["status"]}
        row["status"]=row["formal"]["status"] if result["status"]=="match" else result["status"]
    print(json.dumps(rows,indent=2))
    if any(x["status"] in ("different","different_integer_lane") for x in rows):return 1
    return 0 if all(x["status"]=="proved_under_contract" for x in rows) else 2


if __name__=="__main__":raise SystemExit(main())
