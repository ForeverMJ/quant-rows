"""Resolve a pinned block width in row assertions, splits and output indices."""
import re

from lift import body, require
from split_rows import IDENT


def normalize_width(source, fmt, method):
    key = "QK" + fmt[1:].upper()
    block = "Block" + fmt.upper()
    impl = body(source, "impl GgmlType for " + block + " {")
    require(re.search(rf"^pub const {key}: usize = 32;$", source, re.M)
            and f"const BLCK_SIZE: usize = {key};" in impl, "unverified width")
    signature = "fn to_float(xs: &[Self], ys: &mut [f32]) { "
    text = " ".join(method.split())
    require(text.startswith(signature), "unexpected method signature")
    before, sep, loops = text[len(signature):].partition("for (")
    require(sep, "expected row iterator")
    alias = re.match(rf"let ({IDENT}) = Self::BLCK_SIZE; ", before)
    name = alias[1] if alias else key
    if alias:
        require(name not in {"xs", "ys", key, "Self"}, "ambiguous width binding")
        before = before[alias.end():]
    symbol = rf"\b{name}\b"
    # Only replace entire operands in the supported productions. Any additional
    # occurrence (including a shadowing binding) prevents lowering.
    before = re.sub(rf"(xs\.len\(\) \* |ys\.len\(\) [%/] ){symbol}(?=[,)])",
                    r"\g<1>Self::BLCK_SIZE", before)
    loops = loops.replace(f".chunks_exact_mut({name})", ".chunks_exact_mut(Self::BLCK_SIZE)")
    loops = loops.replace(f".split_at_mut({name} / 2)", ".split_at_mut(Self::BLCK_SIZE / 2)")
    half = "verified_half_width"
    require(not re.search(rf"\b{half}\b", text), "half-width name collision")
    loops, count = re.subn(rf"(\b{IDENT}\[{IDENT} \+ ){symbol} / 2\](?= = )",
                           rf"\g<1>{half}]", loops)
    require(not re.search(symbol, before + loops), "unresolved or shadowed width")
    if count:
        before += f"let {half} = Self::BLCK_SIZE / 2; "
    result = signature + before + sep + loops
    require(result != text, "no width use normalized")
    return result
