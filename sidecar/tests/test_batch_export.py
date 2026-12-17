"""batch_export — tests des helpers purs (aucun COM requis)."""
from __future__ import annotations

import os

import pytest

from sw_agent.bridge import SWError
from sw_agent.tools.export import _parse_formats, _plan_files


def test_parse_auto_is_none():
    assert _parse_formats("auto") is None
    assert _parse_formats("") is None
    assert _parse_formats("  AUTO ") is None


def test_parse_list_dedupes_and_orders():
    assert _parse_formats("pdf,dxf,pdf") == ["pdf", "dxf"]
    assert _parse_formats("step") == ["step"]


def test_parse_rejects_unknown_format():
    with pytest.raises(SWError):
        _parse_formats("step,iges")


def _mk(folder, *names):
    for n in names:
        p = os.path.join(str(folder), n)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write("x")


def test_plan_auto_by_doctype(tmp_path):
    _mk(tmp_path, "a.sldprt", "b.slddrw", "c.txt")
    plan = _plan_files(str(tmp_path), None, False)
    assert [(os.path.basename(p), todo, rejected) for p, todo, rejected in plan] == [
        ("a.sldprt", ["step"], []),
        ("b.slddrw", ["pdf", "dxf"], []),
    ]


def test_plan_explicit_format_mismatch_is_rejected(tmp_path):
    _mk(tmp_path, "a.sldprt", "b.slddrw")
    plan = _plan_files(str(tmp_path), ["pdf"], False)
    by_name = {os.path.basename(p): (todo, rejected) for p, todo, rejected in plan}
    assert by_name["a.sldprt"] == ([], ["pdf"])          # une pièce ne s'exporte pas en PDF
    assert by_name["b.slddrw"] == (["pdf"], [])          # un plan, si


def test_plan_recursive_is_opt_in(tmp_path):
    _mk(tmp_path, "sub/a.sldprt")
    assert _plan_files(str(tmp_path), None, False) == []
    assert len(_plan_files(str(tmp_path), None, True)) == 1


def test_plan_missing_folder_raises(tmp_path):
    with pytest.raises(SWError):
        _plan_files(str(tmp_path / "does-not-exist"), None, False)


def test_plan_deterministic_order(tmp_path):
    _mk(tmp_path, "z.sldprt", "a.sldprt", "m.slddrw")
    names = [os.path.basename(p) for p, _t, _r in _plan_files(str(tmp_path), None, False)]
    assert names == sorted(names)


def test_parse_step_ap214_wording():
    """Les modèles écrivent « STEP AP214 » en toutes lettres → normalisé en 'step'."""
    from sw_agent.tools.export import _parse_formats
    assert _parse_formats("STEP AP214") == ["step"]
    assert _parse_formats("ap214") == ["step"]


def test_resolve_folder_accepts_aliases():
    """Le modèle a inventé 'directory' au lieu de 'folder' → l'outil doit passer."""
    from sw_agent.tools.export import _resolve_folder
    assert _resolve_folder("", "C:/data", "") == "C:/data"
    assert _resolve_folder("C:/a", "C:/b", "C:/c") == "C:/a"
    assert _resolve_folder(None, "C:/data", None) == "C:/data"
    try:
        _resolve_folder("", "", "")
        raise AssertionError("should have raised")
    except Exception as e:
        assert "paramètre requis manquant" in str(e)


def test_parse_types():
    from sw_agent.tools.export import _parse_types
    assert _parse_types("auto") is None
    assert _parse_types("") is None
    assert _parse_types("part") == [".sldprt"]
    assert _parse_types("sldprt, sldasm") == [".sldprt", ".sldasm"]
    assert _parse_types("drawing") == [".slddrw"]
    try:
        _parse_types("step")
        raise AssertionError("should have raised")
    except Exception as e:
        assert "unknown type" in str(e)


def test_plan_types_filter(tmp_path):
    from sw_agent.tools.export import _plan_files
    _mk(tmp_path, "a.sldprt", "b.sldasm", "c.slddrw")
    only_parts = _plan_files(str(tmp_path), None, False, [".sldprt"])
    assert [os.path.basename(p) for p, _t, _r in only_parts] == ["a.sldprt"]
    all_docs = _plan_files(str(tmp_path), None, False, None)
    assert len(all_docs) == 3
