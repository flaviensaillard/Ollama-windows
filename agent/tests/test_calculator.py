import math

import pytest

from ollama_mech_agent.calculator import evaluate_expression


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 3 * 4", 14),
        ("(2 + 3) * 4", 20),
        ("2 ** 10", 1024),
        ("2^3", 8),
        ("2×3", 6),
        ("12÷4", 3),
        ("sqrt(16)", 4),
        ("sqrt(16) + sin(pi/2)", 5),
        ("atan2(1, 1)", math.pi / 4),
        ("1e3 + 1", 1001),
    ],
)
def test_valid_expressions(expression, expected):
    assert evaluate_expression(expression) == pytest.approx(expected)


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('echo pwned')",
        "open('/etc/passwd').read()",
        "2 ** 2000",
        "1 / 0",
        "sqrt(-1)",
        "log(-1)",
        "unknown_name",
        "",
        "2 +",
    ],
)
def test_invalid_or_unsafe_expressions(expression):
    with pytest.raises(ValueError):
        evaluate_expression(expression)


def test_attribute_access_is_rejected():
    with pytest.raises(ValueError):
        evaluate_expression("(1).__class__")


def test_function_arity_is_checked():
    with pytest.raises(ValueError):
        evaluate_expression("sqrt()")
