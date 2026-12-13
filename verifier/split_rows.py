"""Resolve two disjoint mutable output slices inside a single Rust row iterator."""
import re
from pathlib import Path

from lift import Unsupported, body, require
from score_iterators import score

IDENT = r"[A-Za-z_][A-Za-z_0-9]*"


def lower_split(source, fmt, method):
    key = "QK" + fmt[1:].upper()
    block = "Block" + fmt.upper()
    decl = body(source, "pub struct " + block + " {")
    require(re.search(r"qs: \[u8; " + key + r" / 2\]", decl), "requires half-width u8 payload")
    require(re.search(r"const BLCK_SIZE: usize = " + key + ";",
                      body(source, "impl GgmlType for " + block + " {")), "unknown block width")
    text = " ".join(method.split())
    outer = re.search(rf"for \(({IDENT}), ({IDENT})\) in xs\.iter\(\)\.zip\(ys\.chunks_exact_mut\(Self::BLCK_SIZE\)\) \{{ ", text)
    require(outer, "expected exact-width output chunks")
    src, row = outer.groups()
    split = re.search(rf"let \(({IDENT}), ({IDENT})\) = {row}\.split_at_mut\(([^();]+)\); ", text)
    require(split and text.count(".split_at_mut(") == 1 and split.start() > outer.end(),
            "expected one row split")
    lo, hi, pivot = split.groups()
    require(len({lo, hi, src, row}) == 4, "shadowed slice binding")
    if pivot not in {key+" / 2", "Self::BLCK_SIZE / 2"}:
        require(re.fullmatch(IDENT, pivot) and
                text[:outer.start()].count("let "+pivot+" = Self::BLCK_SIZE / 2;") == 1 and
                len(re.findall(r"\blet "+pivot+r"\b",text)) == 1, "unproved split position")
    after = text[split.end():]
    inner = re.match(rf"for \(({IDENT}), &({IDENT})\) in {src}\.qs\.iter\(\)\.enumerate\(\) \{{ ", after)
    require(inner, "expected enumerated payload after split")
    j, q = inner.groups()
    require(len({lo,hi,src,row,j,q})==6, "shadowed loop binding")
    # Require exactly one direct store per half and no other references to either slice.
    # For a row of W and 0 <= j < W/2, indexing its suffix is indexing row[W/2+j].
    for name, index in [(lo,j),(hi,j+" + "+key+" / 2")]:
        pat = rf"\b{name}\[{j}\] = "
        require(len(re.findall(pat,after))==1 and len(re.findall(rf"\b{name}\b",after))==1,
                "unsupported use of split slice")
        after = re.sub(pat, row+"["+index+"] = ",after)
    # f32::from on an extracted u8 is exact. Bind the integer expression before
    # passing it to the archived iterator parser, which expects a named FP operand.
    def bind(m):
        var, expr, scale = m.groups()
        tmp = "split_integer_"+var
        require(not re.search(rf"\b{tmp}\b",text), "temporary name collision")
        return f"let {tmp} = {expr}; let {var} = f32::from({tmp}) * {scale};"
    after = re.sub(rf"let ({IDENT}) = f32::from\(({q} (?:&|>>) (?:0[xX][a-fA-F0-9]+|[0-9]+))\) \* ({IDENT});", bind, after)
    return text[:split.start()]+after


def split_score(c, h, rs, fmt, method, work):
    try:
        lowered = lower_split(rs,fmt,method)
    except Unsupported as err:
        return dict(status="unsupported",reason=str(err))
    return score(c,h,rs,fmt,lowered,work)
