"""Discharge straight-line row prologues under the shared 64-bit shape contract."""
import re

import z3

from lift import require
from split_rows import IDENT, lower_split


def discharge(check):
    n = z3.Int("row_blocks")
    length = n * 32
    word_max = 2**64 - 1
    exprs = {
        "Some(ys.len()), xs.len().checked_mul(Self::BLCK_SIZE)":
            z3.And(n*32 <= word_max, length == n*32),
        "ys.len(), xs.len() * Self::BLCK_SIZE":
            z3.And(n*32 <= word_max, length == n*32),
        "ys.len() % Self::BLCK_SIZE, 0": length % 32 == 0,
        "ys.len() / Self::BLCK_SIZE, xs.len()": length / 32 == n,
    }
    require(check in exprs, "unmodeled row assertion")
    solver = z3.Solver()
    solver.add(n >= 0, n <= 2**26, z3.Not(exprs[check]))
    require(solver.check() == z3.unsat, "row assertion not entailed")


def normalize_contract(source, fmt, method):
    signature = "fn to_float(xs: &[Self], ys: &mut [f32]) {"
    text = " ".join(method.split())
    require(text.startswith(signature+" "), "unexpected signature")
    prologue,sep,rest = text[len(signature)+1:].partition("for (")
    require(sep, "expected iterator")
    alias = None
    half = None
    for stmt in prologue.split(";"):
        stmt = stmt.strip()
        if not stmt: continue
        if alias:
            stmt = re.sub(r"\b"+alias+r"\b","Self::BLCK_SIZE",stmt)
        m = re.fullmatch(rf"let ({IDENT}) = Self::BLCK_SIZE",stmt)
        if m:
            require(alias is None and m[1] not in {"xs","ys",half}, "ambiguous width alias")
            alias = m[1]
            continue
        m = re.fullmatch(rf"let ({IDENT}) = Self::BLCK_SIZE / 2",stmt)
        if m:
            require(half is None and m[1] not in {"xs","ys",alias}, "ambiguous half alias")
            half = m[1]
            continue
        m = re.fullmatch(r"assert_eq!\((.*)\)",stmt)
        require(m, "unrecognized row precondition")
        discharge(m[1])
    rest = sep+rest
    if alias:
        # Replace only chunk width arguments. Reject any other use or shadowing.
        rest = rest.replace("chunks_exact_mut("+alias+")","chunks_exact_mut(Self::BLCK_SIZE)")
        require(not re.search(r"\b"+alias+r"\b",rest),"width alias outside chunk width")
    prologue = f" let {half} = Self::BLCK_SIZE / 2;" if half else ""
    text = signature+prologue+" "+rest
    if ".split_at_mut(" in text:
        # Move the disjoint output borrow after independent reads of the immutable input.
        # Only the following exact single-assignment reads may be crossed.
        pat = rf"(let \(({IDENT}), ({IDENT})\) = ({IDENT})\.split_at_mut\([^();]+\); )"
        split = re.search(pat,text)
        require(split, "unrecognized split")
        tail = text[split.end():]
        reads = re.match(r"((?:let \w+ = (?:\w+\.\w+\.to_f32\(\)|u32::from_le_bytes\(\w+\.qh\)); )*)",tail)[0]
        require(not any(re.search(r"\b"+v+r"\b",reads) for v in split.groups()[1:]),
                "read depends on output borrow")
        # lower_split requires a nonempty, validated input-read preamble.
        text = text[:split.start()]+reads+split[0]+tail[len(reads):]
        return lower_split(source,fmt,text)
    # Permit f32::from applied to a nibble expression in a named FP temporary.
    inner=re.search(rf"for \(({IDENT}), &({IDENT})\) in {IDENT}\.qs\.iter\(\)\.enumerate\(\)",text)
    if inner:
        q=inner[2]
        def bind(m):
            var,expr,scale=m.groups()
            name="row_integer_"+var
            require(not re.search(r"\b"+name+r"\b",text),"temporary name collision")
            return f"let {name} = {expr}; let {var} = f32::from({name}) * {scale};"
        text=re.sub(rf"let ({IDENT}) = f32::from\(({q} (?:&|>>) (?:0[xX][a-fA-F0-9]+|[0-9]+))\) \* ({IDENT});",bind,text)
    return text
