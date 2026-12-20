#!/usr/bin/env python
"""Local, read-only snapshots of one native SolidWorks file and its evidence.

This is an extraction aid, not a validated dataset or a visual audit. It never
saves a source document and writes business data only under LOCALAPPDATA.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SIDECAR = ROOT / "Millwright" / "sidecar"
MAX_VIEW_CHAIN = 200
MAX_MODEL_REFERENCES = 10
MAX_CONFIGURATIONS = 200
MAX_ASSEMBLY_COMPONENTS = 5000
MAX_FEATURES = 5000
MAX_DIMENSIONS_PER_DOCUMENT = 10000
MAX_ANNOTATIONS_PER_VIEW = 5000
MAX_EQUATIONS = 2000
DIMENSION_TEXT_PARTS = (
    ("prefix", 1),
    ("suffix", 2),
    ("callout_above", 3),
    ("callout_below", 4),
)
SAFE_ERROR_CONTEXTS = frozenset({
    "GetDisplayDimensions", "annotation_type_1", "annotation_type_unknown",
    "feature_display_dimension", "sheet_property_source", "dimension_tolerance",
})
DEFAULT_CUSTOM_PROPERTY_VIEW_LABELS = frozenset({"default", "par defaut"})

# Query members that have been reviewed for this local extractor. New COM reads
# must be added deliberately; unknown names fail closed before IDispatch runs.
# OpenDoc6/CloseDoc/ActivateDoc3 are separate, narrowly guarded lifecycle calls:
# opening always requests Silent|ReadOnly, closing requires verified identity,
# and activation only restores the previously active document.
READ_ONLY_SW_API_MEMBERS = frozenset({
    "ActiveConfiguration", "ConfigurationManager", "CustomPropertyManager",
    "CustomPropertyView", "Extension", "FirstFeature", "FullName", "Get3",
    "GetAnnotation", "GetComponents", "GetCount", "GetDimension", "GetDimension2",
    "GetDisplayDimensions", "GetEquation", "GetEquationMgr", "GetFirstAnnotation",
    "GetFirstAnnotation2", "GetFirstDisplayDimension", "GetFirstSubFeature",
    "GetFirstView", "GetMaterialPropertyName2", "GetMaxValue", "GetMinValue",
    "GetModelDoc2", "GetName", "GetName2", "GetNames", "GetNext2",
    "GetNextDisplayDimension", "GetNextFeature", "GetNextSubFeature", "GetNextView",
    "GetNotes", "GetParent", "GetPathName", "GetPosition", "GetReferencedModelName",
    "GetSheetNames", "GetSpecificAnnotation", "GetSuppression", "GetSystemValue2",
    "GetText", "GetToleranceType", "GetType", "GetTypeName", "GetTypeName2",
    "GetViews", "GetVisible", "GetConfigurationNames", "GetDocuments", "GetTitle",
    "IsOpenedReadOnly", "IsReference", "IsSuppressed", "Name", "Name2", "Parameter",
    "ReferencedConfiguration", "ReferencedDocument", "ScaleDecimal", "Sheet",
    "SystemValue", "Tolerance", "Type",
})


class ReadOnlyPolicyViolation(RuntimeError):
    """Raised before dispatch when a COM member is outside the read-only allowlist."""


# Loaded only on Windows, after the launcher selected Alice's pywin32 runtime.
win32_client = None
typeinfo = None
sw_get = None
ComExecutor = None
_byref_int = None


def load_sidecar() -> None:
    global win32_client, typeinfo, sw_get, ComExecutor, _byref_int
    if not (SIDECAR / "sw_agent").is_dir():
        raise RuntimeError("Alice's Millwright/sidecar/sw_agent was not found beside this repository")
    if str(SIDECAR) not in sys.path:
        sys.path.insert(0, str(SIDECAR))
    import win32com.client as _win32_client  # type: ignore
    from sw_agent import typeinfo as _typeinfo
    from sw_agent.bridge import sw_get as _sw_get
    from sw_agent.com_executor import ComExecutor as _ComExecutor
    from sw_agent.verify import _byref_int as _byref_int_impl

    win32_client = _win32_client
    typeinfo = _typeinfo
    sw_get = _sw_get
    ComExecutor = _ComExecutor
    _byref_int = _byref_int_impl


def guarded_sw_get(obj, member: str, *args):
    """Dispatch only an explicitly reviewed query member; never fall through."""
    if not isinstance(member, str) or member not in READ_ONLY_SW_API_MEMBERS:
        raise ReadOnlyPolicyViolation("COM member is not approved for read-only extraction")
    if not callable(sw_get):
        raise RuntimeError("Alice's SolidWorks COM bridge is not loaded")
    return sw_get(obj, member, *args)


def path_id(value: str) -> str:
    normalized = os.path.normcase(os.path.abspath(value))
    return hashlib.sha256(normalized.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def file_sha256(value: str) -> str | None:
    digest = hashlib.sha256()
    try:
        with open(value, "rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    except OSError:
        return None
    return digest.hexdigest()


def same_path(left: str, right: str) -> bool:
    try:
        return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))
    except (OSError, ValueError):
        return False


def sequence_items(value: Any) -> tuple[bool, list[Any]]:
    """Return (is_collection, items); COM arrays normally arrive as tuples."""
    if value is None:
        return True, []
    if isinstance(value, (list, tuple)):
        return True, list(value)
    if isinstance(value, (str, bytes, bytearray)):
        return False, [value]
    try:
        return True, list(value)
    except Exception:  # noqa: BLE001 — COM arrays can raise pywin32-specific errors.
        return False, [value]


def as_string(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if isinstance(value, (int, float, bool)):
        return str(value)
    return None


def is_default_custom_property_view(value: str) -> bool:
    normalized = unicodedata.normalize("NFKD", value).casefold()
    normalized = "".join(char for char in normalized if not unicodedata.combining(char)).strip()
    return normalized in DEFAULT_CUSTOM_PROPERTY_VIEW_LABELS


def as_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    if isinstance(value, (list, tuple)):
        for item in value:
            number = as_number(item)
            if number is not None:
                return number
    return None


def api_value_state(ok: bool, value: Any) -> str:
    if not ok:
        return "api_error"
    if value is None:
        return "api_returned_none"
    text = as_string(value)
    if text is None:
        return "api_returned_non_text"
    return "api_returned_blank" if text == "" else "api_returned_value"


def com_hresult(exc: Exception) -> str | None:
    """Return only the numeric COM HRESULT; never retain localized error text."""
    value = getattr(exc, "hresult", None)
    if not isinstance(value, int) or isinstance(value, bool):
        args = getattr(exc, "args", ())
        value = args[0] if args else None
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    return f"0x{value & 0xFFFFFFFF:08X}"


def make_byref_bstr(value: str = ""):
    """Build a real BSTR* for pywin32 late-bound COM calls such as Get3."""
    import pythoncom  # type: ignore
    from win32com.client import VARIANT  # type: ignore

    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BSTR, value)


def error_occurrences(errors: list[dict]) -> int:
    total = 0
    for error in errors:
        count = error.get("count", 1)
        total += count if isinstance(count, int) and not isinstance(count, bool) and count > 0 else 1
    return total


def property_payload(name: str, result: Any, scope: str) -> dict:
    """Preserve Get3 raw/resolved values without treating blanks as visual facts."""
    entry = {"name": name, "scope": scope, "state": "api_returned_unexpected_shape",
             "get3_return_value": None, "raw_value": None, "resolved_value": None}
    if isinstance(result, (list, tuple)) and len(result) >= 3:
        return_value = result[0]
        raw = as_string(result[-2])
        resolved = as_string(result[-1])
        entry.update({"state": "api_returned_blank" if not (raw or resolved)
                      else "api_returned_value",
                      "get3_return_value": (return_value if isinstance(return_value, (int, float, bool))
                                            else as_string(return_value)),
                      "raw_value": raw, "resolved_value": resolved})
    elif isinstance(result, str):
        entry.update({"state": "api_returned_blank" if result == "" else "api_returned_value",
                      "raw_value": result, "resolved_value": result})
    return entry


def material_evidence(property_scopes: list[dict], model_api: list[dict]) -> dict:
    """Report API evidence only; no API result can establish a blank cartouche."""
    matches = []
    for scope in property_scopes:
        for item in scope.get("properties", []):
            key = str(item.get("name", ""))
            normalized = unicodedata.normalize("NFKD", key).encode("ascii", "ignore").decode().casefold()
            if ("material" in normalized or "materiau" in normalized or "matiere" in normalized
                    or "stoff" in normalized or normalized.strip() == "mat"):
                matches.append({"scope": item.get("scope"), "property_name": key,
                                "api_state": item.get("state")})
    return {
        "custom_property_matches": matches,
        "model_api_results": model_api,
        "cartouche_visual_status": "not_captured",
        "interpretation": (
            "API absence or API blank is not evidence that the drawing cartouche is blank. "
            "Read material from a capture of the cartouche before labeling it."
        ),
    }


def open_docs(app) -> list:
    typeinfo.flag_methods(app, "ISldWorks")
    result = guarded_sw_get(app, "GetDocuments")
    if result is None:
        return []
    if isinstance(result, (list, tuple)):
        return list(result)
    return [result]


def document_path(doc) -> str:
    if doc is None:
        return ""
    try:
        typeinfo.flag_methods(doc, "IModelDoc2")
    except Exception:  # noqa: BLE001
        pass
    return str(guarded_sw_get(doc, "GetPathName") or "")


def document_title(doc) -> str:
    if doc is None:
        return ""
    try:
        return str(guarded_sw_get(doc, "GetTitle") or "")
    except Exception:  # noqa: BLE001
        return ""


class SnapshotReader:
    """Thin, defensive reader around Alice's pywin32/STA bridge."""

    def __init__(self) -> None:
        self.errors: list[dict] = []
        self._error_index: dict[tuple[str, str, str, str | None, str | None], dict] = {}
        self.omitted_error_count = 0
        self.dimension_issues_by_section: dict[str, set[str]] = {}
        self.binding_fallbacks: Counter[tuple[str, str]] = Counter()
        self.truncations: list[str] = []

    def note_error(self, section: str, member: str, exc: Exception,
                   error_context: str | None = None) -> None:
        hresult = com_hresult(exc)
        context = (error_context if isinstance(error_context, str)
                   and error_context in SAFE_ERROR_CONTEXTS else None)
        key = (section, member, type(exc).__name__, hresult, context)
        existing = self._error_index.get(key)
        if existing is not None:
            existing["count"] += 1
            return
        if len(self.errors) >= 200:
            self.omitted_error_count += 1
            return
        entry = {"section": section, "api_member": member,
                 "exception_type": type(exc).__name__, "count": 1}
        if hresult is not None:
            entry["hresult"] = hresult
        if context is not None:
            entry["context"] = context
        self.errors.append(entry)
        self._error_index[key] = entry

    def note_dimension_issue(self, section: str, status: str) -> None:
        self.dimension_issues_by_section.setdefault(section, set()).add(status)

    def dimension_issue_status(self, section: str, has_records: bool) -> str | None:
        issues = self.dimension_issues_by_section.get(section, set())
        if not issues:
            return None
        if "api_error" in issues:
            return "partial_api_error" if has_records else "api_error"
        return "partial_api_returned_none" if has_records else "api_returned_none"

    def get3(self, manager, name: str) -> tuple[bool, Any]:
        """Call Get3 with correctly typed BSTR* out parameters for late-bound COM."""
        try:
            raw_out = make_byref_bstr()
            resolved_out = make_byref_bstr()
        except Exception as exc:  # noqa: BLE001
            self.note_error("properties", "Get3ByRefSetup", exc)
            return False, None
        ok, value = self.call(manager, "Get3", name, False, raw_out, resolved_out,
                              section="properties", record_error=True)
        if not ok:
            return False, None
        if isinstance(value, (list, tuple)) and len(value) >= 3:
            return True, value
        return True, (value, getattr(raw_out, "value", None),
                      getattr(resolved_out, "value", None))

    def call_result(self, obj, member: str, *args) -> tuple[bool, Any, Exception | None]:
        try:
            return True, guarded_sw_get(obj, member, *args), None
        except Exception as exc:  # noqa: BLE001
            return False, None, exc

    def call(self, obj, member: str, *args, section: str = "COM",
             record_error: bool = False,
             error_context: str | None = None) -> tuple[bool, Any]:
        ok, value, exc = self.call_result(obj, member, *args)
        if not ok and isinstance(exc, ReadOnlyPolicyViolation):
            self.note_error(section, "read_only_policy_guard", exc)
        elif not ok and record_error and exc is not None:
            self.note_error(section, member, exc, error_context)
        return ok, value

    def cast_interface(self, obj, interface: str, section: str,
                       error_context: str | None = None):
        failures = []
        caster = getattr(win32_client, "CastTo", None) if win32_client is not None else None
        if callable(caster):
            try:
                casted = caster(obj, interface)
            except Exception as exc:  # noqa: BLE001
                failures.append((f"CastTo:{interface}", exc))
            else:
                if casted is not None and casted is not False:
                    self.flag(casted, interface, section)
                    return casted

        # Early-bound proxies can reject CastTo even though their underlying
        # IDispatch supports the member. Re-wrap that dispatch dynamically, as
        # sw_agent.bridge.as_iface does after its CastTo ladder.
        try:
            raw_dispatch = getattr(obj, "_oleobj_", None)
            if raw_dispatch is not None:
                dynamic = getattr(win32_client, "dynamic", None) if win32_client is not None else None
                dispatcher = getattr(dynamic, "Dispatch", None)
                if not callable(dispatcher):
                    from win32com.client import dynamic as dynamic_module  # type: ignore
                    dispatcher = dynamic_module.Dispatch
                rebound = dispatcher(raw_dispatch)
                if rebound is not None and rebound is not False:
                    self.flag(rebound, interface, section)
                    return rebound
        except Exception as exc:  # noqa: BLE001
            failures.append((f"DynamicDispatch:{interface}", exc))

        for member, exc in failures:
            self.note_error(section, member, exc, error_context)
        return None

    def call_interface_member(self, obj, interface: str, member: str, *args,
                              section: str, error_context: str) -> tuple[bool, Any, Any]:
        ok, value, exc = self.call_result(obj, member, *args)
        if ok:
            return True, value, obj
        used_obj = obj
        final_exc = exc
        if isinstance(exc, AttributeError):
            late_bound = getattr(typeinfo, "is_late_bound", None) if typeinfo is not None else None
            try:
                is_late_bound = callable(late_bound) and late_bound(obj)
            except Exception:  # noqa: BLE001 - continue with interface rebinding
                is_late_bound = False
            if is_late_bound:
                self.flag_member(obj, member)
                ok_flagged, value_flagged, flagged_exc = self.call_result(obj, member, *args)
                if ok_flagged:
                    self.binding_fallbacks[(interface, error_context)] += 1
                    return True, value_flagged, obj
                if flagged_exc is not None:
                    final_exc = flagged_exc

            casted = self.cast_interface(obj, interface, section, error_context)
            if casted is not None:
                used_obj = casted
                ok_cast, value_cast, cast_exc = self.call_result(casted, member, *args)
                if ok_cast:
                    self.binding_fallbacks[(interface, error_context)] += 1
                    return True, value_cast, casted
                if cast_exc is not None:
                    final_exc = cast_exc
        if isinstance(final_exc, ReadOnlyPolicyViolation):
            self.note_error(section, "read_only_policy_guard", final_exc)
        elif final_exc is not None:
            self.note_error(section, member, final_exc, error_context)
        return False, None, used_obj

    def flag(self, obj, interface: str, section: str) -> None:
        try:
            typeinfo.flag_methods(obj, interface)
        except Exception as exc:  # noqa: BLE001
            self.note_error(section, f"flag_methods:{interface}", exc)

    def flag_member(self, obj, member: str) -> None:
        flagger = getattr(typeinfo, "flag_members", None) if typeinfo is not None else None
        if callable(flagger):
            try:
                flagger(obj, member)
            except Exception:  # noqa: BLE001 - optional COM dispatch hint
                pass
            return
        direct_flagger = getattr(obj, "_FlagAsMethod", None)
        if callable(direct_flagger):
            try:
                direct_flagger(member)
            except Exception:  # noqa: BLE001 - optional COM dispatch hint
                pass

    def get_first_string(self, obj, members: tuple[str, ...], section: str) -> tuple[str | None, str | None]:
        for member in members:
            ok, value = self.call(obj, member, section=section)
            text = as_string(value) if ok else None
            if text:
                return text, member
        return None, None

    def position(self, obj, section: str) -> list[float] | None:
        ok, value = self.call(obj, "GetPosition", section=section)
        if not ok or value is None:
            return None
        if not isinstance(value, (list, tuple)) or len(value) < 2:
            return None
        numbers = [as_number(value[0]), as_number(value[1])]
        if any(number is None for number in numbers):
            return None
        return [float(numbers[0]), float(numbers[1])]

    def add_unique(self, records: list[dict], record: dict, identity_fields: tuple[str, ...]) -> None:
        identity = tuple(record.get(field) for field in identity_fields)
        for existing in records:
            if tuple(existing.get(field) for field in identity_fields) == identity:
                sources = set(existing.get("source_methods", []))
                sources.update(record.get("source_methods", []))
                if sources:
                    existing["source_methods"] = sorted(sources)
                for key, value in record.items():
                    if key == "source_methods":
                        continue
                    if existing.get(key) in (None, "", []) and value not in (None, "", []):
                        existing[key] = value
                return
        records.append(record)

    def add_dimension_unique(self, records: list[dict], record: dict) -> None:
        identity_fields = ("view_id", "dimension_name", "system_value", "display_text_parts")
        self.add_unique(records, record, identity_fields)

    def dimension_text_parts(self, display_dimension, section: str,
                             error_context: str) -> tuple[dict, dict, str, Any]:
        """Read the supported text fragments; GetText requires a WhichText argument.

        The API's `swDimensionTextAll` value (0) is not valid for GetText, and the
        result is not a complete rendered dimension string (hole callouts are also
        explicitly unsupported by this API member).
        """
        values: dict[str, str | None] = {}
        states: dict[str, str] = {}
        any_success = False
        any_error = False
        for part_name, part_id in DIMENSION_TEXT_PARTS:
            ok, value, display_dimension = self.call_interface_member(
                display_dimension, "IDisplayDimension", "GetText", part_id,
                section=section, error_context=error_context)
            states[part_name] = api_value_state(ok, value)
            values[part_name] = as_string(value) if ok else None
            any_success = any_success or ok
            any_error = any_error or not ok
        if any_error:
            status = "partial_api_error" if any_success else "api_error"
        elif any(value for value in values.values()):
            status = "api_returned_values"
        else:
            status = "api_returned_empty"
        return values, states, status, display_dimension

    def dimension_tolerance_record(self, dimension, section: str) -> dict:
        """Read tolerance type and raw ITolerance min/max values without editing.

        GetMinValue/GetMaxValue are niladic dispatch properties in the late-bound
        API. Preserve their raw system-unit values and method names; do not assume
        they are absolute dimension limits or signed deviations from nominal,
        map enum numbers to names, or infer absent values as zero.
        """
        context = "dimension_tolerance"
        result: dict[str, Any] = {
            "status": "not_attempted",
            "tolerance_type_api": None,
            "tolerance_type_api_state": "not_attempted",
            "tolerance_object_api_state": "not_attempted",
            "api_min_value": None,
            "api_min_value_state": "not_attempted",
            "api_max_value": None,
            "api_max_value_state": "not_attempted",
            "value_unit_note": (
                "Raw ITolerance.GetMinValue/GetMaxValue values use the same system-unit "
                "basis as system_value (metres for length, radians for angle). Their "
                "relation to nominal and limit semantics are not interpreted here."
            ),
            "source_methods": [],
        }

        self.flag_member(dimension, "GetToleranceType")
        ok_type, raw_type, dimension = self.call_interface_member(
            dimension, "IDimension", "GetToleranceType",
            section=section, error_context=context,
        )
        if not ok_type:
            result["tolerance_type_api_state"] = "api_error"
        elif raw_type is None:
            result["tolerance_type_api_state"] = "api_returned_none"
        elif isinstance(raw_type, bool):
            result["tolerance_type_api_state"] = "api_returned_non_numeric"
        elif isinstance(raw_type, (int, float)) and math.isfinite(float(raw_type)):
            numeric_type = float(raw_type)
            result["tolerance_type_api"] = (
                int(numeric_type) if numeric_type.is_integer() else numeric_type
            )
            result["tolerance_type_api_state"] = "api_returned_value"
            result["source_methods"].append("IDimension.GetToleranceType")
        elif isinstance(raw_type, str):
            result["tolerance_type_api"] = raw_type
            result["tolerance_type_api_state"] = "api_returned_value"
            result["source_methods"].append("IDimension.GetToleranceType")
        else:
            result["tolerance_type_api_state"] = "api_returned_non_numeric"

        ok_tolerance, tolerance, dimension = self.call_interface_member(
            dimension, "IDimension", "Tolerance",
            section=section, error_context=context,
        )
        if not ok_tolerance:
            result["tolerance_object_api_state"] = "api_error"
        elif tolerance is None:
            result["tolerance_object_api_state"] = "api_returned_none"
        else:
            result["tolerance_object_api_state"] = "api_returned_value"
            result["source_methods"].append("IDimension.Tolerance")
            for label, state_key, member in (
                ("api_min_value", "api_min_value_state", "GetMinValue"),
                ("api_max_value", "api_max_value_state", "GetMaxValue"),
            ):
                # These are niladic properties, not dispatch methods: do not
                # force _FlagAsMethod before reading them.
                ok_value, raw_value, tolerance = self.call_interface_member(
                    tolerance, "ITolerance", member,
                    section=section, error_context=context,
                )
                if not ok_value:
                    result[state_key] = "api_error"
                elif raw_value is None:
                    result[state_key] = "api_returned_none"
                elif isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
                    result[state_key] = "api_returned_non_numeric"
                elif not math.isfinite(float(raw_value)):
                    result[state_key] = "api_returned_non_numeric"
                else:
                    result[label] = float(raw_value)
                    result[state_key] = "api_returned_value"
                    result["source_methods"].append(f"ITolerance.{member}")

        states = (
            result["tolerance_type_api_state"],
            result["tolerance_object_api_state"],
            result["api_min_value_state"],
            result["api_max_value_state"],
        )
        if all(state == "api_returned_value" for state in states):
            result["status"] = "api_returned_values"
        elif "api_error" in states:
            result["status"] = "partial_api_error"
        elif "api_returned_none" in states:
            result["status"] = "partial_api_returned_none"
        elif "api_returned_non_numeric" in states:
            result["status"] = "partial_api_returned_non_numeric"
        else:
            result["status"] = "not_available"
        return result

    def dimension_record(self, display_dimension, view_id: str, source: str,
                         section: str, configuration: str | None = None,
                         error_context: str | None = None) -> dict | None:
        if display_dimension is None:
            return None
        context = error_context or source
        self.flag(display_dimension, "IDisplayDimension", section)
        ok_dimension2, dimension, display_dimension = self.call_interface_member(
            display_dimension, "IDisplayDimension", "GetDimension2", 0,
            section=section, error_context=context)
        ok_fallback = True
        if not ok_dimension2 or dimension is None:
            ok_fallback, fallback, display_dimension = self.call_interface_member(
                display_dimension, "IDisplayDimension", "GetDimension",
                section=section, error_context=context)
            if ok_fallback and fallback is not None:
                dimension = fallback
        if dimension is None:
            issue = "api_error" if not ok_dimension2 or not ok_fallback else "api_returned_none"
            self.note_dimension_issue(section, issue)
            return None
        self.flag(dimension, "IDimension", section)

        name, name_api = self.get_first_string(dimension, ("FullName", "Name"), section)
        # Prefer the documented SystemValue property. GetSystemValue2 with an
        # empty configuration returned 0.0 for every drawing dimension in a
        # real v3 snapshot, so retain it only as an explicit fallback source.
        ok_property, system_value = self.call(dimension, "SystemValue", section=section)
        numeric_value = as_number(system_value) if ok_property else None
        system_value_source = "IDimension.SystemValue" if numeric_value is not None else None
        system_value_state = "api_returned_value" if numeric_value is not None else None
        if numeric_value is None:
            ok_fallback, fallback_value, dimension = self.call_interface_member(
                dimension, "IDimension", "GetSystemValue2", configuration or "",
                section=section, error_context=context,
            )
            fallback_numeric = as_number(fallback_value) if ok_fallback else None
            if fallback_numeric is not None:
                system_value = fallback_value
                numeric_value = fallback_numeric
                system_value_source = "IDimension.GetSystemValue2"
                system_value_state = "api_returned_value"
            elif not ok_fallback:
                system_value = fallback_value
                system_value_state = "api_error"
                self.note_dimension_issue(section, "api_error")
            elif fallback_value is None:
                system_value = None
                system_value_state = "api_returned_none"
                self.note_dimension_issue(section, "api_returned_none")
            else:
                system_value = fallback_value
                system_value_state = "api_returned_non_numeric"
                self.note_dimension_issue(section, "api_returned_none")
        ok_ref, reference = self.call(dimension, "IsReference", section=section)
        reference_value = bool(reference) if ok_ref and reference is not None else None
        ok_type, dimension_type = self.call(dimension, "Type", section=section)
        if not ok_type:
            ok_type, dimension_type = self.call(dimension, "GetType", section=section)
        type_value = (int(dimension_type) if isinstance(dimension_type, (int, float))
                      and not isinstance(dimension_type, bool) else as_string(dimension_type)) if ok_type else None

        text_parts, text_part_states, text_status, display_dimension = self.dimension_text_parts(
            display_dimension, section, context)
        if text_status in ("api_error", "partial_api_error"):
            self.note_dimension_issue(section, "api_error")
        annotation = None
        ok_ann, candidate, display_dimension = self.call_interface_member(
            display_dimension, "IDisplayDimension", "GetAnnotation",
            section=section, error_context=context)
        if not ok_ann:
            self.note_dimension_issue(section, "api_error")
        if ok_ann and candidate is not None:
            annotation = candidate
        position = self.position(annotation, section) if annotation is not None else None
        tolerance = self.dimension_tolerance_record(dimension, section)

        return {
            "view_id": view_id,
            "configuration": configuration,
            "dimension_name": name,
            "dimension_name_api": name_api,
            "dimension_type_api": type_value,
            "system_value": numeric_value,
            "tolerance": tolerance,
            "system_value_api_state": system_value_state,
            "system_value_api_source": system_value_source,
            "system_unit_note": "SolidWorks system units (length values are metres; angles are radians)",
            "is_reference": reference_value,
            "display_text_parts": text_parts,
            "display_text_part_states": text_part_states,
            "display_text_api_state": text_status,
            "position_system_units": position,
            "source_methods": [source],
        }

    def collect_dimensions(self, view, view_id: str, section: str,
                           configuration: str | None = None) -> tuple[list[dict], str]:
        records: list[dict] = []
        ok, result = self.call(view, "GetDisplayDimensions", section=section,
                               record_error=True)
        if not ok:
            return records, "api_error"
        if result is None:
            return records, "api_returned_none"
        is_collection, items = sequence_items(result)
        if not is_collection:
            return records, "unexpected_result_type"
        for index, display_dimension in enumerate(items[:MAX_DIMENSIONS_PER_DOCUMENT]):
            record = self.dimension_record(display_dimension, view_id, "GetDisplayDimensions",
                                           section, configuration)
            if record is not None:
                self.add_dimension_unique(records, record)
        if len(items) > MAX_DIMENSIONS_PER_DOCUMENT:
            self.truncations.append(f"{section}:dimension_limit")
        return records, "api_returned_values" if records else "api_returned_empty"

    def note_record(self, specific_note, view_id: str, source: str,
                    annotation_type: Any = None, annotation_position: list | None = None,
                    section: str = "annotations") -> dict | None:
        if specific_note is None:
            return None
        self.flag(specific_note, "INote", section)
        ok, value = self.call(specific_note, "GetText", section=section,
                              record_error=True)
        text = as_string(value) if ok else None
        if text is None or text == "":
            return None
        return {"view_id": view_id, "text": text, "annotation_type_api": annotation_type,
                "position_system_units": annotation_position,
                "source_methods": [source]}

    def collect_notes(self, view, view_id: str, section: str) -> tuple[list[dict], str]:
        records: list[dict] = []
        ok, result = self.call(view, "GetNotes", section=section, record_error=True)
        if not ok:
            return records, "api_error"
        if result is None:
            return records, "api_returned_none"
        is_collection, items = sequence_items(result)
        if not is_collection:
            return records, "unexpected_result_type"
        for note in items:
            record = self.note_record(note, view_id, "GetNotes", section=section)
            if record is not None:
                self.add_unique(records, record, ("view_id", "text"))
        return records, "api_returned_values" if records else "api_returned_empty"

    def collect_annotations(self, view, view_id: str, section: str,
                            configuration: str | None = None,
                            include_dimension_fallback: bool = True
                            ) -> tuple[list[dict], list[dict], list[dict], str]:
        annotation_records: list[dict] = []
        note_records: list[dict] = []
        dimension_records: list[dict] = []
        ok, annotation = self.call(view, "GetFirstAnnotation2", section=section)
        start_api = "GetFirstAnnotation2"
        if not ok:
            ok, annotation = self.call(view, "GetFirstAnnotation", section=section)
            start_api = "GetFirstAnnotation"
        if not ok:
            self.note_error(section, "GetFirstAnnotation2/GetFirstAnnotation",
                            RuntimeError("annotation traversal unavailable"))
            return annotation_records, note_records, dimension_records, "api_error"
        if annotation is None:
            return annotation_records, note_records, dimension_records, "api_returned_empty"

        count = 0
        while annotation is not None and count < MAX_ANNOTATIONS_PER_VIEW:
            count += 1
            self.flag(annotation, "IAnnotation", section)
            ok_type, annotation_type = self.call(annotation, "GetType", section=section)
            if not ok_type:
                annotation_type = None
            ok_type_name, type_name = self.call(annotation, "GetTypeName2", section=section)
            type_name_value = as_string(type_name) if ok_type_name else None
            annotation_name, _ = self.get_first_string(annotation, ("GetName",), section)
            position = self.position(annotation, section)
            needs_dimension = (annotation_type == -1 or
                               (annotation_type == 1 and include_dimension_fallback))
            needs_note = annotation_type in (2, -1)
            ok_specific = False
            specific = None
            if needs_dimension or needs_note:
                self.flag_member(annotation, "GetSpecificAnnotation")
                ok_specific, specific = self.call(annotation, "GetSpecificAnnotation",
                                                  section=section, record_error=True)
            specific_text = None
            if ok_specific and specific is not None:
                if needs_dimension:
                    annotation_context = ("annotation_type_1" if annotation_type == 1
                                          else "annotation_type_unknown")
                    dimension = self.dimension_record(
                        specific, view_id, "annotation_traversal", section, configuration,
                        error_context=annotation_context)
                    if dimension is not None:
                        if dimension.get("position_system_units") is None:
                            dimension["position_system_units"] = position
                        self.add_dimension_unique(dimension_records, dimension)
                if needs_note:
                    note = self.note_record(specific, view_id, "annotation_traversal",
                                            annotation_type, position, section)
                    if note is not None:
                        specific_text = note["text"]
                        self.add_unique(note_records, note, ("view_id", "text"))
            annotation_records.append({
                "view_id": view_id,
                "annotation_name": annotation_name,
                "annotation_type_api": (int(annotation_type) if isinstance(annotation_type, (int, float))
                                         and not isinstance(annotation_type, bool)
                                         else as_string(annotation_type)),
                "annotation_type_name_api": type_name_value,
                "specific_text": specific_text,
                "position_system_units": position,
                "source_method": start_api,
            })
            ok_next, next_annotation = self.call(annotation, "GetNext2", section=section,
                                                 record_error=True)
            if not ok_next:
                return annotation_records, note_records, dimension_records, "partial_api_error"
            annotation = next_annotation
        if count >= MAX_ANNOTATIONS_PER_VIEW and annotation is not None:
            self.truncations.append(f"{section}:annotation_limit")
            return annotation_records, note_records, dimension_records, "truncated"
        status = "api_returned_values" if annotation_records else "api_returned_empty"
        return annotation_records, note_records, dimension_records, status

    def collect_property_scope(self, document, scope: str, label: str) -> dict:
        result = {"scope": label, "status": "api_unavailable", "properties": []}
        ok_ext, extension = self.call(document, "Extension", section="properties",
                                      record_error=True)
        if not ok_ext or extension is None:
            result["status"] = "extension_unavailable"
            return result
        ok_cpm, manager = self.call(extension, "CustomPropertyManager", scope,
                                    section="properties", record_error=True)
        if not ok_cpm or manager is None:
            result["status"] = "property_manager_unavailable"
            return result
        self.flag(manager, "ICustomPropertyManager", "properties")
        ok_names, names_value = self.call(manager, "GetNames", section="properties",
                                          record_error=True)
        if not ok_names:
            result["status"] = "names_api_error"
            return result
        if names_value is None:
            result["status"] = "names_returned_none"
            return result
        if isinstance(names_value, str):
            names = [names_value] if names_value else []
        elif isinstance(names_value, (list, tuple)):
            names = [as_string(name) for name in names_value if as_string(name)]
        else:
            result["status"] = "names_unexpected_result_type"
            return result
        result["names_reported"] = len(names)
        value_error = False
        for name in names:
            ok_value, value = self.get3(manager, name)
            if ok_value:
                payload = property_payload(name, value, label)
                if payload["state"] == "api_returned_unexpected_shape":
                    value_error = True
                result["properties"].append(payload)
            else:
                value_error = True
                result["properties"].append({"name": name, "scope": label,
                                             "state": "get_value_api_error",
                                             "get3_return_value": None,
                                             "raw_value": None, "resolved_value": None})
        if value_error:
            result["status"] = "partial_api_error"
        else:
            result["status"] = "api_returned_values" if names else "api_returned_empty"
        return result

    def resolve_default_sheet_property_source(self, result: dict,
                                              views: list[dict]) -> dict:
        """Resolve Default through the first drawing view, not an arbitrary model view."""
        drawing_views = [view for view in views
                         if view.get("is_sheet_format_view") is False]
        if not drawing_views:
            result["status"] = "default_drawing_view_missing"
            return result

        source_view = drawing_views[0]
        result["source_view_id"] = source_view.get("view_id")
        model_id = source_view.get("model_id")
        if not model_id:
            result["status"] = "source_view_has_no_model"
            return result
        configuration = source_view.get("referenced_configuration")
        result["source_model_id"] = model_id
        result["source_configuration"] = configuration
        if not isinstance(configuration, str):
            result["status"] = "source_configuration_unavailable"
            return result

        result["model_property_scope"] = (
            f"model_configuration:{configuration}" if configuration else "model_document")
        result["source_resolution_method"] = "default_first_drawing_view_in_chain"
        result["status"] = "resolved_model_view"
        return result

    def collect_sheet_property_source(self, drawing, sheet_name: str,
                                      views: list[dict], drawing_path: str) -> dict:
        """Resolve sheet-linked custom information through ISheet.CustomPropertyView.

        IModelDocExtension.CustomPropertyManager accepts a configuration name, not
        a drawing-sheet name. Sheet-linked properties therefore point at a drawing
        view and are read from that view's referenced model/configuration instead.
        """
        result = {"sheet_name": sheet_name, "status": "sheet_unavailable",
                  "custom_property_view": None, "custom_property_view_mode": None,
                  "sheet_view_count": None,
                  "sheet_view_names_read": None, "sheet_view_name_match_count": None,
                  "source_view_id": None, "source_model_id": None,
                  "source_configuration": None, "model_property_scope": None}
        ok_sheet, sheet = self.call(drawing, "Sheet", sheet_name,
                                    section="sheet_properties", record_error=True)
        if not ok_sheet:
            result["status"] = "sheet_api_error"
            return result
        if sheet is None:
            result["status"] = "sheet_returned_none"
            return result
        self.flag(sheet, "ISheet", "sheet_properties")
        ok_view, raw_view_name = self.call(sheet, "CustomPropertyView",
                                           section="sheet_properties", record_error=True)
        if not ok_view:
            result["status"] = "custom_property_view_api_error"
            return result
        view_name = as_string(raw_view_name)
        if view_name is None:
            result["status"] = "custom_property_view_unexpected_type"
            return result
        result["custom_property_view"] = view_name
        default_selection = is_default_custom_property_view(view_name)
        result["custom_property_view_mode"] = "default" if default_selection else "named_view"
        if not view_name.strip():
            result["status"] = "custom_property_view_unset"
            return result

        self.flag_member(sheet, "GetViews")
        ok_views, sheet_views, sheet = self.call_interface_member(
            sheet, "ISheet", "GetViews", section="sheet_properties",
            error_context="sheet_property_source")
        if not ok_views:
            result["status"] = "sheet_views_api_error"
            return result
        is_collection, sheet_view_items = sequence_items(sheet_views)
        if not is_collection:
            result["status"] = "sheet_views_unexpected_result_type"
            return result
        result["sheet_view_count"] = len(sheet_view_items)
        normalized_property_view = view_name.strip().casefold()
        sheet_view_matches = []
        sheet_view_names_read = 0
        # Dynamic COM aliases can disagree; match the property against every supported name.
        for sheet_view in sheet_view_items:
            if sheet_view is None:
                continue
            self.flag(sheet_view, "IView", "sheet_properties")
            matched_name = None
            readable_name = False
            for member in ("GetName2", "Name", "GetName"):
                ok_name, raw_name = self.call(sheet_view, member, section="sheet_properties")
                candidate_name = as_string(raw_name) if ok_name else None
                if candidate_name:
                    readable_name = True
                    if candidate_name.strip().casefold() == normalized_property_view:
                        matched_name = candidate_name
                        break
            if readable_name:
                sheet_view_names_read += 1
            if matched_name is not None:
                sheet_view_matches.append((sheet_view, matched_name))
        result["sheet_view_names_read"] = sheet_view_names_read
        result["sheet_view_name_match_count"] = len(sheet_view_matches)
        if default_selection:
            if sheet_view_matches:
                result["status"] = "custom_property_view_default_name_collision"
                return result
            return self.resolve_default_sheet_property_source(result, views)
        if not sheet_view_matches:
            result["status"] = "custom_property_view_unmatched"
            return result
        result["custom_property_view_mode"] = "named_view"
        if len(sheet_view_matches) != 1:
            result["status"] = "custom_property_view_ambiguous"
            return result

        selected_view, selected_name = sheet_view_matches[0]
        chain_matches = [view for view in views
                         if isinstance(view.get("view_name"), str)
                         and view["view_name"].strip().casefold() == selected_name.strip().casefold()]
        source_view = chain_matches[0] if len(chain_matches) == 1 else None
        if source_view is not None:
            model_id = source_view.get("model_id")
            configuration = source_view.get("referenced_configuration")
        else:
            ok_config, raw_config = self.call(
                selected_view, "ReferencedConfiguration", section="sheet_properties",
                record_error=True)
            configuration = as_string(raw_config) if ok_config else None
            ok_doc, model_doc = self.call(
                selected_view, "ReferencedDocument", section="sheet_properties",
                record_error=True)
            raw_model_path = ""
            if ok_doc and model_doc is not None:
                ok_path, path_value = self.call(
                    model_doc, "GetPathName", section="sheet_properties", record_error=True)
                if ok_path:
                    raw_model_path = as_string(path_value) or ""
            if not raw_model_path:
                ok_path, path_value = self.call(
                    selected_view, "GetReferencedModelName", section="sheet_properties",
                    record_error=True)
                if ok_path:
                    raw_model_path = as_string(path_value) or ""
            model_path = resolve_model_reference(raw_model_path, drawing_path) if raw_model_path else ""
            model_id = path_id(model_path) if model_path else None
        if source_view is None and model_id and isinstance(configuration, str):
            source_identity_matches = [view for view in views
                                      if view.get("model_id") == model_id
                                      and view.get("referenced_configuration") == configuration]
            if len(source_identity_matches) == 1:
                source_view = source_identity_matches[0]
        if source_view is not None:
            result["source_view_id"] = source_view.get("view_id")
        result["source_model_id"] = model_id
        result["source_configuration"] = configuration
        if not model_id:
            result["status"] = "source_view_has_no_model"
            return result
        if not isinstance(configuration, str):
            result["status"] = "source_configuration_unavailable"
            return result
        referenced_model_ids = {view.get("model_id") for view in views if view.get("model_id")}
        if model_id not in referenced_model_ids:
            result["status"] = "source_model_not_in_view_chain"
            return result
        result["model_property_scope"] = (
            f"model_configuration:{configuration}" if configuration else "model_document")
        result["status"] = "resolved_model_view"
        return result

    def active_configuration(self, document, section: str) -> str | None:
        ok_manager, config_manager = self.call(document, "ConfigurationManager", section=section)
        if not ok_manager or config_manager is None:
            return None
        ok_config, config = self.call(config_manager, "ActiveConfiguration", section=section)
        if not ok_config or config is None:
            return None
        ok_name, name = self.call(config, "Name", section=section)
        return as_string(name) if ok_name else None

    def material_api_values(self, document, configurations: list[str], section: str) -> list[dict]:
        values: list[dict] = []
        for configuration in configurations:
            ok, value = self.call(document, "GetMaterialPropertyName2", configuration,
                                  section=section)
            if not ok:
                values.append({"configuration": configuration, "method": "GetMaterialPropertyName2",
                               "state": "api_error", "value": None})
                continue
            if isinstance(value, (list, tuple)):
                normalized = [as_string(item) for item in value]
                if any(item is not None for item in normalized):
                    state = "api_returned_value" if any(item for item in normalized) else "api_returned_blank"
                    values.append({"configuration": configuration, "method": "GetMaterialPropertyName2",
                                   "state": state, "value": normalized})
                else:
                    values.append({"configuration": configuration, "method": "GetMaterialPropertyName2",
                                   "state": "api_returned_non_text", "value": None})
            else:
                text = as_string(value)
                values.append({"configuration": configuration, "method": "GetMaterialPropertyName2",
                               "state": api_value_state(True, value), "value": text})
        return values

    def _feature_dimensions(self, feature, feature_id: str,
                            configuration: str | None) -> tuple[list[dict], str]:
        records: list[dict] = []
        ok, display_dimension = self.call(feature, "GetFirstDisplayDimension", section="features")
        if not ok:
            return records, "api_error"
        if display_dimension is None:
            return records, "api_returned_empty"
        count = 0
        while display_dimension is not None and count < 256:
            count += 1
            record = self.dimension_record(display_dimension, feature_id,
                                           "feature_display_dimension", "features", configuration)
            if record is not None:
                record["feature_id"] = feature_id
                record.pop("view_id", None)
                records.append(record)
            ok_next, next_dimension = self.call(display_dimension, "GetNextDisplayDimension",
                                                display_dimension, section="features")
            if not ok_next:
                break
            display_dimension = next_dimension
        if count >= 256 and display_dimension is not None:
            self.truncations.append(f"{feature_id}:feature_dimension_limit")
        return records, "api_returned_values" if records else "api_returned_empty"

    def collect_features(self, document, configuration: str | None = None) -> dict:
        result = {"status": "api_unavailable", "configuration": configuration,
                  "features": []}
        try:
            typeinfo.flag_doc(document, int(guarded_sw_get(document, "GetType") or 0))
        except Exception as exc:  # noqa: BLE001
            self.note_error("features", "flag_doc", exc)
        ok, first = self.call(document, "FirstFeature", section="features")
        if not ok:
            result["status"] = "first_feature_api_error"
            return result
        if first is None:
            result["status"] = "api_returned_empty"
            return result

        def walk_chain(current, next_member: str, parent_id: str | None, depth: int) -> None:
            steps = 0
            while current is not None and steps < MAX_FEATURES and len(result["features"]) < MAX_FEATURES:
                steps += 1
                index = len(result["features"]) + 1
                feature_id = f"feature-{index:04d}"
                self.flag(current, "IFeature", "features")
                name, name_api = self.get_first_string(current, ("Name",), "features")
                ftype, type_api = self.get_first_string(current, ("GetTypeName2", "GetTypeName"), "features")
                ok_suppressed, suppressed = self.call(current, "IsSuppressed", section="features")
                dims, dims_status = self._feature_dimensions(current, feature_id, configuration)
                record = {"feature_id": feature_id, "parent_feature_id": parent_id,
                          "depth": depth, "name": name, "name_api": name_api,
                          "type": ftype, "type_api": type_api,
                          "suppressed": bool(suppressed) if ok_suppressed and suppressed is not None else None,
                          "dimensions_status": dims_status, "dimensions": dims}
                result["features"].append(record)

                if depth < 20 and len(result["features"]) < MAX_FEATURES:
                    ok_child, child = self.call(current, "GetFirstSubFeature", section="features")
                    if ok_child and child is not None:
                        walk_chain(child, "GetNextSubFeature", feature_id, depth + 1)
                ok_next, next_feature = self.call(current, next_member, section="features")
                if not ok_next:
                    break
                current = next_feature
            if current is not None and (steps >= MAX_FEATURES or len(result["features"]) >= MAX_FEATURES):
                self.truncations.append("feature_limit")

        walk_chain(first, "GetNextFeature", None, 0)
        dimension_issue = self.dimension_issue_status("features", bool(result["features"]))
        if dimension_issue is not None:
            result["status"] = dimension_issue
        else:
            result["status"] = "api_returned_values" if result["features"] else "api_returned_empty"
        return result

    def collect_equations(self, document, configuration: str | None = None) -> dict:
        result = {"status": "api_unavailable", "configuration": configuration,
                  "equations": []}
        ok_mgr, manager = self.call(document, "GetEquationMgr", section="equations")
        if not ok_mgr or manager is None:
            result["status"] = "manager_unavailable"
            return result
        ok_count, raw_count = self.call(manager, "GetCount", section="equations")
        count = as_number(raw_count) if ok_count else None
        if count is None:
            result["status"] = "count_api_error"
            return result
        count_int = max(0, int(count))
        result["count_reported"] = count_int
        for index in range(min(count_int, MAX_EQUATIONS)):
            ok_eq, equation = self.call(manager, "GetEquation", index, section="equations")
            text = as_string(equation) if ok_eq else None
            name = None
            parameter_value = None
            if text and "=" in text:
                name = text.partition("=")[0].strip().strip('"')
                ok_param, parameter = self.call(document, "Parameter", name, section="equations")
                if ok_param and parameter is not None:
                    ok_value, value = self.call(parameter, "SystemValue", section="equations")
                    parameter_value = as_number(value) if ok_value else None
            result["equations"].append({"index": index, "equation": text,
                                        "parameter_name": name,
                                        "parameter_system_value": parameter_value,
                                        "system_unit_note": "SolidWorks system units; length m / angle rad"})
        if count_int > MAX_EQUATIONS:
            self.truncations.append("equation_limit")
        result["status"] = "api_returned_values" if result["equations"] else "api_returned_empty"
        return result


def resolve_model_reference(raw_path: str, drawing_path: str) -> str:
    value = raw_path.strip().strip('"')
    if not value:
        return ""
    if not os.path.isabs(value):
        value = os.path.join(os.path.dirname(drawing_path), value)
    return os.path.abspath(os.path.normpath(value))


def collect_configuration_names(reader: SnapshotReader, document,
                                section: str = "configurations") -> tuple[list[str], str]:
    """Read configuration names without activating or changing a configuration."""
    reader.flag_member(document, "GetConfigurationNames")
    ok, raw_names = reader.call(document, "GetConfigurationNames", section=section,
                                record_error=True)
    if not ok:
        return [], "api_error"
    if raw_names is None:
        return [], "api_returned_none"
    if isinstance(raw_names, str):
        names = [raw_names] if raw_names else []
    elif isinstance(raw_names, (tuple, list)):
        names = [text for value in raw_names if (text := as_string(value))]
    else:
        return [], "unexpected_result_type"
    if len(names) > MAX_CONFIGURATIONS:
        reader.truncations.append("configuration_limit")
        names = names[:MAX_CONFIGURATIONS]
        return names, "truncated"
    return names, "api_returned_values" if names else "api_returned_empty"


def collect_assembly_components(reader: SnapshotReader, assembly,
                                assembly_path: str,
                                configuration: str | None = None) -> dict:
    """Extract active-configuration component occurrences without serializing paths."""
    result = {
        "status": "api_unavailable",
        "source_method": "IAssemblyDoc.GetComponents(false)",
        "configuration": configuration,
        "component_count_reported": None,
        "component_count_recorded": 0,
        "unique_model_reference_count": 0,
        "components": [],
    }
    reader.flag(assembly, "IAssemblyDoc", "assembly_components")
    reader.flag_member(assembly, "GetComponents")
    errors_before = len(reader.errors) + reader.omitted_error_count
    ok, raw_components = reader.call(
        assembly, "GetComponents", False, section="assembly_components",
        record_error=True,
    )
    if not ok:
        result["status"] = "api_error"
        return result
    if raw_components is None:
        result["status"] = "api_returned_none"
        return result
    is_collection, components = sequence_items(raw_components)
    if not is_collection:
        result["status"] = "unexpected_result_type"
        return result

    result["component_count_reported"] = len(components)
    local_paths: set[str] = set()
    component_error = False
    for index, component in enumerate(components[:MAX_ASSEMBLY_COMPONENTS]):
        if component is None:
            component_error = True
            continue
        reader.flag(component, "IComponent2", "assembly_components")
        instance_name, name_api = reader.get_first_string(
            component, ("Name2", "Name"), "assembly_components")
        if instance_name is None:
            component_error = True

        reader.flag_member(component, "GetPathName")
        ok_path, raw_path = reader.call(
            component, "GetPathName", section="assembly_components", record_error=True)
        if not ok_path:
            component_error = True
        raw_path_text = as_string(raw_path) if ok_path else None
        component_path = (resolve_model_reference(raw_path_text, assembly_path)
                          if raw_path_text else "")
        extension = Path(component_path).suffix.lower() if component_path else ""
        model_id = path_id(component_path) if component_path else None
        file_exists = os.path.isfile(component_path) if component_path else None
        if component_path:
            local_paths.add(os.path.normcase(component_path))

        ok_configuration, raw_configuration = reader.call(
            component, "ReferencedConfiguration", section="assembly_components",
            record_error=True,
        )
        if not ok_configuration:
            component_error = True
        referenced_configuration = (as_string(raw_configuration)
                                    if ok_configuration else None)

        ok_suppressed, raw_suppressed = reader.call(
            component, "IsSuppressed", section="assembly_components", record_error=True)
        if not ok_suppressed:
            component_error = True
        suppressed = raw_suppressed if isinstance(raw_suppressed, bool) else None
        reader.flag_member(component, "GetSuppression")
        ok_suppression, raw_suppression = reader.call(
            component, "GetSuppression", section="assembly_components")
        suppression_state = None
        if ok_suppression:
            if isinstance(raw_suppression, bool):
                suppression_state = raw_suppression
            elif isinstance(raw_suppression, (int, float)):
                suppression_state = (int(raw_suppression)
                                     if float(raw_suppression).is_integer()
                                     else float(raw_suppression))
            else:
                suppression_state = as_string(raw_suppression)

        reader.flag_member(component, "GetParent")
        ok_parent, parent = reader.call(component, "GetParent", section="assembly_components")
        parent_name = None
        if ok_parent and parent is not None:
            parent_name, _ = reader.get_first_string(
                parent, ("Name2", "Name"), "assembly_components")

        reader.flag_member(component, "GetModelDoc2")
        ok_model, model_doc = reader.call(
            component, "GetModelDoc2", section="assembly_components")
        if not ok_model:
            loaded_document_state = "api_error"
            component_error = True
            model_document_type = None
        elif model_doc is None:
            loaded_document_state = "api_returned_none"
            model_document_type = None
        else:
            loaded_document_state = "api_returned_value"
            ok_type, raw_type = reader.call(
                model_doc, "GetType", section="assembly_components")
            numeric_type = as_number(raw_type) if ok_type else None
            if numeric_type is not None and numeric_type.is_integer():
                model_type_id = int(numeric_type)
                model_document_type = {1: "part", 2: "assembly"}.get(
                    model_type_id, str(model_type_id))
            else:
                model_document_type = None

        result["components"].append({
            "component_id": f"component-{index + 1:05d}",
            "instance_name": instance_name,
            "instance_name_api": name_api,
            "parent_instance_name": parent_name,
            "model_id": model_id,
            "model_extension": extension or None,
            "file_exists": file_exists,
            "referenced_configuration": referenced_configuration,
            "suppressed_api": suppressed,
            "suppression_state_api": suppression_state,
            "loaded_document_api_state": loaded_document_state,
            "model_document_type": model_document_type,
        })

    if len(components) > MAX_ASSEMBLY_COMPONENTS:
        reader.truncations.append("assembly_component_limit")
        result["status"] = "truncated"
    elif component_error or len(reader.errors) + reader.omitted_error_count > errors_before:
        result["status"] = "partial_api_error"
    else:
        result["status"] = "api_returned_values" if result["components"] else "api_returned_empty"
    result["component_count_recorded"] = len(result["components"])
    result["unique_model_reference_count"] = len(local_paths)
    return result


def collect_model_snapshot_data(reader: SnapshotReader, model_doc,
                                model_type: int, model_path: str,
                                preferred_configurations: list[str] | None = None) -> dict:
    """Collect model evidence without switching configuration or editing the document."""
    active = reader.active_configuration(model_doc, "model")
    configuration_names, configuration_status = collect_configuration_names(reader, model_doc)
    configurations: list[str] = []
    for configuration in [*(configuration_names or []), *(preferred_configurations or []), active]:
        if isinstance(configuration, str) and configuration and configuration not in configurations:
            configurations.append(configuration)
    if len(configurations) > MAX_CONFIGURATIONS:
        configurations = configurations[:MAX_CONFIGURATIONS]
        reader.truncations.append("configuration_limit")
        configuration_status = "truncated"

    property_scopes = [reader.collect_property_scope(model_doc, "", "model_document")]
    for configuration in configurations:
        property_scopes.append(reader.collect_property_scope(
            model_doc, configuration, f"model_configuration:{configuration}"))
    material_api = reader.material_api_values(model_doc, configurations or [""], "material")
    feature_tree = reader.collect_features(model_doc, active)
    equations = reader.collect_equations(model_doc, active)
    assembly_structure = (
        collect_assembly_components(reader, model_doc, model_path, active)
        if model_type == 2 else {"status": "not_applicable", "components": []}
    )
    return {
        "active_configuration": active,
        "configuration_catalog_status": configuration_status,
        "configurations_reported": configuration_names,
        "property_scopes": property_scopes,
        "material_api": material_api,
        "material_evidence": material_evidence(property_scopes, material_api),
        "feature_tree": feature_tree,
        "equations": equations,
        "assembly_structure": assembly_structure,
    }


def collect_view_chain(reader: SnapshotReader, drawing, sheet_name: str,
                       drawing_path: str) -> tuple[list[dict], dict[str, dict], str]:
    """Use the proven GetFirstView/GetNextView chain; one sheet is required."""
    reader.flag(drawing, "IDrawingDoc", "views")
    ok, view = reader.call(drawing, "GetFirstView", section="views")
    if not ok:
        return [], {}, "api_error"
    if view is None:
        return [], {}, "api_returned_empty"

    views: list[dict] = []
    references: dict[str, dict] = {}
    index = 0
    while view is not None and index < MAX_VIEW_CHAIN:
        reader.flag(view, "IView", "views")
        view_id = f"sheet-0-view-{index:03d}"
        name, name_api = reader.get_first_string(view, ("GetName2", "GetName", "Name"), "views")
        ok_type, view_type = reader.call(view, "Type", section="views")
        ok_visible, visible = reader.call(view, "GetVisible", section="views")
        ok_scale, scale_value = reader.call(view, "ScaleDecimal", section="views")
        scale = as_number(scale_value) if ok_scale else None

        raw_model_path = ""
        referenced_doc = None
        ok_refdoc, candidate_doc = reader.call(view, "ReferencedDocument", section="references")
        if ok_refdoc and candidate_doc is not None:
            referenced_doc = candidate_doc
            try:
                raw_model_path = document_path(candidate_doc)
            except Exception:  # noqa: BLE001
                raw_model_path = ""
        if not raw_model_path:
            ok_path, candidate_path = reader.call(view, "GetReferencedModelName", section="references")
            if ok_path:
                raw_model_path = as_string(candidate_path) or ""
        model_path = resolve_model_reference(raw_model_path, drawing_path) if raw_model_path else ""
        extension = Path(model_path).suffix.lower() if model_path else ""
        model_key = os.path.normcase(model_path) if model_path else ""
        model_id = path_id(model_path) if model_path else None
        exists = bool(model_path and os.path.isfile(model_path))

        ok_config, config_value = reader.call(view, "ReferencedConfiguration", section="references")
        configuration = as_string(config_value) if ok_config else None
        views.append({
            "view_id": view_id,
            "sheet_name": sheet_name,
            "view_index": index,
            "view_name": name,
            "view_name_api": name_api,
            "view_type_api": (int(view_type) if isinstance(view_type, (int, float))
                              and not isinstance(view_type, bool) else as_string(view_type)) if ok_type else None,
            "is_sheet_format_view": index == 0,
            "visible_api": bool(visible) if ok_visible and visible is not None else None,
            "scale_decimal": scale,
            "model_id": model_id,
            "model_extension": extension,
            "model_file_exists": exists,
            "referenced_configuration": configuration,
            "dimensions": [],
            "dimensions_status": None,
            "notes": [],
            "notes_status": None,
            "annotations": [],
            "annotations_status": None,
        })
        if model_key:
            entry = references.setdefault(model_key, {
                "path": model_path,
                "id": model_id,
                "extension": extension,
                "exists": exists,
                "document_hint": referenced_doc,
                "view_ids": [],
                "configurations": [],
            })
            entry["view_ids"].append(view_id)
            if configuration and configuration not in entry["configurations"]:
                entry["configurations"].append(configuration)
            if entry["document_hint"] is None and referenced_doc is not None:
                entry["document_hint"] = referenced_doc

        section = f"view:{view_id}"
        dims, dims_status = reader.collect_dimensions(view, view_id, section, configuration)
        display_dimensions_status = dims_status
        # Annotation dimensions supplement an incomplete primary list, not a clean one.
        primary_dimension_issue = reader.dimension_issue_status(section, bool(dims))
        include_annotation_dimension_fallback = (
            display_dimensions_status != "api_returned_values" or primary_dimension_issue is not None)
        ann_records, ann_notes, ann_dims, ann_status = reader.collect_annotations(
            view, view_id, section, configuration,
            include_dimension_fallback=include_annotation_dimension_fallback)
        note_records, notes_status = reader.collect_notes(view, view_id, section)
        for note in ann_notes:
            reader.add_unique(note_records, note, ("view_id", "text"))
        for dimension in ann_dims:
            reader.add_dimension_unique(dims, dimension)
        views[-1]["dimensions"] = dims
        if dims_status != "api_returned_values" and ann_dims:
            dims_status = "annotation_fallback"
        elif index == 0 and dims_status == "api_returned_none":
            # GetFirstView returns the sheet-format view first; no dimension array
            # is a valid empty result for that non-model view.
            dims_status = "api_returned_empty"
        dimension_issue_status = reader.dimension_issue_status(section, bool(dims))
        if dimension_issue_status is not None:
            dims_status = dimension_issue_status
        views[-1]["dimensions_status"] = dims_status
        views[-1]["dimension_sources"] = {
            "GetDisplayDimensions": display_dimensions_status,
            "annotation_traversal": ann_status,
        }
        views[-1]["notes"] = note_records
        views[-1]["notes_status"] = notes_status
        views[-1]["annotations"] = ann_records
        views[-1]["annotations_status"] = ann_status

        ok_next, next_view = reader.call(view, "GetNextView", section="views")
        if not ok_next:
            return views, references, "partial_api_error"
        view = next_view
        index += 1

    if index >= MAX_VIEW_CHAIN and view is not None:
        reader.truncations.append("view_chain_limit")
        return views, references, "truncated"
    return views, references, "api_returned_values" if views else "api_returned_empty"


def open_doc_read_only(app, path: str, document_type: int):
    """Open with Silent|ReadOnly; caller must still verify IsOpenedReadOnly."""
    result = app.OpenDoc6(path, document_type, 3, "", _byref_int(), _byref_int())
    if isinstance(result, tuple):
        return result[0] if result else None
    return result


def find_open_doc(app, path: str):
    """Find a live document by full path; raise if an open document is uninspectable."""
    path_lookup_failed = False
    for candidate in open_docs(app):
        if candidate is None:
            continue
        try:
            if same_path(document_path(candidate), path):
                return candidate
        except Exception:  # noqa: BLE001 — uncertain state must not be called closed.
            path_lookup_failed = True
    if path_lookup_failed:
        raise RuntimeError("Could not verify all currently open document paths")
    return None


def verified_open_document_paths(app) -> set[str]:
    """Return normalized paths only when every currently open document is identifiable."""
    try:
        documents = open_docs(app)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("Could not enumerate currently open SolidWorks documents") from exc
    paths: set[str] = set()
    for candidate in documents:
        if candidate is None:
            raise RuntimeError("An open SolidWorks document could not be identified")
        try:
            candidate_path = document_path(candidate)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("An open SolidWorks document path could not be verified") from exc
        if not candidate_path:
            raise RuntimeError("An open SolidWorks document has no verifiable file path")
        paths.add(os.path.normcase(os.path.abspath(candidate_path)))
    return paths


def can_close_document_by_title(app, title: str, expected_path: str) -> bool:
    """Refuse CloseDoc unless its title uniquely identifies the verified full path."""
    if not title or not expected_path:
        return False
    try:
        documents = open_docs(app)
    except Exception:  # noqa: BLE001 — no close without a complete ambiguity check.
        return False
    expected_found = False
    for candidate in documents:
        if candidate is None:
            return False
        candidate_title = document_title(candidate)
        if not candidate_title:
            return False
        if candidate_title != title:
            continue
        try:
            candidate_path = document_path(candidate)
        except Exception:  # noqa: BLE001
            return False
        if not candidate_path or not same_path(candidate_path, expected_path):
            return False
        expected_found = True
    return expected_found


def track_new_model_documents(app, initial_paths: set[str], excluded_paths: set[str],
                              documents: dict[str, tuple[bool, bool]], cleanup: dict) -> None:
    """Track newly loaded part/assembly documents before closing their parent.

    This catches components that SolidWorks auto-loads while opening a drawing
    with a referenced assembly. Unreadable paths are counted as unverified and
    are never closed by title or basename.
    """
    try:
        live_documents = open_docs(app)
    except Exception:  # noqa: BLE001 - inability to enumerate is not a safe close signal
        cleanup["new_references_left_open"] += 1
        return
    normalized_exclusions = {os.path.normcase(os.path.abspath(path)) for path in excluded_paths}
    for candidate in live_documents:
        if candidate is None:
            continue
        try:
            candidate_path = document_path(candidate)
        except Exception:  # noqa: BLE001
            cleanup["new_references_left_open"] += 1
            continue
        if not candidate_path:
            cleanup["new_references_left_open"] += 1
            continue
        normalized_path = os.path.normcase(os.path.abspath(candidate_path))
        if normalized_path in initial_paths or normalized_path in normalized_exclusions:
            continue
        if Path(candidate_path).suffix.lower() not in (".sldprt", ".sldasm"):
            continue
        try:
            was_read_only = bool(guarded_sw_get(candidate, "IsOpenedReadOnly"))
        except Exception:  # noqa: BLE001
            was_read_only = False
        documents.setdefault(normalized_path, (True, was_read_only))


def close_new_model_references(app, documents: dict[str, tuple[bool, bool]],
                               cleanup: dict) -> None:
    """Close only new, read-only references that still exist after the drawing closes.

    Closing the drawing can itself unload its model documents. Re-enumerate the
    application's live documents before using a COM object captured from a view;
    that object may already be stale by then.
    """
    for model_path, (should_close, was_read_only) in documents.items():
        if not should_close:
            continue
        try:
            model_doc = find_open_doc(app, model_path)
        except Exception:  # noqa: BLE001
            cleanup["new_references_left_open"] += 1
            continue
        if model_doc is None:
            if was_read_only:
                cleanup["new_references_closed_read_only"] += 1
            continue
        try:
            if not bool(guarded_sw_get(model_doc, "IsOpenedReadOnly")):
                cleanup["new_references_left_open"] += 1
                continue
            title = document_title(model_doc)
            if not title or not can_close_document_by_title(app, title, model_path):
                cleanup["new_references_left_open"] += 1
                continue
            app.CloseDoc(title)
        except Exception:  # noqa: BLE001 — verify actual state below before reporting.
            pass
        try:
            still_open = find_open_doc(app, model_path) is not None
        except Exception:  # noqa: BLE001 — inability to verify means leave it for the user.
            cleanup["new_references_left_open"] += 1
            continue
        if still_open:
            cleanup["new_references_left_open"] += 1
        elif was_read_only:
            cleanup["new_references_closed_read_only"] += 1


def inspect_drawing(drawing_path: str) -> dict:
    raw = win32_client.GetActiveObject("SldWorks.Application")
    app = win32_client.dynamic.Dispatch(getattr(raw, "_oleobj_", raw))
    typeinfo.flag_methods(app, "ISldWorks")

    target = os.path.abspath(drawing_path)
    initial_paths = verified_open_document_paths(app)
    if os.path.normcase(target) in initial_paths:
        raise RuntimeError("Close the selected drawing without saving before taking a snapshot")

    previous = getattr(app, "ActiveDoc", None)
    previous_title = document_title(previous)
    opened_drawing = False
    drawing_read_only = False
    model_docs_to_close: dict[str, tuple[bool, bool]] = {}
    cleanup = {"drawing_closed_by_script": False,
               "new_references_closed_read_only": 0,
               "new_references_left_open": 0}
    reader = SnapshotReader()
    report = None
    drawing_doc = None
    try:
        drawing_hash_before = file_sha256(target)
        try:
            drawing_doc = open_doc_read_only(app, target, 3)
        except Exception as exc:  # noqa: BLE001
            reader.note_error("drawing", "OpenDoc6", exc)
        if drawing_doc is None:
            for candidate in open_docs(app):
                if candidate is None:
                    continue
                try:
                    if same_path(document_path(candidate), target):
                        drawing_doc = candidate
                        break
                except Exception:  # noqa: BLE001
                    continue
        if drawing_doc is None:
            raise RuntimeError("SolidWorks did not return the selected drawing")
        opened_drawing = True
        typeinfo.flag_doc(drawing_doc, 3)
        actual_drawing_type = int(guarded_sw_get(drawing_doc, "GetType") or 0)
        if actual_drawing_type != 3:
            raise RuntimeError("SolidWorks returned a document that is not a drawing")
        read_only = bool(guarded_sw_get(drawing_doc, "IsOpenedReadOnly"))
        drawing_read_only = read_only
        if not read_only:
            raise RuntimeError("SolidWorks did not confirm read-only mode; no snapshot was inspected")

        ok_sheets, raw_sheets = reader.call(drawing_doc, "GetSheetNames", section="sheets")
        if not ok_sheets or raw_sheets is None:
            raise RuntimeError("Could not confirm the drawing sheet count; no snapshot was inspected")
        if isinstance(raw_sheets, str):
            sheet_names = [raw_sheets] if raw_sheets else []
        elif isinstance(raw_sheets, (tuple, list)):
            sheet_names = [as_string(name) for name in raw_sheets if as_string(name)]
        else:
            raise RuntimeError("SolidWorks returned an unexpected sheet-list type")
        if len(sheet_names) != 1:
            raise RuntimeError("Snapshot v6 accepts exactly one sheet; no snapshot was inspected")
        sheet_name = sheet_names[0]

        # Snapshot only the views directly in this drawing; never search the folder
        # and never infer a model by basename.
        views, references, views_status = collect_view_chain(reader, drawing_doc,
                                                             sheet_name, target)
        if not views:
            raise RuntimeError("SolidWorks exposed no drawing views; no snapshot was inspected")

        drawing_properties = [reader.collect_property_scope(
            drawing_doc, "", "drawing_document")]
        # A sheet name is not a CustomPropertyManager configuration name. Resolve
        # each sheet's configured source view, then link it to the model scopes below.
        sheet_property_sources = [reader.collect_sheet_property_source(
            drawing_doc, name, views, target) for name in sheet_names]

        model_results: list[dict] = []
        for position, (model_key, ref) in enumerate(references.items()):
            if position >= MAX_MODEL_REFERENCES:
                reader.truncations.append("model_reference_limit")
                break
            model_path = ref["path"]
            model_entry = {
                "model_id": ref["id"], "extension": ref["extension"],
                "file_exists": ref["exists"], "referenced_by_view_ids": ref["view_ids"],
                "referenced_configurations": ref["configurations"],
                "inspection_status": "not_inspected",
                "document_type": None, "opened_read_only": None,
                "file_sha256_before": file_sha256(model_path) if ref["exists"] else None,
                "property_scopes": [], "active_configuration": None,
                "configuration_catalog_status": "not_inspected",
                "configurations_reported": [],
                "material_api": [], "material_evidence": None,
                "feature_tree": {"status": "not_inspected", "features": []},
                "equations": {"status": "not_inspected", "equations": []},
                "assembly_structure": {"status": "not_inspected", "components": []},
            }
            if not ref["exists"]:
                model_entry["inspection_status"] = "referenced_file_missing"
                model_results.append(model_entry)
                continue
            if ref["extension"] not in (".sldprt", ".sldasm"):
                model_entry["inspection_status"] = "unsupported_reference_extension"
                model_results.append(model_entry)
                continue

            model_doc = ref.get("document_hint")
            if model_doc is None:
                for candidate in open_docs(app):
                    if candidate is not None and same_path(document_path(candidate), model_path):
                        model_doc = candidate
                        break
            opened_by_script = False
            if model_doc is None:
                doc_type = 1 if ref["extension"] == ".sldprt" else 2
                try:
                    model_doc = open_doc_read_only(app, model_path, doc_type)
                    opened_by_script = model_doc is not None
                except Exception as exc:  # noqa: BLE001
                    reader.note_error("models", "OpenDoc6", exc)
                    model_doc = None
                    try:
                        for candidate in open_docs(app):
                            if candidate is not None and same_path(document_path(candidate), model_path):
                                model_doc = candidate
                                opened_by_script = True
                                break
                    except Exception:  # noqa: BLE001
                        model_doc = None
            if model_doc is None:
                model_entry["inspection_status"] = "open_failed"
                model_results.append(model_entry)
                continue

            close_eligible = (opened_by_script or
                              os.path.normcase(os.path.abspath(model_path)) not in initial_paths)
            model_docs_to_close[model_key] = (close_eligible, False)
            model_read_only = False
            try:
                model_path_from_doc = document_path(model_doc)
                if model_path_from_doc and not same_path(model_path_from_doc, model_path):
                    model_entry["inspection_status"] = "document_path_mismatch"
                    should_close = (opened_by_script or
                                    os.path.normcase(os.path.abspath(model_path)) not in initial_paths)
                    model_docs_to_close[model_key] = (should_close, False)
                    model_results.append(model_entry)
                    continue
                actual_type = int(guarded_sw_get(model_doc, "GetType") or 0)
                model_entry["document_type"] = {1: "part", 2: "assembly"}.get(actual_type, str(actual_type))
                typeinfo.flag_doc(model_doc, actual_type)
                model_read_only = bool(guarded_sw_get(model_doc, "IsOpenedReadOnly"))
                model_entry["opened_read_only"] = model_read_only
                should_close = (opened_by_script or
                                os.path.normcase(os.path.abspath(model_path)) not in initial_paths)
                model_docs_to_close[model_key] = (should_close, model_read_only)
                if not model_read_only:
                    model_entry["inspection_status"] = "refused_not_read_only"
                    model_results.append(model_entry)
                    continue
                expected_type = 1 if ref["extension"] == ".sldprt" else 2
                if actual_type != expected_type:
                    model_entry["inspection_status"] = "document_type_mismatch"
                    model_results.append(model_entry)
                    continue

                model_entry.update(collect_model_snapshot_data(
                    reader, model_doc, actual_type, model_path, ref["configurations"]))
                model_entry["inspection_status"] = "inspected_read_only"
            except Exception as exc:  # noqa: BLE001
                reader.note_error("models", "document_inspection", exc)
                model_entry["inspection_status"] = "inspection_error"
                should_close = (opened_by_script or
                                os.path.normcase(os.path.abspath(model_path)) not in initial_paths)
                model_docs_to_close[model_key] = (should_close, model_read_only)
            model_results.append(model_entry)

        if reader.omitted_error_count:
            reader.truncations.append("extraction_error_detail_limit")
        drawing_material_api = []
        report = {
            "schema": "alice-solidworks-local-snapshot-v6",
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "status": "unreviewed_local_snapshot",
            "drawing": {
                "source_id": path_id(target), "extension": ".slddrw",
                "file_sha256_before": drawing_hash_before,
                "opened_read_only": True,
                "sheet_count": len(sheet_names), "sheet_names": sheet_names,
                "view_chain_status": views_status,
                "view_chain_count": len(views), "views": views,
                "property_scopes": drawing_properties,
                "sheet_property_sources": sheet_property_sources,
                "material_evidence": material_evidence(drawing_properties, drawing_material_api),
            },
            "direct_model_references": model_results,
            "extraction_errors": reader.errors,
            "interface_binding_fallbacks": [
                {"interface": interface, "context": context, "count": count}
                for (interface, context), count in sorted(reader.binding_fallbacks.items())
            ],
            "truncations": sorted(set(reader.truncations)),
            "visual_review": {
                "performed": False,
                "status": "required_before_labels_or_training",
                "must_be_checked_on_the_actual_view_capture": [
                    "axes and centre lines, view by view",
                    "diameter and length symbols/text",
                    "dimension-specific tolerance text and general-tolerance reference",
                    "thread and depth callouts",
                    "cartouche material, roughness, treatment and finish as actually shown",
                    "hatching and section-view interpretation",
                ],
                "no_visual_finding_or_missing-dimension_verdict_was_generated": True,
            },
            "limitations": [
                "One drawing with exactly one sheet; no directory or corpus scan.",
                "Only direct model references from drawing views are inspected; "
                "no recursive component traversal.",
                "The snapshot is raw extraction, not validated truth, a label, or an SFT dataset.",
                "A missing/blank API material value never means that the cartouche is visually blank.",
                "Blank treatment/finish properties are reported as source values only, not as findings.",
                "Sheet-linked custom information is resolved through ISheet.CustomPropertyView and the referenced model scope; an unset or unresolved source view is not guessed.",
                "IDisplayDimension.GetText returns supported text fragments, not the complete rendered dimension string, and does not support hole callouts.",
                "Dimension tolerance type and raw lower/upper API values are recorded when the COM members are available; enum meanings, displayed text, standard applicability, and manufacturing acceptability require separate validation.",
            ],
        }
    finally:
        # Capture direct and nested model documents before closing the drawing;
        # it may unload some references and leave others open.
        track_new_model_documents(app, initial_paths, {target}, model_docs_to_close, cleanup)
        # Close the drawing first: SolidWorks may unload its referenced models
        # with it, invalidating COM objects captured from the drawing's views.
        try:
            if opened_drawing and drawing_doc is not None and drawing_read_only:
                title = document_title(drawing_doc)
                if title and can_close_document_by_title(app, title, target):
                    app.CloseDoc(title)
                    cleanup["drawing_closed_by_script"] = find_open_doc(app, target) is None
        except Exception:  # noqa: BLE001
            pass
        # Re-enumerate live documents by full path. If SolidWorks already closed
        # a reference with the drawing, do not mistake its stale proxy for an
        # open model; otherwise close only a still-open, newly loaded read-only one.
        close_new_model_references(app, model_docs_to_close, cleanup)
        if previous_title:
            try:
                app.ActivateDoc3(previous_title, False, 0, _byref_int())
            except Exception:  # noqa: BLE001
                pass

    if report is None:
        raise RuntimeError("No snapshot report was produced")
    report["cleanup"] = cleanup
    # A hash comparison is a local, read-only integrity check; source paths are
    # intentionally never written to the JSON.
    drawing_hash_after = file_sha256(target)
    report["drawing"]["file_sha256_after"] = drawing_hash_after
    report["drawing"]["source_file_unchanged_during_snapshot"] = (
        report["drawing"]["file_sha256_before"] is not None
        and report["drawing"]["file_sha256_before"] == drawing_hash_after
    )
    # Resolve local model paths only in memory; never serialize them.
    refs_by_id = {item["id"]: item for item in references.values()}
    for entry in report["direct_model_references"]:
        local_ref = refs_by_id.get(entry["model_id"])
        if local_ref and local_ref["exists"]:
            after_hash = file_sha256(local_ref["path"])
            entry["file_sha256_after"] = after_hash
            entry["source_file_unchanged_during_snapshot"] = (
                entry["file_sha256_before"] is not None and entry["file_sha256_before"] == after_hash
            )
    return report


def inspect_native_model_file(model_path: str) -> dict:
    """Read one standalone .sldprt or .sldasm in verified read-only mode."""
    extension = Path(model_path).suffix.lower()
    expected_type = {".sldprt": 1, ".sldasm": 2}.get(extension)
    if expected_type is None:
        raise RuntimeError("Only one .sldprt or .sldasm file is accepted by the model reader")

    raw = win32_client.GetActiveObject("SldWorks.Application")
    app = win32_client.dynamic.Dispatch(getattr(raw, "_oleobj_", raw))
    typeinfo.flag_methods(app, "ISldWorks")
    target = os.path.abspath(model_path)
    target_key = os.path.normcase(target)
    initial_paths = verified_open_document_paths(app)
    if target_key in initial_paths:
        raise RuntimeError("Close the selected model without saving before taking a snapshot")

    previous = getattr(app, "ActiveDoc", None)
    previous_title = document_title(previous)
    opened_document = False
    document_read_only = False
    document_identity_verified = False
    model_docs_to_close: dict[str, tuple[bool, bool]] = {}
    cleanup = {"document_closed_by_script": False,
               "new_references_closed_read_only": 0,
               "new_references_left_open": 0}
    reader = SnapshotReader()
    report = None
    model_doc = None
    try:
        model_hash_before = file_sha256(target)
        try:
            model_doc = open_doc_read_only(app, target, expected_type)
        except Exception as exc:  # noqa: BLE001
            reader.note_error("document", "OpenDoc6", exc)
        if model_doc is None:
            for candidate in open_docs(app):
                if candidate is None:
                    continue
                try:
                    if same_path(document_path(candidate), target):
                        model_doc = candidate
                        break
                except Exception:  # noqa: BLE001
                    continue
        if model_doc is None:
            raise RuntimeError("SolidWorks did not return the selected model document")
        opened_document = True
        actual_path = document_path(model_doc)
        if not actual_path or not same_path(actual_path, target):
            raise RuntimeError("SolidWorks returned a document whose path could not be verified")
        document_identity_verified = True
        typeinfo.flag_doc(model_doc, expected_type)
        document_read_only = bool(guarded_sw_get(model_doc, "IsOpenedReadOnly"))
        if not document_read_only:
            raise RuntimeError("SolidWorks did not confirm read-only mode; no model data was inspected")
        actual_type = int(guarded_sw_get(model_doc, "GetType") or 0)
        if actual_type != expected_type:
            raise RuntimeError("SolidWorks returned a document whose type does not match its extension")

        data = collect_model_snapshot_data(reader, model_doc, actual_type, target)
        if reader.omitted_error_count:
            reader.truncations.append("extraction_error_detail_limit")
        report = {
            "schema": "alice-solidworks-local-model-snapshot-v1",
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "status": "unreviewed_local_snapshot",
            "document": {
                "source_id": path_id(target),
                "extension": extension,
                "type": "part" if actual_type == 1 else "assembly",
                "file_sha256_before": model_hash_before,
                "opened_read_only": True,
                **data,
            },
            "extraction_errors": reader.errors,
            "interface_binding_fallbacks": [
                {"interface": interface, "context": context, "count": count}
                for (interface, context), count in sorted(reader.binding_fallbacks.items())
            ],
            "truncations": sorted(set(reader.truncations)),
            "visual_review": {"performed": False, "status": "not_performed"},
            "limitations": [
                "One selected model only; no directory or corpus scan.",
                "The feature tree, equations and configuration-level properties are raw API evidence, not validated design intent.",
                "Features/equations are read for the active configuration; other configurations are listed and their custom properties may be read without activation.",
                "For assemblies, the component occurrence list is limited to the active configuration; referenced part/subassembly geometry is not recursively inspected.",
                "No geometry, drawing, visual representation, manufacturing requirement, standard or customer specification is inferred.",
            ],
        }
    finally:
        # Record newly auto-loaded parts/subassemblies before closing the parent.
        track_new_model_documents(app, initial_paths, {target}, model_docs_to_close, cleanup)
        try:
            if opened_document and document_identity_verified and model_doc is not None and document_read_only:
                title = document_title(model_doc)
                if title and can_close_document_by_title(app, title, target):
                    app.CloseDoc(title)
                    cleanup["document_closed_by_script"] = find_open_doc(app, target) is None
        except Exception:  # noqa: BLE001
            pass
        close_new_model_references(app, model_docs_to_close, cleanup)
        if previous_title:
            try:
                app.ActivateDoc3(previous_title, False, 0, _byref_int())
            except Exception:  # noqa: BLE001
                pass

    if report is None:
        raise RuntimeError("No native model snapshot report was produced")
    report["cleanup"] = cleanup
    model_hash_after = file_sha256(target)
    report["document"]["file_sha256_after"] = model_hash_after
    report["document"]["source_file_unchanged_during_snapshot"] = (
        report["document"]["file_sha256_before"] is not None
        and report["document"]["file_sha256_before"] == model_hash_after
    )
    return report


def model_partial_reasons(report: dict, document: dict) -> list[str]:
    """Return safe completeness codes for a standalone model snapshot."""
    reasons = []
    allowed_property_statuses = ("api_returned_values", "api_returned_empty")
    invalid_statuses = {"api_error", "partial_api_error", "api_returned_none",
                        "unexpected_result_type", "truncated", "first_feature_api_error",
                        "manager_unavailable", "count_api_error"}
    if document.get("opened_read_only") is not True:
        reasons.append("document_read_only")
    if document.get("source_file_unchanged_during_snapshot") is not True:
        reasons.append("source_integrity_check")
    if document.get("configuration_catalog_status") not in (
            "api_returned_values", "api_returned_empty"):
        reasons.append("configuration_catalog_status")
    if any(scope.get("status") not in allowed_property_statuses
           for scope in document.get("property_scopes", [])):
        reasons.append("model_property_status")
    feature_tree = document.get("feature_tree", {})
    if feature_tree.get("status") not in allowed_property_statuses:
        reasons.append("feature_tree_status")
    equations = document.get("equations", {})
    if equations.get("status") in invalid_statuses:
        reasons.append("equation_status")
    if document.get("type") == "assembly":
        structure = document.get("assembly_structure", {})
        if structure.get("status") not in ("api_returned_values", "api_returned_empty"):
            reasons.append("assembly_component_status")
        if any(component.get("model_id") is None or component.get("file_exists") is not True
               for component in structure.get("components", [])):
            reasons.append("assembly_component_reference_status")
    errors = report.get("extraction_errors", [])
    if errors:
        reasons.append(f"api_errors={error_occurrences(errors)}")
    truncations = report.get("truncations", [])
    if truncations:
        reasons.append(f"truncations={len(truncations)}")
    cleanup = report.get("cleanup", {})
    if not cleanup.get("document_closed_by_script"):
        reasons.append("document_cleanup")
    if cleanup.get("new_references_left_open", 0):
        reasons.append(f"reference_cleanup={cleanup['new_references_left_open']}")
    return reasons


def partial_reasons(report: dict) -> list[str]:
    """Return non-sensitive reason codes only; never expose extracted values or names."""
    model_document = report.get("document")
    if isinstance(model_document, dict):
        return model_partial_reasons(report, model_document)
    drawing = report.get("drawing", {})
    views = drawing.get("views", [])
    model_reports = report.get("direct_model_references", [])
    inspected_models = [model for model in model_reports
                        if model.get("inspection_status") == "inspected_read_only"]
    cleanup = report.get("cleanup", {})
    invalid_view_statuses = {"api_error", "api_returned_none", "unexpected_result_type",
                             "partial_api_error", "partial_api_returned_none", "truncated"}
    reasons = []
    if drawing.get("view_chain_status") != "api_returned_values":
        reasons.append("view_chain_status")
    if any(view.get("dimensions_status") in invalid_view_statuses for view in views):
        reasons.append("dimension_status")
    drawing_dimensions = [dimension for view in views
                         for dimension in view.get("dimensions", [])]
    if drawing_dimensions and any(
            not isinstance(dimension.get("tolerance"), dict)
            or dimension["tolerance"].get("status") != "api_returned_values"
            for dimension in drawing_dimensions):
        reasons.append("dimension_tolerance_status")
    if len(drawing_dimensions) >= 5 and all(
            dimension.get("system_value_api_state") == "api_returned_value"
            and isinstance(dimension.get("system_value"), (int, float))
            and not isinstance(dimension.get("system_value"), bool)
            and math.isfinite(float(dimension["system_value"]))
            and float(dimension["system_value"]) == 0.0
            for dimension in drawing_dimensions):
        reasons.append(f"dimension_system_values_all_zero={len(drawing_dimensions)}")
    if any(view.get("notes_status") in invalid_view_statuses for view in views):
        reasons.append("note_status")
    if any(view.get("annotations_status") in invalid_view_statuses for view in views):
        reasons.append("annotation_status")
    allowed_property_statuses = ("api_returned_values", "api_returned_empty")
    if any(scope.get("status") not in allowed_property_statuses
           for scope in drawing.get("property_scopes", [])):
        reasons.append("drawing_property_status")
    sheet_sources = drawing.get("sheet_property_sources")
    expected_sheet_count = drawing.get("sheet_count", len(sheet_sources) if isinstance(sheet_sources, list) else 0)
    if isinstance(sheet_sources, list) and (
            (isinstance(expected_sheet_count, int) and not isinstance(expected_sheet_count, bool)
             and len(sheet_sources) != expected_sheet_count)
            or any(source.get("status") != "resolved_model_view" for source in sheet_sources)):
        reasons.append("drawing_sheet_property_source_status")
    if not model_reports or any(model.get("inspection_status") != "inspected_read_only"
                                for model in model_reports):
        reasons.append("model_inspection_status")
    if any(scope.get("status") not in allowed_property_statuses
           for model in inspected_models for scope in model.get("property_scopes", [])):
        reasons.append("model_property_status")
    if any("configuration_catalog_status" in model
           and model.get("configuration_catalog_status") not in (
               "api_returned_values", "api_returned_empty")
           for model in inspected_models):
        reasons.append("model_configuration_status")
    if any(model.get("feature_tree", {}).get("status") not in allowed_property_statuses
           for model in inspected_models):
        reasons.append("feature_tree_status")
    for model in inspected_models:
        if model.get("extension") != ".sldasm":
            continue
        structure = model.get("assembly_structure", {})
        if structure.get("status") not in ("api_returned_values", "api_returned_empty"):
            reasons.append("assembly_component_status")
        if any(component.get("model_id") is None or component.get("file_exists") is not True
               for component in structure.get("components", [])):
            reasons.append("assembly_component_reference_status")
    errors = report.get("extraction_errors", [])
    if errors:
        reasons.append(f"api_errors={error_occurrences(errors)}")
    truncations = report.get("truncations", [])
    if truncations:
        reasons.append(f"truncations={len(truncations)}")
    if not cleanup.get("drawing_closed_by_script"):
        reasons.append("drawing_cleanup")
    left_open = cleanup.get("new_references_left_open", 0)
    if left_open:
        reasons.append(f"reference_cleanup={left_open}")
    if not drawing.get("source_file_unchanged_during_snapshot"):
        reasons.append("drawing_integrity_check")
    if any(not model.get("source_file_unchanged_during_snapshot") for model in inspected_models):
        reasons.append("model_integrity_check")
    return reasons


def safe_partial_diagnostics(report: dict) -> str:
    """Add safe status/API summaries without property values or exact scope labels."""
    reasons = partial_reasons(report)
    if isinstance(report.get("document"), dict):
        return "; ".join(reasons) if reasons else "none"
    drawing = report.get("drawing", {})
    views = drawing.get("views", [])
    drawing_properties = drawing.get("property_scopes", [])
    models = report.get("direct_model_references", [])
    inspected_models = [model for model in models
                        if model.get("inspection_status") == "inspected_read_only"]
    allowed_property_statuses = ("api_returned_values", "api_returned_empty")
    invalid_view_statuses = {"api_error", "api_returned_none", "unexpected_result_type",
                             "partial_api_error", "partial_api_returned_none", "truncated"}

    def status_histogram(records: list[dict], key: str) -> str:
        counts = Counter()
        for record in records:
            status = record.get(key)
            token = status if isinstance(status, str) and re.fullmatch(r"[a-z_]+", status) else "other"
            counts[token] += 1
        return ",".join(f"{name}:{count}" for name, count in sorted(counts.items()))

    for role, role_views in (
        ("sheet_format", [view for view in views if view.get("is_sheet_format_view")]),
        ("drawing_view", [view for view in views if not view.get("is_sheet_format_view")]),
    ):
        if any(view.get("dimensions_status") in invalid_view_statuses for view in role_views):
            reasons.append(f"dimension_states_{role}=" + status_histogram(role_views, "dimensions_status"))
        role_dimensions = [dimension for view in role_views
                           for dimension in view.get("dimensions", [])]
        tolerance_states = [{
            "tolerance_status": (dimension.get("tolerance", {}).get("status")
                                 if isinstance(dimension.get("tolerance"), dict) else "missing")
        } for dimension in role_dimensions]
        if any(item["tolerance_status"] != "api_returned_values" for item in tolerance_states):
            reasons.append(
                f"dimension_tolerance_states_{role}="
                + status_histogram(tolerance_states, "tolerance_status")
            )

    def drawing_scope_role(scope: dict) -> str:
        label = scope.get("scope")
        if label == "drawing_document":
            return "document"
        if isinstance(label, str) and label.startswith("drawing_sheet:"):
            return "sheet"
        return "other"

    for role in ("document", "sheet", "other"):
        role_scopes = [scope for scope in drawing_properties if drawing_scope_role(scope) == role]
        if any(scope.get("status") not in allowed_property_statuses for scope in role_scopes):
            reasons.append(f"drawing_property_states_{role}=" + status_histogram(role_scopes, "status"))
    sheet_sources = drawing.get("sheet_property_sources")
    expected_sheet_count = drawing.get("sheet_count", len(sheet_sources) if isinstance(sheet_sources, list) else 0)
    if isinstance(sheet_sources, list):
        source_states = status_histogram(sheet_sources, "status")
        if (isinstance(expected_sheet_count, int) and not isinstance(expected_sheet_count, bool)
                and len(sheet_sources) != expected_sheet_count):
            missing = max(0, expected_sheet_count - len(sheet_sources))
            source_states = ",".join(token for token in (
                source_states, f"missing:{missing}" if missing else None) if token)
            reasons.append("drawing_sheet_property_source_states=" + (source_states or "missing"))
        elif any(source.get("status") != "resolved_model_view" for source in sheet_sources):
            reasons.append("drawing_sheet_property_source_states=" + source_states)
        unmatched_sources = [source for source in sheet_sources
                             if source.get("status") == "custom_property_view_unmatched"]
        if unmatched_sources:
            def safe_total(key: str) -> str:
                values = [source.get(key) for source in unmatched_sources]
                valid = [value for value in values
                         if isinstance(value, int) and not isinstance(value, bool) and value >= 0]
                if len(valid) == len(values):
                    return str(sum(valid))
                return f"{sum(valid)}_partial" if valid else "unknown"

            reasons.append(
                "drawing_sheet_view_lookup="
                f"views:{safe_total('sheet_view_count')},"
                f"names_read:{safe_total('sheet_view_names_read')},"
                f"matches:{safe_total('sheet_view_name_match_count')}"
            )
    model_properties = [scope for model in inspected_models
                       for scope in model.get("property_scopes", [])]
    if any(scope.get("status") not in allowed_property_statuses for scope in model_properties):
        reasons.append("model_property_states=" + status_histogram(model_properties, "status"))

    errors = report.get("extraction_errors", [])
    if errors:
        error_kinds = Counter()
        safe_token = re.compile(r"[A-Za-z0-9_:/]+")
        safe_sections = {"views", "sheets", "references", "features", "equations",
                         "drawing", "models", "properties", "sheet_properties",
                         "configurations", "assembly_components"}
        for error in errors:
            member = error.get("api_member")
            exception_type = error.get("exception_type")
            section = error.get("section")
            if isinstance(section, str) and section.startswith("view:"):
                section_group = "view"
            elif section in safe_sections:
                section_group = section
            else:
                section_group = "other"
            raw_hresult = error.get("hresult")
            hresult = ("0x" + raw_hresult[2:].upper() if isinstance(raw_hresult, str)
                       and re.fullmatch(r"0x[0-9A-Fa-f]{8}", raw_hresult) else "no_hresult")
            if (isinstance(member, str) and safe_token.fullmatch(member)
                    and isinstance(exception_type, str) and safe_token.fullmatch(exception_type)):
                member_token, exception_token = member, exception_type
            else:
                member_token, exception_token = "redacted", "redacted"
            raw_context = error.get("context")
            context = (raw_context if isinstance(raw_context, str)
                       and raw_context in SAFE_ERROR_CONTEXTS else "unspecified")
            count = error.get("count", 1)
            occurrences = (count if isinstance(count, int) and not isinstance(count, bool)
                           and count > 0 else 1)
            error_kinds[(section_group, member_token, exception_token, hresult, context)] += occurrences
        visible_kinds = sorted(error_kinds.items())[:12]
        summary = [f"{section}/{member}/{exception}/{hresult}/{context}:{count}"
                   for (section, member, exception, hresult, context), count in visible_kinds]
        remaining = len(error_kinds) - len(visible_kinds)
        if remaining > 0:
            summary.append(f"other_api_error_kinds={remaining}")
        reasons.append("api_error_kinds=" + ",".join(summary))
    fallbacks = report.get("interface_binding_fallbacks", [])
    if fallbacks:
        fallback_counts = Counter()
        safe_interfaces = {"IDisplayDimension", "IDimension", "ISheet", "IView", "ITolerance"}
        for fallback in fallbacks:
            if not isinstance(fallback, dict):
                continue
            interface = fallback.get("interface")
            interface = (interface if isinstance(interface, str) and interface in safe_interfaces
                         else "other")
            raw_context = fallback.get("context")
            context = raw_context if isinstance(raw_context, str) and raw_context in SAFE_ERROR_CONTEXTS else "unspecified"
            count = fallback.get("count", 1)
            occurrences = (count if isinstance(count, int) and not isinstance(count, bool)
                           and count > 0 else 1)
            fallback_counts[(interface, context)] += occurrences
        tokens = [f"{interface}/{context}:{count}"
                  for (interface, context), count in sorted(fallback_counts.items())]
        reasons.append("com_binding_fallbacks=" + ",".join(tokens))
    return "; ".join(reasons) if reasons else "none"


def summarize(report: dict) -> tuple[bool, dict]:
    model_document = report.get("document")
    if isinstance(model_document, dict):
        feature_tree = model_document.get("feature_tree", {})
        equations = model_document.get("equations", {})
        structure = model_document.get("assembly_structure", {})
        components = structure.get("components", []) if isinstance(structure, dict) else []
        cleanup = report.get("cleanup", {})
        counts = {
            "document_type": model_document.get("type", "unknown"),
            "configurations": len(model_document.get("configurations_reported", [])),
            "features": len(feature_tree.get("features", [])),
            "equations": len(equations.get("equations", [])),
            "properties": sum(len(scope.get("properties", []))
                              for scope in model_document.get("property_scopes", [])),
            "component_occurrences": len(components),
            "unique_component_model_references": structure.get("unique_model_reference_count", 0),
            "document_closed_by_script": cleanup.get("document_closed_by_script", False),
            "new_references_closed_read_only": cleanup.get("new_references_closed_read_only", 0),
            "new_references_left_open": cleanup.get("new_references_left_open", 0),
        }
        return bool(partial_reasons(report)), counts

    views = report["drawing"].get("views", [])
    dimensions = sum(len(view.get("dimensions", [])) for view in views)
    notes = sum(len(view.get("notes", [])) for view in views)
    annotations = sum(len(view.get("annotations", [])) for view in views)
    model_reports = report.get("direct_model_references", [])
    inspected_models = [model for model in model_reports
                        if model.get("inspection_status") == "inspected_read_only"]
    features = sum(len(model.get("feature_tree", {}).get("features", []))
                   for model in inspected_models)
    equations = sum(len(model.get("equations", {}).get("equations", []))
                    for model in inspected_models)
    properties = sum(len(scope.get("properties", []))
                     for scope in report["drawing"].get("property_scopes", []))
    properties += sum(len(scope.get("properties", []))
                      for model in inspected_models
                      for scope in model.get("property_scopes", []))
    cleanup = report.get("cleanup", {})
    counts = {"sheets": report["drawing"].get("sheet_count", 0),
              "document_closed_by_script": cleanup.get("drawing_closed_by_script", False),
              "views": len(views), "dimensions": dimensions, "notes": notes,
              "annotations": annotations, "unique_model_references": len(model_reports),
              "models_inspected_read_only": len(inspected_models),
              "features": features, "equations": equations, "properties": properties,
              "new_references_closed_read_only": cleanup.get("new_references_closed_read_only", 0),
              "new_references_left_open": cleanup.get("new_references_left_open", 0)}
    return bool(partial_reasons(report)), counts


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Read-only local snapshot of one native SolidWorks file"
    )
    parser.add_argument(
        "document_path",
        help="One existing .slddrw, .sldprt or .sldasm file; no folder scan is performed",
    )
    args = parser.parse_args()
    target = os.path.abspath(args.document_path)
    extension = Path(target).suffix.lower()
    supported = {".slddrw": "drawing", ".sldprt": "part", ".sldasm": "assembly"}
    if not os.path.isfile(target) or extension not in supported:
        print("SNAPSHOT_ERROR: one existing .slddrw, .sldprt or .sldasm file is required; nothing was opened.")
        return 2
    document_kind = supported[extension]
    try:
        load_sidecar()
    except Exception as exc:  # noqa: BLE001
        print(f"SNAPSHOT_ERROR: Alice's pywin32 sidecar is unavailable ({type(exc).__name__}).")
        return 10

    executor = ComExecutor("alice-solidworks-local-snapshot")
    try:
        executor.start()
        inspector = inspect_drawing if document_kind == "drawing" else inspect_native_model_file
        report = executor.run(lambda: inspector(target), timeout=300)
    except Exception as exc:  # noqa: BLE001
        print(f"SNAPSHOT_ERROR: {type(exc).__name__}; no source document was saved.")
        print("If a document or reference remains open, close it without saving.")
        return 3
    finally:
        executor.stop()

    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        print("SNAPSHOT_ERROR: LOCALAPPDATA is not set; no report was written.")
        return 4
    root_output_dir = Path(local_app_data) / "AliceSolidWorksPilot"
    snapshot_dir = root_output_dir / "snapshots"
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    source_document = report["drawing"] if document_kind == "drawing" else report["document"]
    source_id = source_document["source_id"]
    output_path = snapshot_dir / f"snapshot-{document_kind}-{source_id}-{timestamp}.json"
    try:
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        print(f"SNAPSHOT_ERROR: local snapshot could not be written ({type(exc).__name__}).")
        return 5

    try:
        from audit_solidworks import write_audit_files
        _, _, audit_report = write_audit_files(report, root_output_dir / "audits", timestamp)
    except Exception as exc:  # noqa: BLE001 — the raw snapshot remains available locally.
        print(f"SNAPSHOT_PARTIAL: deterministic report could not be written ({type(exc).__name__}).")
        print("The local snapshot was saved; no remote service was contacted.")
        return 6

    partial, counts = summarize(report)
    print("SNAPSHOT_PARTIAL" if partial else "SNAPSHOT_WRITTEN")
    print(f"Document type: {document_kind}; read-only requested and verified before inspection.")
    print("; ".join(f"{key}: {value}" for key, value in counts.items()))
    print("Local snapshot JSON saved under %LOCALAPPDATA%\\AliceSolidWorksPilot\\snapshots.")
    print("A deterministic JSON + Markdown review report was saved under %LOCALAPPDATA%\\AliceSolidWorksPilot\\audits.")
    print("These files contain business names, dimensions, notes and properties. Do not upload or send them.")
    print("The audit is local and deterministic; it does not call Ollama, a cloud model, a PDF reader or a remote service.")
    print("Visual, standards and engineering review remain human tasks; a candidate or empty report is not a verdict.")
    if counts.get("document_closed_by_script") is False:
        print("The selected document remains open or its close state could not be verified. Do not save it.")
    if counts.get("new_references_left_open", 0):
        print("A new model reference remains open or its close state could not be verified. Do not save it.")
    if partial:
        print("Partial categories (safe diagnostics): " + safe_partial_diagnostics(report))
        print("Share only this line and aggregate counters, if needed; never share the JSON or Markdown report.")
    candidate_count = sum(
        1 for finding in audit_report.get("findings", [])
        if finding.get("status") == "candidat_a_confirmer"
    )
    print(f"Audit report: {len(audit_report.get('controls', []))} control families; {candidate_count} candidate(s) require human review.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
0


if __name__ == "__main__":
    raise SystemExit(main())
