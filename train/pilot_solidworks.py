#!/usr/bin/env python
"""Read-only SolidWorks drawing-reference pilot, using Alice's pywin32 sidecar."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDECAR = ROOT / "Millwright" / "sidecar"
if not (SIDECAR / "sw_agent").is_dir():
    print("PILOT_ERROR: Millwright/sidecar/sw_agent was not found beside this repository.")
    raise SystemExit(10)
sys.path.insert(0, str(SIDECAR))

try:
    import win32com.client  # type: ignore
    from sw_agent import typeinfo
    from sw_agent.bridge import sw_get
    from sw_agent.com_executor import ComExecutor
    from sw_agent.verify import _byref_int
except Exception as exc:  # noqa: BLE001
    print(f"PILOT_ERROR: Alice's Python sidecar dependencies are unavailable: {exc}")
    raise SystemExit(11)


def path_id(value: str) -> str:
    normalized = os.path.normcase(os.path.abspath(value))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def is_same_path(a: str, b: str) -> bool:
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except (OSError, ValueError):
        return False


def open_docs(app) -> list:
    typeinfo.flag_methods(app, "ISldWorks")
    result = sw_get(app, "GetDocuments")
    if result is None:
        return []
    if isinstance(result, (list, tuple)):
        return list(result)
    return [result]


def doc_path(doc) -> str:
    typeinfo.flag_methods(doc, "IModelDoc2")
    return str(sw_get(doc, "GetPathName") or "")


def inspect_drawing(drawing_path: str) -> dict:
    # Use GetActiveObject only: never start a hidden or second SolidWorks instance.
    raw = win32com.client.GetActiveObject("SldWorks.Application")
    app = win32com.client.dynamic.Dispatch(getattr(raw, "_oleobj_", raw))
    typeinfo.flag_methods(app, "ISldWorks")
    target = os.path.abspath(drawing_path)
    initial_docs = open_docs(app)
    initial_paths: set[str] = set()
    for existing in initial_docs:
        if existing is not None:
            existing_path = doc_path(existing)
            if existing_path:
                initial_paths.add(os.path.normcase(os.path.abspath(existing_path)))
    if os.path.normcase(target) in initial_paths:
        raise RuntimeError("The selected drawing is already open; close it without saving, then retry.")

    previous = getattr(app, "ActiveDoc", None)
    previous_title = ""
    if previous is not None:
        try:
            typeinfo.flag_methods(previous, "IModelDoc2")
            previous_title = str(sw_get(previous, "GetTitle") or "")
        except Exception:  # noqa: BLE001
            previous_title = ""

    doc = None
    opened_by_script = False
    referenced_paths: set[str] = set()
    report: dict | None = None
    auto_models_closed = 0
    auto_models_left_open = 0
    try:
        # SolidWorks enums: drawing=3, silent=1, read-only=2.
        result = app.OpenDoc6(target, 3, 3, "", _byref_int(), _byref_int())
        doc = result[0] if isinstance(result, tuple) else result
        if doc is None:
            for candidate in open_docs(app):
                if candidate is not None and is_same_path(doc_path(candidate), target):
                    doc = candidate
                    break
        if doc is None:
            raise RuntimeError("SolidWorks did not return the drawing document.")
        opened_by_script = True

        typeinfo.flag_doc(doc, 3)
        read_only = bool(sw_get(doc, "IsOpenedReadOnly"))
        if not read_only:
            raise RuntimeError("SolidWorks did not confirm read-only mode; drawing data was not inspected.")

        try:
            sheet_names = sw_get(doc, "GetSheetNames") or []
            sheet_count = len(sheet_names)
        except Exception:  # noqa: BLE001
            sheet_count = 0

        views: list[dict] = []
        view = sw_get(doc, "GetFirstView")
        index = 0
        while view is not None and index < 200:
            model_path = ""
            model_ext = ""
            model_exists = False
            model_key = ""
            scale = None
            # Index zero is normally the sheet-format view.
            if index > 0:
                typeinfo.flag_methods(view, "IView")
                try:
                    model_path = str(sw_get(view, "GetReferencedModelName") or "")
                except Exception:  # noqa: BLE001
                    model_path = ""
                if model_path:
                    if not os.path.isabs(model_path):
                        model_path = os.path.join(os.path.dirname(target), model_path)
                    model_ext = Path(model_path).suffix.lower()
                    model_key = path_id(model_path)
                    model_exists = os.path.isfile(model_path)
                    referenced_paths.add(os.path.normcase(os.path.abspath(model_path)))
                try:
                    scale = float(getattr(view, "ScaleDecimal"))
                except Exception:  # noqa: BLE001
                    scale = None

            views.append({
                "view_index": index,
                "is_sheet_format_view": index == 0,
                "model_id": model_key,
                "model_extension": model_ext,
                "model_file_exists": model_exists,
                "scale_decimal": scale,
            })
            try:
                view = sw_get(view, "GetNextView")
            except Exception:  # noqa: BLE001
                break
            index += 1

        if index >= 200:
            raise RuntimeError("View-chain safety limit reached; no report was written.")

        report = {
            "schema": "alice-solidworks-reference-pilot-v1",
            "drawing_id": path_id(target),
            "drawing_extension": ".slddrw",
            "opened_read_only": read_only,
            "sheets_reported_by_solidworks": sheet_count,
            "view_chain_count": len(views),
            "note": "One GetFirstView/GetNextView chain only; not a complete multi-sheet or training export.",
            "views": views,
        }
    finally:
        if opened_by_script and doc is not None:
            try:
                typeinfo.flag_methods(doc, "IModelDoc2")
                title = str(sw_get(doc, "GetTitle") or "")
                if title:
                    app.CloseDoc(title)
            except Exception:  # noqa: BLE001
                pass
        # SolidWorks may load referenced models while opening a drawing. Close
        # only newly loaded referenced documents confirmed read-only.
        try:
            for possible_ref in open_docs(app):
                if possible_ref is None:
                    continue
                candidate_path = doc_path(possible_ref)
                key = os.path.normcase(os.path.abspath(candidate_path)) if candidate_path else ""
                if not key or key in initial_paths or key not in referenced_paths:
                    continue
                try:
                    typeinfo.flag_methods(possible_ref, "IModelDoc2")
                    candidate_type = int(sw_get(possible_ref, "GetType") or 0)
                    typeinfo.flag_doc(possible_ref, candidate_type)
                    if not bool(sw_get(possible_ref, "IsOpenedReadOnly")):
                        auto_models_left_open += 1
                        continue
                    candidate_title = str(sw_get(possible_ref, "GetTitle") or "")
                    if candidate_title:
                        app.CloseDoc(candidate_title)
                        auto_models_closed += 1
                except Exception:  # noqa: BLE001
                    auto_models_left_open += 1
        except Exception:  # noqa: BLE001
            pass
        if previous_title:
            try:
                app.ActivateDoc3(previous_title, False, 0, _byref_int())
            except Exception:  # noqa: BLE001
                pass

    if report is None:
        raise RuntimeError("No report was produced.")
    report["auto_loaded_references_closed_read_only"] = auto_models_closed
    report["auto_loaded_references_left_open"] = auto_models_left_open
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("drawing_path")
    args = parser.parse_args()
    target = os.path.abspath(args.drawing_path)
    if not os.path.isfile(target) or Path(target).suffix.lower() != ".slddrw":
        print("PILOT_ERROR: one existing .slddrw file is required.")
        return 2

    executor = ComExecutor("alice-solidworks-readonly-pilot")
    try:
        executor.start()
        report = executor.run(lambda: inspect_drawing(target), timeout=90)
    except Exception as exc:  # noqa: BLE001
        print(f"PILOT_ERROR: {exc}")
        return 3
    finally:
        executor.stop()

    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        print("PILOT_ERROR: LOCALAPPDATA is not set; no report was written.")
        return 4
    output_dir = Path(local_app_data) / "AliceSolidWorksPilot"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"reference-pilot-{datetime.now():%Y%m%d-%H%M%S}.json"
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    ref_count = sum(bool(v["model_id"]) for v in report["views"])
    print("PILOT_OK")
    print(f"Opened read-only: {report['opened_read_only']}; sheets: {report['sheets_reported_by_solidworks']}; "
          f"view-chain entries: {report['view_chain_count']}; model references: {ref_count}")
    print(f"New read-only model references closed: {report['auto_loaded_references_closed_read_only']}; "
          f"references left open: {report['auto_loaded_references_left_open']}")
    print("A local JSON was written under %LOCALAPPDATA%\\AliceSolidWorksPilot.")
    print("It contains no source paths, document names, dimensions or note text. Do not upload it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
