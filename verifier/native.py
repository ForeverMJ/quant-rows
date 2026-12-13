"""Replay extracted upstream / first-draft methods with the original C oracle."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from lift import body
from run import GGML, HERE


def replay(c_repo,rs,methods):
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        run=lambda *cmd: subprocess.run(cmd,cwd=w,check=True)
        run("git","-C",Path(c_repo).resolve(),"archive","-o",w/"src.tar",GGML,"include","src")
        run("tar","xf","src.tar")
        shutil.copyfile(HERE/"Cargo.toml",w/"Cargo.toml")
        shutil.copyfile(HERE/"Cargo.lock",w/"Cargo.lock")
        rcode=["use half::f16;","use byteorder::{ByteOrder,LittleEndian};"]
        ccode=['#include "ggml-quants.h"','#include <stdint.h>','#include <stdio.h>',
               '#include <string.h>','#include <stddef.h>']
        # Get offsets from C's actual compiler and assert them in the Rust build.
        layouts=ccode.copy()+["int main(void) {"]
        formats=sorted(set(g for g,_,_ in methods))
        for g in formats:
            block="Block"+g.upper()
            decl=body(rs,"pub struct "+block+" {")
            fields=re.findall(r"pub\(crate\) (\w+):",decl)
            t="block_"+g
            outputs=[f"sizeof({t})",f"_Alignof({t})"]+[f"offsetof({t},{f})" for f in fields]
            layouts.append('printf("'+" ".join(["%zu"]*len(outputs))+'\\n",'+",".join(outputs)+");")
        (w/"layout.c").write_text("\n".join(layouts+["}"]))
        run("gcc","-std=c11","-Isrc","-Iinclude","layout.c","-o","layout")
        actual=subprocess.check_output([w/"layout"],text=True).splitlines()
        for g,line in zip(formats,actual):
            block="Block"+g.upper()
            key="QK"+g[1:].upper()
            decl=body(rs,"pub struct "+block+" {")
            fields=re.findall(r"pub\(crate\) (\w+):",decl)
            size,align,*offsets=map(int,line.split())
            rcode.extend([re.search(r"pub const "+key+r": usize = \d+;",rs)[0],
                      "#[repr(C)] pub struct "+block+" {"+decl+"}",
                      "const _: () = {",
                      f"assert!(std::mem::size_of::<{block}>()=={size});",
                      f"assert!({align}%std::mem::align_of::<{block}>()==0);",
                      *[f"assert!(std::mem::offset_of!({block},{f})=={off});" for f,off in zip(fields,offsets)],"};"])
        funcs=[]
        for g,tag,method in methods:
            key="QK"+g[1:].upper()
            block="Block"+g.upper()
            sym=tag+"_"+g
            # The associated constant lives on the common type; each method has its own name.
            if not any(s.startswith("impl "+block+" { const BLCK_SIZE") for s in rcode):
                rcode.append("impl "+block+" { const BLCK_SIZE: usize="+key+"; }")
            rcode.append("impl "+block+" {"+method.replace("fn to_float(","fn "+sym+"(",1)+"}")
            rcode.append(f'''#[no_mangle] pub unsafe extern "C" fn {sym}(x:*const {block},y:*mut f32,n:usize) {{
                {block}::{sym}(std::slice::from_raw_parts(x,n),std::slice::from_raw_parts_mut(y,n*32)); }}''')
            t="block_"+g
            has_m=" m:" in body(rs,"pub struct "+block+" {")
            ccode.append(f'''extern void {sym}(const {t}*,float*,size_t);
static int test_{sym}(void) {{
    {t} x[65]; float a[2082],b[2082]; unsigned seed=107;
    for(int row=0;row<4096;row++) {{
        int n=row%66;
        for(int i=0;i<n;i++) {{
            unsigned char *bytes=(unsigned char*)&x[i];
            for(size_t j=0;j<sizeof(x[i]);j++) {{seed=seed*1664525u+1013904223u;bytes[j]=seed>>24;}}
            if((x[i].d&0x7c00)==0x7c00) x[i].d ^= 1024;
            {"if((x[i].m&0x7c00)==0x7c00) x[i].m ^= 1024;" if has_m else ""}
        }}
        for(int i=0;i<32*n+2;i++) {{a[i]=1e30f;b[i]=-1e30f;}}
        dequantize_row_{g}(x,a+1,32*n); {sym}(x,b+1,n);
        if(memcmp(a+1,b+1,32*n*4)||a[0]!=1e30f||b[0]!=-1e30f||
           a[32*n+1]!=1e30f||b[32*n+1]!=-1e30f) return 1;
    }} return 0;
}}''')
            funcs.append(sym)
        ccode.append('int main(void) {')
        for sym in funcs:
            ccode.append('printf("'+sym+' %d\\n", test_'+sym+'());')
        ccode.append('}')
        (w/"src/lib.rs").write_text("\n".join(rcode))
        (w/"test.c").write_text("\n".join(ccode))
        run("cargo","build","--release","--locked","--target-dir",w/"target")
        run("gcc","-std=c11","-O2","-ffp-contract=off","-march=x86-64","-fno-fast-math",
            "-ffunction-sections","-fdata-sections","-Isrc","-Iinclude","test.c","src/ggml-quants.c",
            "target/release/libauto_rows_replay.a","-Wl,--gc-sections","-lpthread","-ldl","-lm","-o","replay")
        return {sym:{"status":"match" if flag=="0" else "different","rows":4096,
                "elements":sum(i%66 for i in range(4096))*32}
                for sym,flag in (s.split() for s in subprocess.check_output([w/"replay"],text=True).splitlines())}
