"""Inline single-use immutable f32 products in a straight-line output block."""
import re

from fp_locals import BIND, IDENT, lower
from lift import require


PRODUCT = re.compile(rf"let\s+({IDENT})(?:\s*:\s*f32)?\s*=\s*({IDENT})\s*\*\s*({IDENT})")
STORE = re.compile(rf"({IDENT}\s*\[\s*{IDENT}(?:\s*\+\s*{IDENT})?\s*\])\s*=\s*({IDENT})\s*\+\s*({IDENT})")


def lower_products(method):
    conversions = list(BIND.finditer(method))
    require(conversions, "expected f32 conversions")
    start = conversions[-1].end()
    end = method.find("}", start)
    require(end >= start, "expected end of loop")
    statements = method[start:end].split(";")
    require(not statements.pop().strip(), "expected complete statements")
    floats = {item[1] for item in conversions}
    products = {}
    stores = []
    for statement in statements:
        product = PRODUCT.fullmatch(statement.strip())
        if product and not stores:
            name, value, scale = product.groups()
            require(value in floats and len(re.findall(rf"\b{name}\b", method)) == 2
                    and name not in products, "expected a fresh single-use product")
            products[name] = (value, scale)
            continue
        store = STORE.fullmatch(statement.strip())
        require(store and store[2] in products, "expected a store of a product plus bias")
        dest, name, bias = store.groups()
        value, scale = products.pop(name)
        stores.append(f"{dest} = ({value} * {scale}) + {bias};")
    require(stores and not products, "each product must reach one store")
    return lower(method[:start] + "\n" + "\n".join(stores) + "\n" + method[end:])
