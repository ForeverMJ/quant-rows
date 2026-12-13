"""Fail-closed front end for counted, straight-line CPU dequantizers.

Output addresses are evaluated from source. Integer value expressions are passed
to the original language compiler rather than translated between C and Rust.
"""
from dataclasses import dataclass
import re

import z3


class Unsupported(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Unsupported(reason)


def body(src, marker):
    start = src.index("{", src.index(marker))
    depth = 1
    for pos in range(start + 1, len(src)):
        depth += (src[pos] == "{") - (src[pos] == "}")
        if not depth:
            return src[start+1:pos]
    raise Unsupported("unbalanced body")


def compact(src):
    return re.sub(r"\s+", "", src)


def c_width(header, key):
    m = re.search(r"^#define\s+" + key + r"\s+(\d+)\s*$", header, re.M)
    require(m, "C block width not a literal")
    return int(m[1])


def rust_width(src, key):
    m = re.search(r"pub const " + key + r": usize = (\d+);", src)
    require(m, "Rust block width not a literal")
    return int(m[1])


@dataclass
class Kernel:
    width: int
    trips: int
    stores: list
    signed: bool
    meta: bool


@dataclass
class Store:
    addr: str
    factor: str
    bias: str
    projection: str


def address(expr, width, j):
    # A small expression parser for nonnegative affine row offsets. Restrict
    # grammar so all intermediate C signed int values are in range as well.
    parts = expr.split("+")
    require(parts[0] == "i*W" and all(x in {"j","0","W/2"} for x in parts[1:]),
            "unsupported output address: " + expr)
    return sum({"j":j,"0":0,"W/2":width//2}[part] for part in parts[1:])


def lift(src, header, rsrc, name, block, rust):
    text = body(body(rsrc, "impl GgmlType for " + block + " {"), "fn to_float(") if rust else body(src, "void "+name+"(")
    if rust:
        require(re.search(r"fn to_float\(xs: &\[Self\], ys: &mut \[f32\]\)",body(rsrc,"impl GgmlType for "+block+" {")), "unexpected Rust signature")
        key_match = re.search(r"const BLCK_SIZE: usize = (\w+);",body(rsrc,"impl GgmlType for "+block+" {"))
        require(key_match, "missing Rust width")
        key = key_match[1]
        width = rust_width(rsrc, key)
    else:
        require(re.search(r"void "+name+r"\(const block_\w+ \* GGML_RESTRICT x, float \* GGML_RESTRICT y, int64_t k\)",src), "unexpected C signature")
        ckey = re.search(r"static const int qk = (\w+);", text)
        require(ckey, "outer loop outside counted-index family")
        key = ckey[1]
        width = c_width(header,key)
    require(0 < width <= 512 and width%2==0, "width outside domain")
    text = compact(text).replace(key,"W")
    if rust:
        # The release-only contract does not execute debug_assert!.
        text=re.sub(r'debug_assert!\(k\.is_multiple_of\((qk|W)\),"[^"]*"\);','',text)
        alias = "letqk=Self::BLCK_SIZE;"
        text=text.replace("letk=ys.len();"+alias, "letk=ys.len();").replace("qk","W") if alias in text else text
        outer=r"letk=ys.len\(\);letnb=k/W;foriin0\.\.nb\{"
        inner=r"forjin0\.\.(?:\(W/2\)|W)\{"
    else:
        outer=r"staticconstintqk=W;assert\(k%qk==0\);constintnb=k/qk;for\(inti=0;i<nb;i\+\+\)\{"
        inner=r"for\(intj=0;j<(?:qk/2|qk);\+\+j\)\{"
    m=re.fullmatch(outer+r"([^{}]*)("+inner+r")([^{}]*)\}\}", text)
    require(m, "outer/inner loop or statement outside counted-index family")
    pre, loop, stmts = m.groups()
    trips=width//2 if "/2" in loop else width
    scales={}
    meta=False
    declared_meta=False
    field = "xs" if rust else "x"
    for line in pre.split(";"):
        if not line: continue
        pat=(r"let(\w+)="+field+r"\[i\]\.(\w+)\.to_f32\(\)" if rust else
             r"constfloat(\w+)=GGML_FP16_TO_FP32\(x\[i\]\.(\w+)\)")
        s=re.fullmatch(pat,line)
        if s:
            require(s[1] not in scales,"redefined scale")
            scales[s[1]]=s[2]
        elif not rust and line=="uint32_tqh":
            declared_meta=True
        elif line==("letqh:u32=LittleEndian::read_u32(&xs[i].qh)" if rust else
                    "memcpy(&qh,x[i].qh,sizeof(qh))"):
            require(rust or declared_meta,"missing C metadata declaration")
            meta=True
        else:
            raise Unsupported("unsupported block-local operation")
    # Corresponding field values are the input contract. Require signedness and
    # array lengths from both declarations before specializing a payload read.
    if rust:
        decl=body(rsrc,"pub struct "+block+" {")
        typ=re.search(r"qs: \[([ui]8); "+key+r"( / 2)?\]",decl)
        require(all(re.search(r"\b"+f+r": f16,",decl) for f in scales.values()),"scale layout")
        require(not meta or "qh: [u8; 4]" in decl,"metadata layout")
    else:
        typename=name.removeprefix("dequantize_row_")
        decl=header[:header.index("} block_"+typename+";")].rsplit("typedef struct {",1)[1]
        typ=re.search(r"\b(u?int8_t)\s+qs\["+key+r"(\s*/\s*2)?\]",decl)
        require(all(re.search(r"ggml_half\s+"+f+r";",decl) for f in scales.values()),"scale layout")
        require(not meta or "qh[4]" in decl,"metadata layout")
    require(typ and trips==(width//2 if typ[2] else width), "payload read bound")
    signed=typ[1] in ("int8_t","i8")
    names={"byte","j"} | ({"qh"} if meta else set())
    locals_code=[]
    stores=[]
    for line in stmts.split(";"):
        if not line: continue
        line=line.replace(field+"[i].qs[j]","byte")
        store=re.fullmatch((r"ys" if rust else "y")+r"\[([^\]]+)\]=(.+)",line)
        if store:
            index=store[1].replace("qk","W")
            # Accepted float form is exactly (integer as f32)*scale [+bias].
            pattern=(r"(?:\((\w+)asf32\)|(\w+)asf32)\*(\w+)(?:\+(\w+))?"
                     if rust else r"(\w+)\*(\w+)(?:\+(\w+))?")
            fp=re.fullmatch(pattern,store[2])
            require(fp,"unsupported float operation graph")
            if rust: a,b,factor,bias=fp.groups(); value=a or b
            else: value,factor,bias=fp.groups()
            require(factor in scales and (not bias or bias in scales),"unknown scale")
            require(value in names,"unknown integer result")
            code="\n".join(locals_code)
            tail=f"({value}) as i64" if rust else f"return (int64_t)({value});"
            stores.append(Store(index,scales[factor],scales.get(bias,""),code+"\n"+tail))
            continue
        # Copy complete integer-only initializers. Only names already bound in
        # the generated scalar scope are permitted; no access to the parent row.
        if rust:
            a=re.fullmatch(r"let(\w+)=(.+)",line)
            require(a,"unsupported Rust statement")
            var,expr=a.groups()
            expr=re.sub(r"as(u8|i16|i32)\b",r" as \1 ",expr)
            prefix="let "
        else:
            a=re.fullmatch(r"const(uint8_t|int32_t|int)(\w+)=(.+)",line)
            require(a,"unsupported C statement")
            typname,var,expr=a.groups()
            prefix=typname+" "
        require(re.fullmatch(r"[\w\s()&|+<>\-]+",expr) and "++" not in expr and "--" not in expr,
                "unsupported integer expression or payload address")
        # No function calls, side effects, or dynamic shifts beyond the exact
        # recognized source elementary operations. Compilers type-check locals.
        require(not re.search(r"\w\s*\(",expr),"integer function call")
        identifiers=set(re.findall(r"(?<![\w])(?:[A-Za-z_]\w*)",expr))
        require(identifiers <= names | ({"as","u8","i16","i32"} if rust else set()),
                "unknown integer operand")
        require(var not in names and var not in scales, "integer shadowing")
        names.add(var)
        locals_code.append(f"{prefix}{var} = {expr};")
    require(stores, "no output assignments")
    return Kernel(width,trips,stores,signed,meta)


def layout(kernel):
    lanes={}
    for store in kernel.stores:
        for j in range(kernel.trips):
            dest=address(store.addr,kernel.width,j)
            require(0<=dest<kernel.width and dest not in lanes,"outside or repeated output lane")
            lanes[dest]=(store,j)
    require(len(lanes)==kernel.width,"missing output lane")
    # Both front ends consumed the entire outer loop. Its count is k/width or
    # len/width, i starts at zero and advances by one with no loop-carried local.
    i,n,t=z3.Ints("block count lane")
    w=kernel.width
    s=z3.Solver()
    s.add(n>=0,n*w<=2**31,i>=0,i<n,t>=0,t<w,
          z3.Or(i*w+t>=2**31,i*w+t>=n*w,(i*w+t)/w!=i,(i*w+t)%w!=t))
    require(s.check()==z3.unsat,"row index arithmetic")
    return lanes
