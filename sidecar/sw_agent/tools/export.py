"""sw_agent.tools.export — export.

Most formats (STEP/IGES/PDF/DXF/Parasolid…) go through document.save_as with the right
extension. STL is separate because its resolution is a user preference that has to be set
before saving.
"""
from __future__ import annotations

import os

from sw_agent.bridge import Context, SWError, sw_get
from sw_agent.registry import tool
from sw_agent.tools.document import _EXT_TO_TYPE, _reset_scratch

# swUserPreferenceIntegerValue_e.swExportStlQuality. P77: this used to carry a "# VERIFY"
# note, and setting it was on the critical path — a wrong constant on some release would
# have failed the whole export over a resolution setting. Now the preference is
# best-effort and the export proceeds regardless: producing an STL at the default
# resolution beats producing nothing.
_PREF_STL_QUALITY = 334


@tool(
    "export_stl", "Export STL at coarse or fine resolution (SetUserPreferenceIntegerValue + SaveAs)",
    params={
        "path": {"type": "string", "desc": "Absolute path to the target .stl file"},
        "quality": {"type": "string", "enum": ["coarse", "fine"], "desc": "Mesh resolution", "default": "fine"},
    },
    category="export",
)
def export_stl(ctx: Context, path: str, quality: str = "fine"):
    quality_set = True
    try:
        ctx.sw.SetUserPreferenceIntegerValue(_PREF_STL_QUALITY, 1 if quality == "fine" else 0)
    except Exception:  # noqa: BLE001 — resolution is a nicety; the file matters
        quality_set = False

    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    if not path.lower().endswith(".stl"):
        raise SWError(f"export_stl a besoin d'un chemin .stl, reçu : {path}")
    if not ctx.model.SaveAs(path) or not os.path.exists(path):
        raise SWError(f"Échec de l'export STL : {path}")
    out = {"exported": path, "quality": quality}
    if not quality_set:
        out["note"] = "the resolution preference could not be set on this SolidWorks; " \
                      "the STL was written at the current default"
    return out


@tool(
    "export_file", "Export by extension (step/stp/iges/igs/pdf/dxf/x_t/parasolid…)",
    params={"path": {"type": "string", "desc": "Absolute target path (including extension)"}},
    category="export",
)
def export_file(ctx: Context, path: str):
    parent = os.path.dirname(path)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    if not os.path.splitext(path)[1]:
        raise SWError(f"Le chemin cible a besoin d'une extension pour que SolidWorks connaisse le format : {path}")
    if not ctx.model.SaveAs(path) or not os.path.exists(path):
        raise SWError(f"Échec de l'export : {path}")
    return {"exported": path}


# ---------------------------------------------------------------------------
# batch_export — export en lot d'un dossier : pièces/assos → STEP AP214,
# plans → PDF et/ou DXF. Un document à la fois ; une erreur fichier
# n'arrête pas le lot. Le heartbeat de server.py (« a long gear/batch/export
# never trips a flat 60 s timer ») garde la requête vivante pendant tout le lot.
# ---------------------------------------------------------------------------

# swUserPreferenceIntegerValue_e.swStepAP — valeurs de réglage OFFICIELLES :
# 203 / 214 (Aide SOLIDWORKS « File > Save As > STEP > Options »). L'entier de
# l'énum lui-même n'est pas dans notre table typelib : on essaie d'abord les
# constantes win32com vivantes (cache gen_py — même escalier que
# typelib.feature_id), sinon ce candidat documenté — toujours derrière
# lire/vérifier/restaurer pour ne JAMAIS laisser une préférence étrangère
# modifiée si la valeur s'avérait fausse sur une version.
_STEP_AP_CANDIDATE = 75
_STEP_AP_VALUES = (203, 214, 242)

# Formats obtenables SANS configuration par type de document.
_AUTO_FORMATS = {
    ".sldprt": ("step",),
    ".sldasm": ("step",),
    ".slddrw": ("pdf", "dxf"),
}
_KIND = {".sldprt": "part", ".sldasm": "assembly", ".slddrw": "drawing"}
_FORMATS_OK = ("step", "pdf", "dxf")


def _norm_format_token(tok: str):
    """« STEP AP214 » / « ap214 » / « stp » → « step » ; sinon None.

    Les petits modèles écrivent le format en toutes lettres (« STEP AP214 »)
    au lieu du mot-clé — on normalise plutôt que de faire échouer l'outil."""
    t = tok.strip().lower()
    if "step" in t or "ap214" in t or t in ("stp", "214"):
        return "step"
    if "pdf" in t:
        return "pdf"
    if "dxf" in t:
        return "dxf"
    return None


def _parse_formats(formats: str) -> list | None:
    """None = auto (pièces/assos → step ; plans → pdf+dxf)."""
    raw = (formats or "auto").strip().lower()
    if raw in ("", "auto"):
        return None
    out: list = []
    for tok in raw.split(","):
        t = tok.strip()
        if not t:
            continue
        t = _norm_format_token(t)
        if t is None:
            raise SWError(
                f"format inconnu '{tok.strip()}' (autorisés : step, pdf, dxf — "
                "ou 'auto' / 'STEP AP214')")
        if t not in out:
            out.append(t)
    if not out:
        raise SWError("formats vide — utilisez 'auto' ou une liste type 'step' / 'pdf,dxf'")
    return out


def _plan_files(folder: str, formats, recursive: bool, types=None):
    """→ [(path, todo, rejected)] trié. Fonction pure : testable sans COM."""
    if not os.path.isdir(folder):
        raise SWError(f"dossier introuvable : {folder}")
    paths: list = []
    if recursive:
        for root, _dirs, files in os.walk(folder):
            for fn in sorted(files):
                paths.append(os.path.join(root, fn))
    else:
        for fn in sorted(os.listdir(folder)):
            p = os.path.join(folder, fn)
            if os.path.isfile(p):
                paths.append(p)
    plan = []
    for p in paths:
        ext = os.path.splitext(p)[1].lower()
        allowed = _AUTO_FORMATS.get(ext)
        if allowed is None:
            continue
        if types is not None and ext not in types:
            continue
        want = list(allowed) if formats is None else [f for f in formats if f in allowed]
        rejected = [] if formats is None else [f for f in formats if f not in allowed]
        plan.append((p, want, rejected))
    return plan


def _step_ap_pref() -> int:
    """Enum swStepAP : constantes vivantes si le cache gen_py existe, sinon le candidat."""
    try:
        import win32com.client as wc
        v = getattr(wc.constants, "swStepAP", None)
        if isinstance(v, int):
            return v
    except Exception:  # noqa: BLE001
        pass
    return _STEP_AP_CANDIDATE


def _ensure_step_ap214(ctx: Context):
    """→ (pref, original, changed, note). pref=None → rien n'a été touché."""
    pref = _step_ap_pref()
    try:
        cur = ctx.sw.GetUserPreferenceIntegerValue(pref)
    except Exception as e:  # noqa: BLE001
        return None, None, False, f"Protocole STEP illisible ({e}) — exporté avec le réglage actuel"
    if cur not in _STEP_AP_VALUES:
        return None, None, False, (
            f"la préférence {pref} vaut {cur}, ce n'est pas un protocole STEP — exporté avec le réglage actuel")
    if cur == 214:
        return pref, cur, False, "AP214 (already set)"
    try:
        ctx.sw.SetUserPreferenceIntegerValue(pref, 214)
        if ctx.sw.GetUserPreferenceIntegerValue(pref) != 214:
            return None, None, False, "passage en AP214 impossible — exporté avec le réglage actuel"
        return pref, cur, True, "AP214 (set for this batch, original restored after)"
    except Exception as e:  # noqa: BLE001
        return None, None, False, f"Protocole STEP non modifiable ({e}) — exporté avec le réglage actuel"


def _open_titles(ctx: Context) -> set:
    """Titres (minuscules) des documents déjà ouverts — garde anti fermeture abusive."""
    try:
        docs = ctx.sw.GetDocuments()
        if not docs:
            return set()
        out = set()
        for d in docs:
            if d is None:
                continue
            try:
                out.add(str(sw_get(d, "GetTitle")).lower())
            except Exception:  # noqa: BLE001
                pass
        return out
    except Exception:  # noqa: BLE001
        return set()


def _open_for_batch(ctx: Context, path: str):
    """→ (model, opened_by_us). Réutilise un document déjà ouvert dans la session."""
    try:
        m = ctx.sw.GetOpenDocumentByName(path)
        if m is not None:
            return m, False
    except Exception:  # noqa: BLE001
        pass
    from sw_agent.verify import _byref_int
    dt = _EXT_TO_TYPE[os.path.splitext(path)[1].lower()]
    r = None
    attempts: list = []
    for make in (lambda: ctx.sw.OpenDoc6(path, dt, 1, "", _byref_int(), _byref_int()),
                 lambda: ctx.sw.OpenDoc6(path, dt, 1, "", 0, 0)):
        try:
            r = make()
        except Exception as e:  # noqa: BLE001
            attempts.append(str(e))
            continue
        if r is not None:
            break
    model = r[0] if isinstance(r, tuple) else r
    if model is None:
        raise SWError("échec d'ouverture" + (f" (tentatives : {' | '.join(attempts)})" if attempts else ""))
    return model, True


def _activate(ctx: Context, title: str):
    """SaveAs en STEP exige le document ACTIF (remarque officielle d'IModelDocExtension::SaveAs)."""
    if not title:
        return True, ""
    from sw_agent.verify import _byref_int
    ladder = (
        lambda: ctx.sw.ActivateDoc3(title, False, 1, _byref_int()),
        lambda: ctx.sw.ActivateDoc3(title, False, 1, 0),
        lambda: ctx.sw.ActivateDoc2(title, False, _byref_int()),
        lambda: ctx.sw.ActivateDoc2(title, False, 0),
        lambda: ctx.sw.ActivateDoc(title),
    )
    errs: list = []
    for make in ladder:
        try:
            if make() is not None:
                return True, ""
            errs.append("returned None")
        except Exception as e:  # noqa: BLE001
            errs.append(str(e))
    return False, " | ".join(errs[-2:]) or "activation failed"


_TYPE_ALIASES = {
    "part": ".sldprt", "parts": ".sldprt", "sldprt": ".sldprt",
    "piece": ".sldprt", "pièce": ".sldprt", "pièces": ".sldprt", "pieces": ".sldprt",
    "assembly": ".sldasm", "assemblies": ".sldasm", "sldasm": ".sldasm", "asm": ".sldasm",
    "drawing": ".slddrw", "drawings": ".slddrw", "slddrw": ".slddrw",
    "plan": ".slddrw", "plans": ".slddrw",
}


def _parse_types(raw):
    """None = auto (tous). Sinon liste d'extensions : « part » / « sldprt » / …"""
    raw = (raw or "auto").strip().lower()
    if raw in ("", "auto"):
        return None
    out: list = []
    for tok in raw.split(","):
        t = tok.strip()
        if not t:
            continue
        ext = _TYPE_ALIASES.get(t)
        if ext is None:
            raise SWError(
                f"unknown type '{t}' (allowed: part, assembly, drawing, "
                "sldprt, sldasm, slddrw — or 'auto')")
        if ext not in out:
            out.append(ext)
    return out or None


def _resolve_folder(folder: str, directory: str, path: str) -> str:
    """Les petits modèles inventent le nom du paramètre (« directory », « path »).
    On accepte les trois — message identique au registre pour rester BAD_ARGS."""
    src = (folder or directory or path or "").strip()
    if not src:
        raise SWError("outil batch_export : paramètre requis manquant : folder")
    return src


@tool(
    "batch_export",
    "Batch-export every SolidWorks file of a folder: parts/assemblies → STEP (AP214), "
    "drawings → PDF and/or DXF. One document at a time; a per-file failure never stops the batch.",
    params={
        "folder": {"type": "string", "desc": "Source folder containing .sldprt/.sldasm/.slddrw files (absolute path). Aliases accepted: directory, path", "default": ""},
        "directory": {"type": "string", "desc": "Alias of folder (some models invent this name)", "default": ""},
        "path": {"type": "string", "desc": "Alias of folder", "default": ""},
        "format": {"type": "string", "desc": "Alias of formats — accepts 'STEP AP214', 'pdf,dxf'…", "default": ""},
        "formats": {"type": "string", "desc": "'auto' (parts/assemblies→step, drawings→pdf+dxf) or a comma list like 'step' / 'pdf,dxf'", "default": "auto"},
        "types": {"type": "string", "desc": "Which documents to export: 'auto' (all) or a comma list like 'part' / 'sldprt' / 'assembly' / 'drawing'", "default": "auto"},
        "max_files": {"type": "integer", "desc": "Max documents exported in THIS call (default 100). Already-exported files are skipped — call again while remaining > 0", "default": 100},
        "output": {"type": "string", "desc": "Output folder; default = next to each source file", "default": ""},
        "recursive": {"type": "boolean", "desc": "Also process sub-folders", "default": False},
        "overwrite": {"type": "boolean", "desc": "Replace files that already exist (default: skip them)", "default": False},
    },
    category="export",
)
def batch_export(ctx: Context, folder: str = "", directory: str = "", path: str = "",
                 format: str = "", formats: str = "auto", types: str = "auto",
                 max_files: int = 100, output: str = "",
                 recursive: bool = False, overwrite: bool = False):
    folder = os.path.abspath(os.path.expanduser(_resolve_folder(folder, directory, path)))
    fmt_list = _parse_formats((format or "").strip() or formats)
    type_list = _parse_types(types)
    try:
        chunk = max(1, int(max_files))
    except (TypeError, ValueError):
        chunk = 100
    plan = _plan_files(folder, fmt_list, recursive, type_list)
    if not plan:
        raise SWError(
            f"aucun fichier .sldprt/.sldasm/.slddrw dans {folder}" + (" (récursif)" if recursive else ""))
    out_root = ""
    if output:
        out_root = os.path.abspath(os.path.expanduser(output))
        os.makedirs(out_root, exist_ok=True)

    exported: list = []
    skipped: list = []
    errors: list = []

    ap_pref = ap_orig = None
    ap_changed = False
    if any("step" in todo for _p, todo, _r in plan):
        ap_pref, ap_orig, ap_changed, ap_note = _ensure_step_ap214(ctx)
    else:
        ap_note = "n/a (no STEP in this batch)"

    # Phase 1 : construire la file (les sorties déjà présentes = fait, on saute)
    queue: list = []
    for path, todo, rejected in plan:
        ext = os.path.splitext(path)[1].lower()
        if not todo:
            skipped.append(f"{path} — {','.join(rejected)} non applicable à {_KIND[ext]}")
            continue
        out_dir = out_root or os.path.dirname(path)
        targets = []
        for f in todo:
            dest = os.path.join(out_dir, f"{os.path.splitext(os.path.basename(path))[0]}.{f}")
            if os.path.exists(dest) and not overwrite:
                skipped.append(f"{dest} — déjà existant (reprise : ignoré)")
            else:
                targets.append(dest)
        if targets:
            queue.append((path, targets))
    # Phase 2 : un morceau borné par appel (les lots trop longs tapent le timeout)
    attempted = queue[:chunk]
    remaining = len(queue) - len(attempted)

    before = _open_titles(ctx)
    try:
        for path, targets in attempted:
            try:
                model, opened = _open_for_batch(ctx, path)
            except SWError as e:
                errors.append(f"{path} — {e}")
                continue
            title = ""
            try:
                title = str(sw_get(model, "GetTitle"))
            except Exception:  # noqa: BLE001
                pass
            try:
                ok_act, act_err = _activate(ctx, title)
                if not ok_act:
                    errors.append(f"{path} — impossible d'activer le document : {act_err}")
                    continue
                for dest in targets:
                    try:
                        ok = bool(model.SaveAs(dest))
                        if ok and os.path.exists(dest):
                            exported.append(dest)
                        else:
                            errors.append(f"{path} → {dest} — échec de l'enregistrement sous (SaveAs)")
                    except Exception as e:  # noqa: BLE001
                        errors.append(f"{path} → {dest} — {e}")
            finally:
                # Ne fermer QUE ce que NOUS avons ouvert — jamais un document
                # déjà ouvert par l'utilisateur (snapshot des titres avant le lot).
                if opened and title and title.lower() not in before:
                    try:
                        ctx.sw.CloseDoc(title)
                    except Exception:  # noqa: BLE001
                        pass
    finally:
        if ap_changed and ap_pref is not None and ap_orig is not None:
            try:
                ctx.sw.SetUserPreferenceIntegerValue(ap_pref, ap_orig)
            except Exception:  # noqa: BLE001
                pass
        # Le document actif a changé pendant le lot : l'état « dernière pièce /
        # last_feature » de la session ne correspond plus à rien.
        _reset_scratch(ctx)

    return {
        "total": len(plan),
        "exported": exported,
        "skipped": skipped,
        "errors": errors,
        # Fichiers à faire encore (non tentés dans cet appel) → rappeler
        # batch_export tant que remaining > 0 (les déjà faits sont ignorés).
        "remaining": remaining,
        "step_ap214": ap_note,
    }
