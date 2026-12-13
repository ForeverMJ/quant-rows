"""Lower two standard slice-iterator patterns to the frozen counted-loop IR."""
import re
from lift import body, require


def normalize(source, block, method):
    # Only operate on this explicit method grammar. No macro expansion or unsafe Rust.
    m=re.fullmatch(r"\s*fn to_float\(xs: &\[Self\], ys: &mut \[f32\]\)\s*\{(.*)\}\s*",method,re.S)
    require(m,"iterator method signature")
    text=" ".join(m[1].split())
    key=re.search(r"const BLCK_SIZE: usize = (\w+);",body(source,"impl GgmlType for "+block+" {"))[1]
    dtype=re.search(r"qs: \[([ui]8); "+key+r"( / 2)?\]",body(source,"pub struct "+block+" {"))
    require(dtype,"unknown iterator field length")
    short=bool(dtype[2])
    # The only erasable runtime assertion is entailed by the exact-length precondition.
    text=text.removeprefix("assert_eq!(ys.len(), xs.len() * Self::BLCK_SIZE); ")
    half=re.match(r"let (\w+) = Self::BLCK_SIZE / 2; ",text)
    if half: text=text[half.end():]
    outer=re.fullmatch(r"for \((\w+), (\w+)\) in xs\.iter\(\)\.zip\(ys\.chunks_exact_mut\(Self::BLCK_SIZE\)\) \{ (.*?) (for .*?) \}",text)
    require(outer,"unrecognized block iterator")
    x,y,preamble,inner=outer.groups()
    pre=[]
    for line in preamble.split("; "):
        line=line.removesuffix(";")
        m=re.fullmatch(r"let (\w+) = "+x+r"\.(\w+)\.to_f32\(\)",line)
        if m:
            pre.append(f"let {m[1]} = xs[i].{m[2]}.to_f32();")
        else:
            require(line==f"let qh = u32::from_le_bytes({x}.qh)","unknown per-block operation")
            pre.append("let qh: u32 = LittleEndian::read_u32(&xs[i].qh);")
    enum=re.fullmatch(r"for \((\w+), &(\w+)\) in "+x+r"\.qs\.iter\(\)\.enumerate\(\) \{ (.*) \}",inner)
    zipped=re.fullmatch(r"for \(&(\w+), (\w+)\) in "+x+r"\.qs\.iter\(\)\.zip\("+y+r"\.iter_mut\(\)\) \{ (.*) \}",inner)
    require(enum or (zipped and not short),"unrecognized lane iterator or unequal zip lengths")
    j,q,inner=(enum.groups() if enum else ("j",zipped[1],zipped[3]))
    dst=zipped[2] if zipped else None
    require(len({x,y,q,j})==4,"ambiguous loop bindings")
    out=[]
    products={}
    def payload(expr):
        return re.sub(r"\b"+q+r"\b",f"xs[i].qs[{j}]",expr)
    for line in inner.split("; "):
        line=line.removesuffix(";")
        if line.startswith("let "):
            m=re.fullmatch(r"let (\w+) = (.*)",line)
            require(m,"unsupported local")
            var,rhs=m.groups()
            fp=re.fullmatch(r"f32::from\((\w+)\) \* (\w+)",rhs)
            if fp:
                require(var not in products,"float temp redefinition")
                products[var]=f"({fp[1]} as f32) * {fp[2]}"
                continue
            # Widen an integral value before subtraction. Rust type-checks the
            # original From; for supported <=32-bit inputs this conversion is exact.
            widened=re.fullmatch(r"i32::from\((.*)\) - (\d+)",rhs)
            if widened: rhs=f"(({widened[1]}) as i32) - {widened[2]}"
            out.append(f"let {var} = {payload(rhs)};")
            continue
        m=re.fullmatch(r"(.+?) = (.+)",line)
        require(m,"unsupported iterator statement")
        lhs,rhs=m.groups()
        if dst and lhs=="*"+dst: idx=j
        else:
            m=re.fullmatch(y+r"\[(.+)\]",lhs)
            require(m and enum,"unrecognized store")
            idx=m[1]
            if half: idx=re.sub(r"\b"+half[1]+r"\b",key+" / 2",idx)
        for temp,expr in products.items():
            rhs=re.sub(r"^"+temp+r"(?= \+ |$)",expr,rhs)
        rhs=payload(rhs)
        # The frozen backend accepts a scalar identifier as float operand.
        # Preserve the per-lane load as a named integral local.
        if f"xs[i].qs[{j}]" in rhs:
            out.append(f"let lane_value = xs[i].qs[{j}];")
            rhs=rhs.replace(f"xs[i].qs[{j}]","lane_value")
        out.append(f"ys[i * {key} + {idx}] = {rhs};")
    text=("fn to_float(xs: &[Self], ys: &mut [f32]) { let k=ys.len(); let nb=k/"+key+
          "; for i in 0..nb { "+" ".join(pre)+" for "+j+" in 0.."+
          ("("+key+" / 2)" if short else key)+" { "+" ".join(out)+" } } }")
    return text
