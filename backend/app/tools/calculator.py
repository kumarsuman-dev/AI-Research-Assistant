import ast
import math
import operator
from typing import Any

from langchain_core.tools import tool

_BINARY_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_SAFE_FUNCS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "pow": pow,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "ceil": math.ceil,
    "floor": math.floor,
}

_SAFE_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}


def _eval_node(node: ast.AST) -> float | int:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name) and node.id in _SAFE_CONSTS:
        return _SAFE_CONSTS[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("Exponent too large.")
        return _BINARY_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        func_name = node.func.id
        if func_name not in _SAFE_FUNCS:
            raise ValueError(f"Unsupported function: {func_name}")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported.")
        args = [_eval_node(arg) for arg in node.args]
        return _SAFE_FUNCS[func_name](*args)
    raise ValueError(f"Unsafe or unsupported expression element: {type(node).__name__}")


def evaluate_math_expression(expression: str) -> str:
    """Safely evaluate a mathematical expression using Python AST."""
    cleaned = expression.strip().replace("^", "**")
    if not cleaned:
        raise ValueError("Expression cannot be empty.")
    if len(cleaned) > 300:
        raise ValueError("Expression exceeds maximum length of 300 characters.")

    tree = ast.parse(cleaned, mode="eval")
    result = _eval_node(tree)
    if isinstance(result, float) and result.is_integer():
        return str(int(result))
    if isinstance(result, float):
        return f"{result:.6g}"
    return str(result)


@tool
def calculator(expression: str) -> str:
    """Evaluate a mathematical expression accurately (e.g., '(125 * 0.75) + sqrt(144)')."""
    result = evaluate_math_expression(expression)
    return f"Result of `{expression}` = {result}"
