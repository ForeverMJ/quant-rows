"""Lower single-use integral-to-f32 temporaries without moving any FP operation."""
import re

from lift import require, Unsupported
from split_trial import assess

IDENT = r"[A-Za-z_][A-Za-z_0-9]*"
# Require a bitwise expression (integer type) or an explicitly named integer
# value whose type is checked in the downstream compiled integer projection.
BIND = re.compile(rf"\blet\s+({IDENT})(?:\s*:\s*f32)?\s*=\s*f32::from\(([^;{{}}]+)\)\s*;")
INTEGER = re.compile(r"[A-Za-z_0-9\s()&|<>]+")
STORE = re.compile(rf"(\b{IDENT}\[[^;{{}}\]]+\]\s*=\s*)([^;{{}}]+);")


def lower(method):
    matches = list(BIND.finditer(method))
    require(matches, "no supported f32::from temporary")
    edits = []
    for binding in matches:
        var, expr = binding.groups()
        require(INTEGER.fullmatch(expr) and not re.search(r"\w\s*\(",expr),
                "unsupported integer initializer")
        uses = list(re.finditer(rf"\b{var}\b",method))
        require(len(uses)==2 and uses[0].start()==binding.start(1)
                and uses[1].start()>=binding.end(), "floating temporary must have one definition and one use")
        store = next((s for s in STORE.finditer(method,binding.end())
                      if s.start(2)<=uses[1].start()<s.end(2)),None)
        require(store is not None, "temporary must feed an output store")
        # Only erase grouping around the exact product. No reassociation or FMA.
        product = rf"{var}\s*\*\s*({IDENT})"
        rhs = re.fullmatch(rf"(?:\(\s*{product}\s*\)|{product})(?:\s*\+\s*({IDENT}))?\s*",store[2])
        require(rhs, "unsupported product or bias expression")
        tmp = "input_for_"+var
        require(not re.search(rf"\b{tmp}\b",method), "temporary capture")
        scale = rhs[1] or rhs[2]
        bias = " + "+rhs[3] if rhs[3] else ""
        edits.append((binding.start(),binding.end(),f"let {tmp} = {expr.strip()};"))
        edits.append((store.start(2),store.end(2),f"({tmp} as f32) * {scale}{bias}"))
    for start,end,replacement in sorted(edits,reverse=True):
        method = method[:start]+replacement+method[end:]
    return method


def verdict(c,h,r,fmt,method,work):
    _,previous=assess(c,h,r,fmt,method,work)
    if previous["status"]!="unsupported":
        return dict(route="previous",**previous)
    try:
        translated=lower(method)
        _,result=assess(c,h,r,fmt,translated,work)
        return dict(route="fp_local",**result)
    except Unsupported as err:
        return dict(route="fp_local",status="unsupported",reason=str(err))
