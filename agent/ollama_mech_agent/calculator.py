"""Évaluation d'expressions arithmétiques sûres.

Le module n'utilise ni ``eval`` ni d'importation dynamique. Une petite
interprétation AST autorise uniquement les opérations et fonctions
nécessaires aux calculs d'ingénierie.
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Callable

MAX_EXPRESSION_LENGTH = 500
MAX_EXPONENT = 1000

_BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPERATORS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_FUNCTIONS: dict[str, tuple[Callable[..., float], int]] = {
    "abs": (abs, 1),
    "acos": (math.acos, 1),
    "asin": (math.asin, 1),
    "atan": (math.atan, 1),
    "atan2": (math.atan2, 2),
    "ceil": (math.ceil, 1),
    "cos": (math.cos, 1),
    "cosh": (math.cosh, 1),
    "exp": (math.exp, 1),
    "floor": (math.floor, 1),
    "log": (math.log, 1),
    "log10": (math.log10, 1),
    "sin": (math.sin, 1),
    "sinh": (math.sinh, 1),
    "sqrt": (math.sqrt, 1),
    "tan": (math.tan, 1),
    "tanh": (math.tanh, 1),
}

_CONSTANTS = {"pi": math.pi, "e": math.e}

# Signes fréquemment tapés à la main ; on les normalise avant analyse.
_TRANSLATION = str.maketrans(
    {
        "\u00d7": "*",  # ×
        "\u00f7": "/",  # ÷
        "\u2212": "-",  # −
        "\u2013": "-",  # –
        "\u2014": "-",  # —
        "\u03c0": "pi",
        "\u221a": "sqrt",
        "^": "**",
    }
)


def normalize_expression(expression: str) -> str:
    """Retourne une forme ASCII simple de l'expression avant analyse."""

    return expression.translate(_TRANSLATION)


def _evaluate_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _evaluate_node(node.body)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("Seuls les nombres littéraux sont acceptés.")
        return float(node.value)

    if isinstance(node, ast.Name):
        if node.id in _CONSTANTS:
            return _CONSTANTS[node.id]
        raise ValueError(f"Nom inconnu : {node.id!r}.")

    if isinstance(node, ast.BinOp):
        operation = _BINARY_OPERATORS.get(type(node.op))
        if operation is None:
            raise ValueError("Opérateur non autorisé.")
        left = _evaluate_node(node.left)
        right = _evaluate_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > MAX_EXPONENT:
            raise ValueError(
                f"Exposant trop grand (maximum : {MAX_EXPONENT})."
            )
        return operation(left, right)

    if isinstance(node, ast.UnaryOp):
        operation = _UNARY_OPERATORS.get(type(node.op))
        if operation is None:
            raise ValueError("Opérateur unaire non autorisé.")
        return operation(_evaluate_node(node.operand))

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise ValueError("Appel non autorisé.")
        spec = _FUNCTIONS.get(node.func.id)
        if spec is None:
            raise ValueError(f"Fonction non autorisée : {node.func.id!r}.")
        if node.keywords:
            raise ValueError("Les arguments nommés ne sont pas pris en charge.")
        function, arity = spec
        if len(node.args) != arity:
            raise ValueError(
                f"{node.func.id} attend {arity} argument(s), "
                f"{len(node.args)} reçu(s)."
            )
        arguments = [_evaluate_node(argument) for argument in node.args]
        return function(*arguments)

    raise ValueError(f"Construction Python non autorisée : {type(node).__name__}.")


def evaluate_expression(expression: str) -> float:
    """Évalue une expression mathématique et renvoie un ``float``.

    Lève ``ValueError`` pour une expression invalide, incomplète ou non
    sécurisée. Les erreurs de division par zéro ou de débordement sont
    converties en ``ValueError`` avec une explication.
    """

    if not isinstance(expression, str):
        raise ValueError("L'expression doit être une chaîne de caractères.")
    expression = expression.strip()
    if not expression:
        raise ValueError("Expression vide.")
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise ValueError(
            f"Expression trop longue (maximum : {MAX_EXPRESSION_LENGTH} caractères)."
        )

    normalized = normalize_expression(expression)
    try:
        tree = ast.parse(normalized, mode="eval")
        result = _evaluate_node(tree)
    except SyntaxError as exc:
        raise ValueError(f"Expression syntaxiquement invalide : {exc.msg}.") from exc
    except ZeroDivisionError as exc:
        raise ValueError("Division par zéro.") from exc
    except OverflowError as exc:
        raise ValueError("Le résultat dépasse la plage des nombres flottants.") from exc
    except ValueError:
        raise
    except (TypeError, ArithmeticError) as exc:
        raise ValueError(f"Calcul impossible : {exc}") from exc

    if not math.isfinite(result):
        raise ValueError("Le résultat n'est pas un nombre fini.")
    return result


def format_number(value: float, *, significant: int = 10) -> str:
    """Formate un nombre pour un affichage humain, sans fausse précision."""

    if value == 0:
        return "0"
    if abs(value) >= 1e6 or abs(value) < 1e-4:
        return f"{value:.{significant}g}"
    return f"{value:.{significant}g}"
