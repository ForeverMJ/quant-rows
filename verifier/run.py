"""Measure automatic row equivalence on every pinned GGML row dequantizer."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

import angr
import claripy
from capstone import Cs, CS_ARCH_X86, CS_MODE_64, CS_OP_MEM
from elftools.elf.elffile import ELFFile

from lift import Unsupported, layout, lift, require

HERE=Path(__file__).resolve().parent
GGML="4b326040f9303c302abf1ab9703261be2286b167"
CANDLE="27c71477232e245c413d7f8d8ce8d466d97fe5a5"


def sources(c_repo,r_repo):
    def read(repo,rev,path):
        return subprocess.check_output(["git","-C",repo,"show",rev+":"+path],text=True)
    return (read(c_repo,GGML,"src/ggml-quants.c"),read(c_repo,GGML,"src/ggml-common.h"),
            read(r_repo,CANDLE,"candle-core/src/quantized/k_quants.rs"))


def compile_projections(w,kernel,rust):
    prefix="rs" if rust else "cc"
    out=[]
    for k,store in enumerate(kernel.stores):
        name=prefix+str(k)
        if rust:
            f=(f'#[no_mangle] pub extern "C" fn {name}(raw:u32, qh:u32, j:u32)->i64 {{\n'
               + "let byte=raw as "+("i8" if kernel.signed else "u8")+";\nlet j=j as usize;\n")
        else:
            f=(f'int64_t {name}(uint32_t raw,uint32_t qh,int j) {{\n'
               + ("int8_t" if kernel.signed else "uint8_t")+" byte=raw;\n")
        out.append(f+store.projection+"\n}")
    path=w/(prefix+(".rs" if rust else ".c"))
    path.write_text(("" if rust else "#include <stdint.h>\n")+"\n".join(out))
    obj=w/(prefix+".o")
    cmd=(["rustc","--edition=2021","--crate-type=lib","--emit=obj","-Awarnings","-O"] if rust
         else ["gcc","-std=c11","-O2","-fcf-protection=none","-c","-ffunction-sections"])
    built=subprocess.run([*cmd,path,"-o",obj],capture_output=True,text=True)
    require(built.returncode==0,"integer projection did not compile")
    result={}
    with obj.open("rb") as f:
        elf=ELFFile(f)
        for k,store in enumerate(kernel.stores):
            sym,=elf.get_section_by_name(".symtab").get_symbol_by_name(prefix+str(k))
            idx=sym["st_shndx"]
            require(not any(s["sh_type"] in ("SHT_REL","SHT_RELA") and s["sh_info"]==idx
                            for s in elf.iter_sections()),"relocation in projection")
            sec=elf.get_section(idx)
            offset=sym["st_value"]-sec["sh_addr"]
            result[id(store)]=sec.data()[offset:offset+sym["st_size"]]
    return result


def symbolic(code):
    base=0x410000
    dec=Cs(CS_ARCH_X86,CS_MODE_64)
    dec.detail=True
    ins=list(dec.disasm(code,base))
    require(ins and ins[-1].mnemonic=="ret" and not ins[-1].op_str and
            sum(x.size for x in ins)==len(code),"unrecognized scalar leaf")
    ops={"mov","lea","movzx","movsx","shr","sar","shl","cdqe","movsxd","and","or","add","sub","xor"}
    for inst in ins[:-1]:
        require(inst.mnemonic in ops and (inst.mnemonic=="lea" or
                all(o.type!=CS_OP_MEM for o in inst.operands)),"unsupported instruction: "+inst.mnemonic)
    proj=angr.load_shellcode(code,arch="amd64",load_address=base)
    state=proj.factory.blank_state(addr=base,add_options={angr.options.SYMBOL_FILL_UNCONSTRAINED_REGISTERS})
    q=claripy.BVS("payload",8)
    h=claripy.BVS("metadata",32)
    j=claripy.BVS("position",32)
    state.regs.edi=claripy.ZeroExt(24,q)
    state.regs.esi=h
    state.regs.edx=j
    for inst in ins[:-1]:
        require(state.addr==inst.address,"nonlinear scalar path")
        edges=proj.factory.successors(state,num_inst=1)
        require(len(edges.flat_successors)==1 and not edges.unconstrained_successors,"unsupported execution")
        state=edges.flat_successors[0]
    require(state.addr==ins[-1].address and not state.solver.constraints,"uncovered return")
    ret=state.regs.rax
    require(not (ret.variables-(q.variables|h.variables|j.variables)),"unspecified register dependence")
    return ret,q,h,j


def compare(w,src,head,rs,name,block):
    kernels=[lift(src,head,rs,name,block,r) for r in (False,True)]
    a,b=kernels
    require(a.width==b.width and a.signed==b.signed and a.meta==b.meta,"input schema differs")
    layouts=[layout(k) for k in kernels]
    codes=[compile_projections(w,k,r) for k,r in zip(kernels,(False,True))]
    # Independent named bytes in this block and a shared four-byte little-endian word.
    data=[claripy.BVS(f"qs_{i}",8) for i in range(max(a.trips,b.trips))]
    meta=claripy.BVS("qh",32)
    cache={}
    eqs=[]
    for lane in range(a.width):
        pair=[l[lane] for l in layouts]
        left,right=[s for s,j in pair]
        require((left.factor,left.bias)==(right.factor,right.bias),"floating operand or order mismatch")
        values=[]
        for (s,pos),table in zip(pair,codes):
            code=table[id(s)]
            if code not in cache: cache[code]=symbolic(code)
            expr,q,h,j=cache[code]
            v=claripy.replace_dict(expr,{q.hash():data[pos],h.hash():meta,j.hash():claripy.BVV(pos,32)})
            values.append(v)
        eqs.append(values[0]!=values[1])
    solver=claripy.Solver(timeout=15000)
    if solver.satisfiable(extra_constraints=[claripy.Or(*eqs)]):
        return {"status":"different_integer_lane","lane":next(i for i,e in enumerate(eqs)
                    if solver.satisfiable(extra_constraints=[e]))}
    return dict(status="proved_under_contract",width=a.width,proved_lanes=len(eqs),
                projected_leaf_programs=len(cache),max_blocks=2**31//a.width)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ggml")
    cli.add_argument("candle")
    args=cli.parse_args()
    start=time.monotonic()
    c,header,r=sources(args.ggml,args.candle)
    names=re.findall(r"^void (dequantize_row_\w+)\(",c,re.M)
    if names!=json.loads((HERE/"cohort.json").read_text()): raise RuntimeError("cohort changed")
    candidates={b[5:].lower().replace("_",""):b for b in re.findall(r"impl GgmlType for (Block\w+) \{",r)}
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        for name in names:
            stamp=time.monotonic()
            block=candidates.get(name.removeprefix("dequantize_row_").lower().replace("_",""))
            if not block: result=dict(status="no_named_candidate")
            else:
                try: result=compare(w,c,header,r,name,block)
                except Unsupported as e: result=dict(status="unsupported",reason=str(e))
            rows.append(dict(name=name,block=block,seconds=round(time.monotonic()-stamp,3),**result))
        controls=[]
        name="dequantize_row_q5_0"
        marker=r.index("impl GgmlType for BlockQ5_0")
        end=r.index("impl GgmlType for BlockQ5_1",marker)
        chunk=r[marker:end]
        for old,new in [("((qh >> (j + 12)) & 0x10)","((qh >> (j + 11)) & 0x10)"),
                        ("for j in 0..(QK5_0 / 2)","for j in 0..(QK5_0 / 2 - 1)"),
                        ("ys[i * QK5_0 + j + QK5_0 / 2]","ys[i * QK5_0 + j]")]:
            if chunk.count(old)!=1: raise RuntimeError("control context changed: "+old)
            try: verdict=compare(w,c,header,r[:marker]+chunk.replace(old,new)+r[end:],name,"BlockQ5_0")
            except Unsupported as ex: verdict=dict(status="unsupported",reason=str(ex))
            controls.append(dict(mutation=new,**verdict))
        if [x['status'] for x in controls]!=['different_integer_lane','unsupported','unsupported']:
            raise RuntimeError(f"unexpected control verdicts: {controls}")
    print(json.dumps(dict(ggml=GGML,candle=CANDLE,rows=rows,counts=dict(Counter(x["status"] for x in rows)),
          seconds_including_controls=round(time.monotonic()-start,3),controls=controls,
          rustc=subprocess.check_output(["rustc","-V"],text=True).strip(),
          gcc=subprocess.check_output(["gcc","-dumpfullversion"],text=True).strip()),indent=2))


if __name__=="__main__":
    main()
