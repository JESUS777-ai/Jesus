"""Safe arithmetic, local to this process. No names, imports, or function calls."""
from __future__ import annotations

import ast
import math
import operator

_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _eval(node: ast.AST) -> float | int:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("exponent magnitude is limited to 100")
        result = _BINARY[type(node.op)](left, right)
    elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        result = _UNARY[type(node.op)](_eval(node.operand))
    else:
        raise ValueError("only numeric constants and basic arithmetic are allowed")
    if not math.isfinite(float(result)) or abs(result) > 1e100:
        raise ValueError("calculation result is outside the supported range")
    return result


def calculate(expression: str) -> dict:
    if not expression or len(expression) > 200:
        raise ValueError("expression must be 1-200 characters")
    try:
        tree = ast.parse(expression, mode="eval")
        result = _eval(tree)
    except (SyntaxError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError("invalid arithmetic expression") from exc
    return {"expression": expression, "result": result}
