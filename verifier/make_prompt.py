"""Emit the repeatable first-draft request for a supported kernel."""
import argparse
from pathlib import Path
import re
import subprocess


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml");cli.add_argument("candle")
    cli.add_argument("format", choices=["q4_0","q4_1","q5_0","q5_1","q8_0"])
    cli.add_argument("--free",action="store_true",help="omit the verifier loop convention")
    args=cli.parse_args()
    def source(path,revision,file):
        return subprocess.check_output(["git","-C",path,"show",revision+":"+file],text=True)
    c=source(args.ggml,"4b326040f9303c302abf1ab9703261be2286b167","src/ggml-quants.c")
    r=source(args.candle,"27c71477232e245c413d7f8d8ce8d466d97fe5a5","candle-core/src/quantized/k_quants.rs")
    fmt=args.format
    block="Block"+fmt.upper()
    width="QK"+fmt[1:].upper()
    code=re.search(r"^void dequantize_row_"+fmt+r"\(.*?^}",c,re.S|re.M)[0]
    decl=re.search(r"pub struct "+block+r" \{.*?^}",r,re.S|re.M)[0]
    print(f"Translate the following C CPU row dequantization kernel to safe Rust. "
          f"Return ONLY the method fn to_float(xs: &[Self], ys: &mut [f32]) {{ ... }} "
          f"for impl GgmlType for {block}, no markdown, no extra functions. "
          f"The preexisting Rust type is below. {width} and Self::BLCK_SIZE are 32, "
          f"f16 has to_f32(). Use only safe Rust std and existing fields/constants. "
          f"On legal inputs ys.len() == 32 * xs.len(), d and any m are finite, "
          f"byte order is little endian. Match GGML's ordered binary32 computation "
          f"without fused operations.\n{decl}\n\n{code}")
    if not args.free:
        guide=Path(__file__).with_name("guide.txt").read_text()
        if fmt=="q8_0":
            # One byte per output in Q8_0; the other four formats unpack two.
            guide=guide.replace("0..(WIDTH / 2)", "0..WIDTH").replace(
                "ys[i * WIDTH + j] or ys[i * WIDTH + j + WIDTH / 2]", "ys[i * WIDTH + j]")
        print("\n"+guide,end="")


if __name__=="__main__":main()
