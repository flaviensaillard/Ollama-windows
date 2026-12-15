"""Conversions d'unités d'ingénierie.

Le module regroupe les unités les plus courantes en dimensions homogènes.
Les conversions de température sont traitées séparément car elles font
intervenir un décalage et pas seulement un facteur.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, Tuple


@dataclass(frozen=True)
class _Unit:
    category: str
    factor: float
    offset: float = 0.0


# Facteurs vers l'unité de base de la catégorie (m, m², m³, kg, N, Pa,
# N·m, J, W, rad, K).
_UNITS: Dict[str, _Unit] = {}


def _add(unit: str, category: str, factor: float, offset: float = 0.0) -> None:
    _UNITS[unit] = _Unit(category, factor, offset)


# Longueur (base : m)
for _unit, _factor in {
    "mm": 1e-3,
    "cm": 1e-2,
    "m": 1.0,
    "um": 1e-6,
    "nm": 1e-9,
    "in": 0.0254,
    "ft": 0.3048,
    "mil": 0.001 * 0.0254,
}.items():
    _add(_unit, "length", _factor)

# Surface (base : m²)
for _unit, _factor in {
    "mm2": 1e-6,
    "cm2": 1e-4,
    "m2": 1.0,
    "in2": 0.0254**2,
    "ft2": 0.3048**2,
}.items():
    _add(_unit, "area", _factor)

# Volume (base : m³)
for _unit, _factor in {
    "mm3": 1e-9,
    "cm3": 1e-6,
    "m3": 1.0,
    "l": 1e-3,
    "ml": 1e-6,
    "in3": 0.0254**3,
    "ft3": 0.3048**3,
}.items():
    _add(_unit, "volume", _factor)

# Masse (base : kg)
for _unit, _factor in {
    "kg": 1.0,
    "g": 1e-3,
    "mg": 1e-6,
    "t": 1e3,
    "lb": 0.45359237,
    "oz": 0.028349523125,
}.items():
    _add(_unit, "mass", _factor)

# Force (base : N)
for _unit, _factor in {
    "n": 1.0,
    "kn": 1e3,
    "kgf": 9.80665,
    "lbf": 4.4482216152605,
}.items():
    _add(_unit, "force", _factor)

# Pression (base : Pa)
for _unit, _factor in {
    "pa": 1.0,
    "kpa": 1e3,
    "mpa": 1e6,
    "gpa": 1e9,
    "bar": 1e5,
    "psi": 6894.757293168,
    "ksi": 6.894757293168e6,
    "kgf/cm2": 9.80665e4,
    "kgf/mm2": 9.80665e6,
    "atm": 101325.0,
    "mmhg": 133.322387415,
    "torr": 133.322368421,
}.items():
    _add(_unit, "pressure", _factor)

# Couple / moment (base : N·m)
for _unit, _factor in {
    "n.m": 1.0,
    "n.mm": 1e-3,
    "ncm": 1e-2,
    "kgf.m": 9.80665,
    "kgf.cm": 9.80665e-2,
    "kgf.mm": 9.80665e-3,
    "lbf.in": 0.11298482902762,
    "lbf.ft": 1.3558179483314,
    "in.lbf": 0.11298482902762,
}.items():
    _add(_unit, "torque", _factor)

# Énergie / travail (base : J)
for _unit, _factor in {
    "j": 1.0,
    "kj": 1e3,
    "cal": 4.184,
    "kcal": 4.184e3,
    "wh": 3.6e3,
    "kwh": 3.6e6,
}.items():
    _add(_unit, "energy", _factor)

# Puissance (base : W)
for _unit, _factor in {
    "w": 1.0,
    "kw": 1e3,
    "hp": 745.6998715823,
    "ps": 735.49875,
}.items():
    _add(_unit, "power", _factor)

# Angle (base : rad)
for _unit, _factor in {
    "deg": math.pi / 180.0,
    "rad": 1.0,
}.items():
    _add(_unit, "angle", _factor)

# Température (base : K)
_add("k", "temperature", 1.0, 0.0)
_add("c", "temperature", 1.0, 273.15)
_add("f", "temperature", 5.0 / 9.0, 459.67)


def normalize_unit(unit: str) -> str:
    """Normalise l'écriture d'une unité (minuscules, espaces, symboles)."""

    if not isinstance(unit, str):
        raise ValueError("L'unité doit être une chaîne de caractères.")
    normalized = unit.strip().lower()
    normalized = normalized.replace(" ", "").replace("\u00a0", "")
    normalized = normalized.replace("\u00b7", ".").replace("\u22c5", ".")
    normalized = normalized.replace("\u00b5", "u").replace("\u03bc", "u")
    normalized = normalized.replace("\u00b2", "2").replace("\u00b3", "3")
    normalized = normalized.replace("\u00b0c", "c").replace("\u00b0f", "f")
    normalized = normalized.replace("\u00b0", "")
    return normalized


def _lookup(unit: str) -> Tuple[str, _Unit]:
    key = normalize_unit(unit)
    if key not in _UNITS:
        examples = {
            "length": "mm, cm, m, in, ft",
            "area": "mm2, cm2, m2, in2",
            "volume": "mm3, cm3, m3, l, in3",
            "mass": "kg, g, t, lb",
            "force": "N, kN, kgf, lbf",
            "pressure": "Pa, kPa, MPa, bar, psi, kgf/cm2",
            "torque": "N.m, N.mm, kgf.m, lbf.in",
            "energy": "J, kJ, cal, kWh",
            "power": "W, kW, hp",
            "angle": "deg, rad",
            "temperature": "C, F, K",
        }
        raise ValueError(
            f"Unité inconnue : {unit!r}. Exemples : {examples.get('length')}."
        )
    return key, _UNITS[key]


def convert(value: float, from_unit: str, to_unit: str) -> dict:
    """Convertit ``value`` de ``from_unit`` vers ``to_unit``.

    Retourne un dictionnaire JSON-serialisable. Lève ``ValueError`` si les
    unités sont inconnues ou si les dimensions diffèrent.
    """

    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("La valeur à convertir doit être un nombre.")
    if not math.isfinite(float(value)):
        raise ValueError("La valeur à convertir doit être finie.")

    source_key, source = _lookup(from_unit)
    target_key, target = _lookup(to_unit)

    if source.category != target.category:
        raise ValueError(
            "Conversion impossible : "
            f"{source.category} ≠ {target.category} "
            f"({from_unit!r} → {to_unit!r})."
        )

    if source.category == "temperature":
        base = (float(value) + source.offset) * source.factor
        result = base / target.factor - target.offset
        formula = (
            f"({value} {source_key} + {source.offset:g}) × "
            f"{source.factor:g} = {base:g} K ; "
            f"({base:g} ÷ {target.factor:g}) − {target.offset:g} "
            f"= {result:g} {target_key}"
        )
    else:
        result = float(value) * source.factor / target.factor
        formula = f"{value} × {source.factor:g} ÷ {target.factor:g}"

    if not math.isfinite(result):
        raise ValueError("Le résultat converti n'est pas fini.")

    return {
        "ok": True,
        "value": result,
        "from": {"value": float(value), "unit": source_key},
        "to": {"value": result, "unit": target_key},
        "category": source.category,
        "formula": formula,
    }


SUPPORTED_UNITS = (
    "Longueur : mm, cm, m, um, nm, in, ft, mil ; "
    "surface : mm2, cm2, m2, in2 ; "
    "volume : mm3, cm3, m3, l, ml, in3 ; "
    "masse : kg, g, mg, t, lb, oz ; "
    "force : N, kN, kgf, lbf ; "
    "pression : Pa, kPa, MPa, GPa, bar, psi, ksi, kgf/cm2, kgf/mm2, atm ; "
    "couple : N.m, N.mm, N.cm, kgf.m, kgf.cm, lbf.in, lbf.ft ; "
    "énergie : J, kJ, cal, kcal, Wh, kWh ; "
    "puissance : W, kW, hp, ps ; "
    "angle : deg, rad ; "
    "température : C, F, K."
)
