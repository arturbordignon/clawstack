"""Arithmetic evaluated over a restricted AST. No ``eval``, no names beyond a fixed set."""

import ast
import math
import operator
from collections.abc import Callable
from typing import Annotated

from pydantic import BaseModel, Field

from clawstack.tools.base import NoConfig, Tool, ToolContext, ToolError

_MAX_EXPONENT = 1000
_MAX_MAGNITUDE = 1e300

_BINARY: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_FUNCTIONS: dict[str, Callable[..., float]] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "floor": math.floor,
    "ceil": math.ceil,
}
_CONSTANTS = {"pi": math.pi, "e": math.e}


def evaluate(expression: str) -> float:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ToolError(f"Invalid expression: {exc.msg}") from exc
    try:
        result = _eval(tree.body)
    except (ArithmeticError, ValueError, TypeError) as exc:
        raise ToolError(f"Cannot evaluate: {exc}") from exc
    if isinstance(result, float) and (math.isnan(result) or abs(result) > _MAX_MAGNITUDE):
        raise ToolError("Result is out of range")
    return result


def _eval(node: ast.expr) -> float:
    if isinstance(node, ast.Constant):
        value = node.value
        # bool is a subclass of int; reject it along with strings and other literals.
        if isinstance(value, int | float) and not isinstance(value, bool):
            return value
        raise ToolError("Only numeric literals are allowed")
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > _MAX_EXPONENT:
            raise ToolError(f"Exponent larger than {_MAX_EXPONENT} is not allowed")
        result = _BINARY[type(node.op)](left, right)
        if abs(result) > _MAX_MAGNITUDE:
            raise ToolError("Result is out of range")
        return result
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTANTS:
        return _CONSTANTS[node.id]
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
        and len(node.args) <= 10
    ):
        return _FUNCTIONS[node.func.id](*(_eval(arg) for arg in node.args))
    raise ToolError(f"Unsupported syntax: {ast.dump(node)[:80]}")


class CalculatorInput(BaseModel):
    expression: Annotated[str, Field(min_length=1, max_length=500)]
    """Arithmetic such as ``(2 + 3) * sqrt(16)``."""


class CalculatorOutput(BaseModel):
    result: float | int


class Calculator(Tool[CalculatorInput, CalculatorOutput, NoConfig]):
    name = "calculator"
    description = (
        "Evaluate an arithmetic expression. Supports + - * / // % **, parentheses, "
        "the constants pi and e, and abs, round, min, max, sqrt, log, log10, exp, "
        "sin, cos, tan, floor and ceil."
    )
    input_model = CalculatorInput
    output_model = CalculatorOutput
    config_model = NoConfig
    timeout_seconds = 5.0

    async def run(
        self, arguments: CalculatorInput, config: NoConfig, context: ToolContext
    ) -> CalculatorOutput:
        return CalculatorOutput(result=evaluate(arguments.expression))
