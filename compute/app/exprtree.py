"""층 사이 식 트리(`schema/expr.schema.json`)와 SymPy 식의 변환.

노드는 `{"op": …, "args": [...]}` 꼴이다. 합·곱·적분은 넣지 않으므로 닫은 뒤(`_close_sums`·
`_close_integrals`) 넘기고, 계승은 `factorial_to_gamma`로 감마 함수로 바꾼 뒤 넘긴다.
스키마 밖의 노드가 있으면 `ValueError`.
"""

import sympy as sp
from mpmath import libmp

# engine.BETA와 같은 기호(이름과 가정이 같으면 SymPy에서 같은 기호다).
BETA = sp.Symbol("beta", positive=True)

UNARY = {
    sp.exp: "exp",
    sp.log: "log",
    sp.sinh: "sinh",
    sp.cosh: "cosh",
    sp.tanh: "tanh",
    sp.loggamma: "loggamma",
    sp.gamma: "gamma",
}
UNARY_FUNCS = {name: func for func, name in UNARY.items()}
POLYGAMMA = {0: "digamma", 1: "trigamma"}
POLYGAMMA_ORDERS = {name: order for order, name in POLYGAMMA.items()}
CONSTS = {sp.pi: "pi", sp.E: "e"}
CONST_VALUES = {name: value for value, name in CONSTS.items()}


def factorial_to_gamma(expr: sp.Expr) -> sp.Expr:
    """계승을 감마 함수로 바꾼다(ln N! → ln Γ(N+1), N! → Γ(N+1)). 식 트리에는 계승이 없다."""
    expr = expr.replace(
        lambda e: isinstance(e, sp.log) and isinstance(e.args[0], sp.factorial),
        lambda e: sp.loggamma(e.args[0].args[0] + 1),
    )
    return expr.replace(lambda e: isinstance(e, sp.factorial), lambda e: sp.gamma(e.args[0] + 1))


def to_tree(expr: sp.Basic) -> dict:
    if isinstance(expr, sp.Rational):
        return {"op": "num", "p": str(expr.p), "q": str(expr.q)}
    if isinstance(expr, sp.Float):
        prec = expr._prec
        return {
            "op": "float",
            "v": libmp.to_str(expr._mpf_, libmp.repr_dps(prec)),
            "dps": libmp.prec_to_dps(prec),
        }
    if expr in CONSTS:
        return {"op": "const", "name": CONSTS[expr]}
    if isinstance(expr, sp.Symbol):
        return {"op": "sym", "name": expr.name}
    if isinstance(expr, sp.Add):
        return {"op": "add", "args": [to_tree(a) for a in expr.args]}
    if isinstance(expr, sp.Mul):
        return {"op": "mul", "args": [to_tree(a) for a in expr.args]}
    if isinstance(expr, sp.Pow):
        return {"op": "pow", "args": [to_tree(a) for a in expr.args]}
    if expr.func in UNARY and len(expr.args) == 1:
        return {"op": UNARY[expr.func], "args": [to_tree(expr.args[0])]}
    if expr.func == sp.polygamma and expr.args[0] in POLYGAMMA:
        return {"op": POLYGAMMA[expr.args[0]], "args": [to_tree(expr.args[1])]}
    raise ValueError(f"식 트리에 넣을 수 없는 노드: {type(expr).__name__}")


def from_tree(tree: dict) -> sp.Expr:
    op = tree.get("op")
    if op == "num":
        return sp.Rational(int(tree["p"]), int(tree["q"]))
    if op == "float":
        return sp.Float(tree["v"], tree.get("dps", 15))
    if op == "const":
        return CONST_VALUES[tree["name"]]
    if op == "sym":
        return BETA if tree["name"] == "beta" else sp.Symbol(tree["name"])
    args = [from_tree(a) for a in tree.get("args", [])]
    if op == "add" and len(args) >= 2:
        return sp.Add(*args, evaluate=False)
    if op == "mul" and len(args) >= 2:
        return sp.Mul(*args, evaluate=False)
    if op == "pow" and len(args) == 2:
        return sp.Pow(*args, evaluate=False)
    if op in UNARY_FUNCS and len(args) == 1:
        return UNARY_FUNCS[op](args[0], evaluate=False)
    if op in POLYGAMMA_ORDERS and len(args) == 1:
        return sp.polygamma(POLYGAMMA_ORDERS[op], args[0], evaluate=False)
    raise ValueError(f"알 수 없는 식 트리 노드: {op}")
