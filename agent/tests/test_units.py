import pytest

from ollama_mech_agent.units import convert, normalize_unit


@pytest.mark.parametrize(
    ("value", "source", "target", "expected"),
    [
        (1, "mm", "m", 0.001),
        (1, "in", "mm", 25.4),
        (1, "kgf", "N", 9.80665),
        (1, "MPa", "bar", 10.0),
        (1, "psi", "kPa", 6.894757293168),
        (1, "N.mm", "N.m", 0.001),
        (1, "kgf.cm", "N.m", 0.0980665),
        (1, "lbf.in", "N.mm", 112.98482902762),
        (1, "in3", "cm3", 16.387064),
        (1, "hp", "W", 745.6998715823),
        (100, "C", "F", 212),
        (0, "C", "K", 273.15),
        (32, "F", "C", 0),
    ],
)
def test_conversions(value, source, target, expected):
    result = convert(value, source, target)
    assert result["ok"] is True
    assert result["value"] == pytest.approx(expected)


def test_category_mismatch_is_rejected():
    with pytest.raises(ValueError):
        convert(1, "N.m", "J")


def test_unknown_unit_is_rejected():
    with pytest.raises(ValueError):
        convert(1, "furlong", "m")


def test_normalization():
    assert normalize_unit("N·m") == "n.m"
    assert normalize_unit("kgf/cm²") == "kgf/cm2"
    assert normalize_unit("µm") == "um"
    assert normalize_unit("°C") == "c"
