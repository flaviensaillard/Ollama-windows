"""sw_agent.tools.audit — audit d'un plan (.slddrw) : surcotation + cotes manquantes.

Phase 1 (rapport) de l'audit de cotation demandé par l'utilisateur :
  - SURCOTATION : cotes affichées plusieurs fois, cotes de référence (non
    pilotes) et chaînes fermées possibles (somme de cotes = une autre cote).
  - COTES MANQUANTES : dimensions qui existent dans le modèle mais que le
    plan n'affiche pas (pour une pièce — les assemblages ne sont pas
    analysés en v1).
Le marquage visuel (noir/rouge) est une phase 2 séparée.

Toute la lecture COM passe par sw_get() : agnostique late/early binding.
Les règles de détection sont des fonctions PURES (testables sans SolidWorks).
"""
from __future__ import annotations

import itertools
import os
import re
from collections import Counter

from sw_agent import typeinfo
from sw_agent.bridge import Context, SWError, sw_get
from sw_agent.registry import tool

# Types de features jamais signalés comme « manquantes » (références,
# esquisses, dossiers — soit non cotaables, soit non affichables sur un plan).
_SKIP_FEATURE_TYPES = frozenset({
    # ProfileFeature volontairement ABSENT : les cotes d'esquisse (Ø extérieur
    # oublié sur le plan) doivent être sourcées — dédupliquées par FullName.
    "3DSketch", "RefPlane", "RefAxis", "RefPoint",
    "Origin", "Folder", "Notes", "CoordSys", "RefGeometry",
})

_RESERVE = (
    "Rapport d'aide à la décision : ces pistes sont à valider par un humain, "
    "ce n'est pas une certification automatique. Avant de conclure sur des "
    "hachures, un filetage ou un moletage, lis read_guidance(\"normes\") : "
    "les hachures d'une coupe ne sont JAMAIS du moletage (ISO128)."
)

# Checklist renvoyée À CHAQUE audit — le modèle doit la traiter point par point
# dans son rapport (demande utilisateur v14 : axes, profondeurs de taraudage…).
_CONTROLE_VISUEL = [
    "axes/centres = long-pointillé sur CHAQUE cylindre/trou/filetage — verdict "
    "PAR VUE en citant la vue ; la coupe A-A se juge SÉPARÉMENT : centre non "
    "vu explicitement le long de l'axe du cylindre dans CETTE coupe → « axes "
    "manquants (Vue en coupe A-A) » [BLOQUANT], jamais hérité des autres vues "
    "(ISO128)",
    "profondeur cotée pour CHAQUE taraudage — manquante : [BLOQUANT] (ISO6410-1 "
    "— une profondeur par taraudage, même si les deux ont le même diamètre)",
    "cartouche : unités, échelle, symbole de projection, norme de tolérance — "
    "juger sur les valeurs API (infos.cartouche / infos.cartouche_feuille), "
    "pas sur la capture ; « matière vide » interdit si l'API la porte "
    "(ISO5457)",
    "hachures = coupe uniquement, jamais moletage (ISO128 — cf read_guidance "
    "\"normes\", section moletage ISO13444)",
    "aucune redondance d'appel : même filetage/cote répétée sans information "
    "nouvelle (ex. M5 rappelé2 ou3 fois sans profondeur ajoutée) = surcotation "
    "(ISO129-1 §1)",
]

_EPS_M = 1e-5          #0,01 mm : tolérance de recouvrement des chaînes
_PARTS_MAX = 3         # sous-ensembles de2 à3 cotes somme


def _mm(v: float) -> float:
    return round(v * 1000.0, 3)


def skip_view(idx: int, vtype, visible) -> bool:
    """True = ne pas compter/coter cette entrée de GetViews().

    - visible is False → vue cachée (le document en contient, le plan n'en montre pas) ;
    - vtype == 1 → swDrawingSheet (la feuille est une « vue ») ;
    - Type illisible → convention documentée : la feuille est la première de chaque
      tableau de feuille (donc idx 0).
    """
    if visible is False:
        return True
    if vtype is not None:
        try:
            return int(vtype) == 1
        except (TypeError, ValueError):
            pass
    return idx == 0


def pick_model_path(cands, stem: str):
    """Meilleur candidat .sldprt/.sldasm : l'homonyme du plan d'abord, sinon le1er."""
    norm = [c for c in cands if c and str(c).lower().endswith((".sldprt", ".sldasm"))]
    if not norm:
        return None
    s = (stem or "").lower()
    for c in norm:
        if os.path.splitext(os.path.basename(str(c)))[0].lower() == s:
            return c
    return norm[0]


def same_stem_in_folder(folder: str, stem: str, listing):
    """Fichier .sldprt/.sldasm homonyme du plan dans son dossier (casse libre)."""
    s = (stem or "").lower()
    for name in listing or []:
        low = str(name).lower()
        if low.endswith((".sldprt", ".sldasm")) and os.path.splitext(str(name))[0].lower() == s:
            return os.path.join(folder, str(name))
    return None


# --------------------------------------------------------------------------- #
# FONCTIONS PURES (détection)                                                  #
# --------------------------------------------------------------------------- #

def analyze(dims: list[dict], features: list[dict], model_kind: str = "part") -> dict:
    """→ {surcotation: [...], manquantes: [...], infos: {...}} — pur, testable.

    dims:    [{name, view, value_m, pos, reference}]
    features: [{name, type, suppressed, dims: [FullName...]}]  (côté modèle)
    model_kind: "part" | "assembly" | "unknown" — nature du modèle référencé
    """
    findings_sur: list[dict] = []
    findings_man: list[dict] = []

    #1) cotes affichées plusieurs fois (même FullName, vues confondues)
    by_name: dict[str, list[str]] = {}
    for d in dims:
        by_name.setdefault(d["name"], []).append(d["view"])
    for name, views in sorted(by_name.items()):
        if len(views) > 1:
            findings_sur.append({
                "type": "doublon",
                "cote": name,
                "vues": views,
                "explication": f"cote affichée {len(views)} fois (redondance potentielle)",
            })

    #2) cotes de référence (non pilotes) : mesurent une géométrie déjà définie
    for d in dims:
        if d.get("reference"):
            findings_sur.append({
                "type": "reference",
                "cote": d["name"],
                "vue": d["view"],
                "valeur_mm": _mm(d["value_m"]),
                "explication": "cote de référence (non pilote) : redondante par nature",
            })

    #3) chaînes fermées possibles : dans une même vue, la somme de2 ou3 cotes
    #    vaut une autre cote (±0,01 mm) → surcotation candidate, à confirmer.
    per_view: dict[str, list[dict]] = {}
    for d in dims:
        if d["value_m"] > 1e-9:
            per_view.setdefault(d["view"], []).append(d)
    seen_pairs: set[tuple] = set()
    for view, items in sorted(per_view.items()):
        for total in items:
            others = [x for x in items if x is not total]
            for n_parts in (2, _PARTS_MAX):
                if len(others) < n_parts:
                    continue
                hit = None
                for combo in itertools.combinations(others, n_parts):
                    s = sum(c["value_m"] for c in combo)
                    if abs(s - total["value_m"]) <= _EPS_M:
                        hit = combo
                        break
                if hit is None:
                    continue
                key = (view, total["name"], tuple(sorted(c["name"] for c in hit)))
                if key in seen_pairs:
                    continue
                seen_pairs.add(key)
                findings_sur.append({
                    "type": "chaine_possible",
                    "vue": view,
                    "total": {"cote": total["name"], "valeur_mm": _mm(total["value_m"])},
                    "parties": [
                        {"cote": c["name"], "valeur_mm": _mm(c["value_m"])} for c in hit
                    ],
                    "explication": (
                        "somme de cotes = une autre cote de la même vue "
                        "(chaîne fermée possible — surcotation à confirmer)"
                    ),
                })
                break  # un résultat par total suffit

    #4) cotes du modèle absentes du plan (pièces uniquement) — COTE PAR COTE :
    #    une feature partiellement cotée (ex : Ø extérieur oublié alors que la
    #    profondeur est cotée) doit être signalée pour SA cote absente.
    if model_kind == "part":
        displayed = set(by_name)
        seen_absent: set[str] = set()
        for f in features:
            if f.get("suppressed") or f["type"] in _SKIP_FEATURE_TYPES:
                continue
            f_names: list[str] = []
            absent: list[dict] = []
            for d in f["dims"]:
                n = d["name"] if isinstance(d, dict) else d
                if not n:
                    continue
                if n not in f_names:
                    f_names.append(n)
                if n in displayed or n in seen_absent:
                    continue
                seen_absent.add(n)
                absent.append(d if isinstance(d, dict) else {"name": n, "value_mm": None})
            if not f_names or not absent:
                continue
            absent_names = [a["name"] for a in absent]
            valeurs = [a.get("value_mm") for a in absent if a.get("value_mm") is not None]
            findings_man.append({
                "feature": f["name"],
                "type_feature": f["type"],
                "cotes_modele": f_names,
                "cotes_absentes": absent_names,
                "valeurs_mm": valeurs,
                "norme": "ISO 129-1",   # présentation/complétude des cotes (vérifiée)
                "explication": (
                    "cote(s) du modèle absente(s) du plan : "
                    + ", ".join(absent_names)
                    + " (indispensable à la réalisation)"
                ),
            })

    infos = {
        "cotes_analysees": len(dims),
        "cotes_reference": sum(1 for d in dims if d.get("reference")),
        "features_analysees": len(features) if model_kind == "part" else 0,
    }
    if model_kind == "assembly":
        infos["note"] = "assemblage : cotes manquantes non analysées en v1"
    elif model_kind == "unknown":
        infos["note"] = "modèle référencé introuvable : cotes manquantes non analysées"
    return {"surcotation": findings_sur, "manquantes": findings_man,
            "infos": infos, "controle_visuel": _CONTROLE_VISUEL,
            "reserve": _RESERVE}


# --------------------------------------------------------------------------- #
# EXTRACTION COM                                                               #
# --------------------------------------------------------------------------- #

def _collect_via_annotations(view, vname: str, dims: list[dict],
                             plan_texts: list[str], want_notes: bool = True,
                             want_dims: bool = True) -> None:
    """Repli v16 : certaines vues (PyIDispatch nu) n'exposent ni GetDisplayDimensions
    ni GetNotes — on traverse les annotations (GetFirstAnnotation2 / GetNext2), la
    même API que la macro utilisateur qui fonctionne sur ces objets. Lève si la
    traversal échoue aussi."""
    ann = None
    last_err = ""
    for meth in ("GetFirstAnnotation2", "GetFirstAnnotation", "GetFirstAnnotation3"):
        try:
            ann = sw_get(view, meth)
            last_err = ""
            break
        except Exception as e:  # noqa: BLE001
            last_err = f"{meth}: {e}"
    if ann is None and last_err:
        raise SWError(f"traverse annotations impossible — {last_err}")
    guard = 0
    while ann is not None and guard < 500:
        guard += 1
        try:
            typeinfo.flag_methods(ann, "IAnnotation")
            try:
                atype = int(sw_get(ann, "GetType") or -1)
            except Exception:  # noqa: BLE001
                atype = -1
            spec = sw_get(ann, "GetSpecificAnnotation")
            if spec is None:
                ann = sw_get(ann, "GetNext2")
                continue
            # v25 : notes sur TOUS les types (le gate atype==2 ratait des notes ;
            # le préfixe [vue] garde la provenance → détection de redondance
            # « même appel sur deux vues » possible).
            if want_notes and len(plan_texts) < 80:
                try:
                    typeinfo.flag_methods(spec, "INote")
                    tx = str(sw_get(spec, "GetText") or "")
                    if tx.strip():
                        item = f"[{vname}] {tx}"
                        if item not in plan_texts:
                            plan_texts.append(item)
                except Exception:  # noqa: BLE001 — pas une note
                    pass
            if want_dims and atype in (1, -1):   # 1 = swAnnotationType_Dimension
                typeinfo.flag_methods(spec, "IDisplayDimension")
                try:
                    dim = sw_get(spec, "GetDimension2", 0) or sw_get(spec, "GetDimension")
                except Exception:  # noqa: BLE001
                    dim = None
                if dim is not None:
                    typeinfo.flag_methods(dim, "IDimension")
                    name = str(sw_get(dim, "FullName") or "")
                    if name:
                        try:
                            value = float(sw_get(dim, "GetSystemValue2", "") or 0.0)
                        except Exception:  # noqa: BLE001
                            value = 0.0
                        try:
                            reference = bool(sw_get(dim, "IsReference"))
                        except Exception:  # noqa: BLE001
                            reference = False
                        pos = None
                        try:
                            p = sw_get(ann, "GetPosition")
                            if p is not None and len(p) >= 2:
                                pos = [_mm(float(p[0])), _mm(float(p[1]))]
                        except Exception:  # noqa: BLE001
                            pos = None
                        dims.append({"name": name, "view": vname, "value_m": value,
                                     "pos": pos, "reference": reference})
        except Exception:  # noqa: BLE001 — annotation illisible : on enchaîne
            pass
        try:
            ann = sw_get(ann, "GetNext2")
        except Exception:  # noqa: BLE001
            break


def _scan_views(sheets, dims: list[dict], plan_texts: list[str],
                note_errs: list[str] | None = None) -> tuple[int, int, list[str], bool]:
    """Scanne une source de vues (liste de listes) → (n_views, errors, details, ok).
    ok = la source a rendu au moins une vue EXPLOITABLE (nom lisible ou cote)."""
    n_views = 0
    errors = 0
    details: list[str] = []
    before = len(dims)
    any_name = False
    for sheet in sheets:
        if sheet is None:
            continue
        for vi, view in enumerate(sheet):
            if view is None:
                continue
            # v12 : SANS flag IView, le late-binding résout GetDisplayDimensions en
            # entier (symptôme P15) → TypeError à l'itération → vue perdue en silence.
            try:
                typeinfo.flag_methods(view, "IView")
            except Exception:  # noqa: BLE001
                pass
            # v14 : le NOM d'une vue ne doit jamais faire échouer l'extraction.
            vname = "?"
            for _m in ("GetName2", "GetName", "Name"):
                try:
                    vname = str(sw_get(view, _m) or "")
                    if vname:
                        any_name = True
                        break
                except Exception:  # noqa: BLE001
                    continue
            try:
                try:
                    vtype = sw_get(view, "Type")
                except Exception:  # noqa: BLE001
                    vtype = None
                try:
                    visible = sw_get(view, "GetVisible")
                except Exception:  # noqa: BLE001
                    visible = None
                if skip_view(vi, vtype, visible):
                    continue
                n_views += 1
                # v14 : textes des notes du plan (repères M5, profondeurs…).
                notes_collected = False
                try:
                    got = sw_get(view, "GetNotes")
                    n_notes =0
                    for nt in (got or ()):
                        if nt is None or len(plan_texts) >= 80:
                            continue
                        typeinfo.flag_methods(nt, "INote")
                        tx = str(sw_get(nt, "GetText") or "")
                        if tx.strip():
                            item = f"[{vname}] {tx}"
                            if item not in plan_texts:
                                plan_texts.append(item)
                            n_notes += 1
                    notes_collected = True
                    if not n_notes and note_errs is not None and len(note_errs) < 6:
                        note_errs.append(
                            f"{vname}: GetNotes → {type(got).__name__} vide"
                        )
                except Exception as e:  # noqa: BLE001
                    if note_errs is not None and len(note_errs) < 6:
                        note_errs.append(f"{vname}: GetNotes {e}")
                # v26 : si AUCUNE note pour l'instant, on tente la traverse
                # d'annotations pour les notes — même quand les cotes marchent
                # (v25 : le walk n'était appelé qu'en repli cotes → notes jamais
                # collectées → textes_plan [] et redondance invisible).
                if not plan_texts and note_errs is not None and len(note_errs) < 6:
                    try:
                        _collect_via_annotations(view, vname, dims, plan_texts,
                                                 want_notes=True, want_dims=False)
                        if not plan_texts:
                            note_errs.append(
                                f"{vname}: traverse ok mais0 note (GetFirstAnnotation → None?)"
                            )
                    except Exception as e:  # noqa: BLE001
                        note_errs.append(f"{vname}: {e}")
                try:
                    arr = sw_get(view, "GetDisplayDimensions") or ()
                    if not isinstance(arr, (list, tuple)):
                        raise TypeError(f"GetDisplayDimensions → {type(arr).__name__} (flag IView ?)")
                except Exception as e_dims:
                    # v16 : repli traversal d'annotations (API de la macro utilisateur).
                    try:
                        _collect_via_annotations(view, vname, dims, plan_texts,
                                                 want_notes=not notes_collected)
                        arr = ()
                    except Exception as e_ann:
                        raise TypeError(
                            f"GetDisplayDimensions: {e_dims} | repli annotations: {e_ann}"
                        ) from e_ann
                for dd in arr:
                    if dd is None:
                        continue
                    try:
                        typeinfo.flag_methods(dd, "IDisplayDimension")
                        dim = sw_get(dd, "GetDimension2", 0) or sw_get(dd, "GetDimension")
                        if dim is None:
                            continue
                        typeinfo.flag_methods(dim, "IDimension")
                        name = str(sw_get(dim, "FullName") or "")
                        if not name:
                            continue
                        try:
                            value = float(sw_get(dim, "GetSystemValue2", "") or 0.0)
                        except Exception:  # noqa: BLE001
                            value = 0.0
                        try:
                            reference = bool(sw_get(dim, "IsReference"))
                        except Exception:  # noqa: BLE001
                            reference = False
                        pos = None
                        try:
                            ann = sw_get(dd, "GetAnnotation")
                            if ann is not None:
                                typeinfo.flag_methods(ann, "IAnnotation")
                                p = sw_get(ann, "GetPosition")
                                if p is not None and len(p) >= 2:
                                    pos = [_mm(float(p[0])), _mm(float(p[1]))]
                        except Exception:  # noqa: BLE001
                            pos = None
                        dims.append({
                            "name": name, "view": vname, "value_m": value,
                            "pos": pos, "reference": reference,
                        })
                    except Exception:  # noqa: BLE001
                        errors += 1
            except Exception as e:  # noqa: BLE001
                errors += 1
                if len(details) < 6:
                    details.append(f"{vname} : {e}")
    ok = len(dims) > before or any_name
    return n_views, errors, details, ok


def _lecture_bloquee(infos: dict) -> bool:
    """v20 : le plan ne livre aucune cote pilote (0 cote, ou100% référence)."""
    n = int(infos.get("cotes_analysees") or 0)
    refs = int(infos.get("cotes_reference") or 0)
    return n == 0 or (n > 0 and refs == n)


def _detail_cotes_vides(report: dict, features: list, feat_stats: dict) -> None:
    """v22 : ajout SÛR du détail « 0 cotes lues ».

    analyze() ne crée `erreurs_detail` QUE si l'extraction a livré des erreurs ;
    extraction propre → clé absente → le `report[...].append` direct levait
    KeyError 'erreurs_detail' (run v21 — TOOL_FAILED). setdefault corrige."""
    if not features:
        return
    if any(f.get("dims") for f in features):
        return
    details = report.setdefault("erreurs_detail", [])
    if len(details) >= 6:
        return
    dd_lues = int(feat_stats.get("dd_lues", 0) or 0)
    if dd_lues:
        cause = (f"GetFirstDisplayDimension rendu sur {dd_lues} features mais "
                 "GetDimension2/GetDimension n'a rien livré")
    else:
        cause = "GetFirstDisplayDimension vide partout"
    details.append(
        f"cotes modèle :0/{len(features)} lues — {cause} "
        f"(sonde dd: {feat_stats}) — repli EquationMgr "
        f"{'actif' if any(f.get('type') == 'equations' for f in features) else 'sans effet'}"
    )


def conseil_croquis(infos: dict, editing: bool) -> str:
    """v20 : avertissement honnête quand l'audit est PARTIEL.

    - édition de croquis VÉRIFIÉe (flag validé par probe segments/nom) → Échap ;
    - aucune édition détectée mais cotes illisibles → on n'invente pas de
    « croquis en édition » : on décrit le symptôme (cf. run v19 où
    editing_sketch était un faux positif sur session propre)."""
    if not _lecture_bloquee(infos):
        return ""
    if editing:
        return ("⚠️ Édition de croquis active : SolidWorks verrouille les cotes — "
                "audit PARTIEL (cotes pilotes et manquantes illisibles). Quitte "
                "l'édition (Échap) puis relance l'audit.")
    return ("⚠️ Les cotes ne se lisent pas (aucune cote pilote : document verrouillé "
            "ou état d'édition résiduel) alors qu'aucune édition n'est confirmée — "
            "audit PARTIEL. Ferme le plan ET la pièce, rouvre-les, puis relance.")


def _collect_dims(draw, note_errs: list[str] | None = None) -> tuple[list[dict], int, int, list[str], list[str], str]:
    """→ (dims, nb_vues, nb_erreurs, détails, textes_notes, source).

    v17 : chaîne de sources — sur certaines machines (SW2023, Pièce33) le
    draw.GetViews() historique rend des PyIDispatch NUS sans aucun membre
    (GetName2/GetDisplayDimensions/GetFirstAnnotation2 absents), alors que
    GetCurrentSheet().GetViews() — le chemin exact de list_drawing_views, qui
    NOMME bien les13 vues en live — fonctionne. On tente dans l'ordre :
    feuille courante → GetViews (autres feuilles) → GetFirstView/GetNextView
    (liste chaînée, API de la macro utilisateur)."""
    dims: list[dict] = []
    plan_texts: list[str] = []
    n_views = 0
    errors = 0
    details: list[str] = []

    def src_current():
        cs = sw_get(draw, "GetCurrentSheet")
        if cs is None:
            return []
        return [list(sw_get(cs, "GetViews") or ())]

    def src_getviews():
        return [list(s) for s in (sw_get(draw, "GetViews") or ()) if s is not None]

    def src_linked():
        out = []
        v = sw_get(draw, "GetFirstView")
        guard = 0
        while v is not None and guard < 100:
            guard += 1
            out.append(v)
            v = sw_get(v, "GetNextView")
        return [out]

    sources = (
        ("feuille courante", src_current),
        ("GetViews", src_getviews),
        ("GetFirstView", src_linked),
    )
    chosen_source = "aucune"
    for i, (label, get) in enumerate(sources):
        try:
            sheets = get()
        except Exception:  # noqa: BLE001
            sheets = []
        if not sheets or not any(s for s in sheets if s):
            continue
        nv, er, det, ok = _scan_views(sheets, dims, plan_texts, note_errs)
        if ok:
            n_views, errors, details = nv, er, det
            chosen_source = label
            # multi-feuilles : les sources suivantes ne servent qu'à d'éventuelles
            # AUTRES feuilles — on fusionne leurs cotes (dé-doublonnées ensuite)
            # sans retenir leurs erreurs (vues redondantes déjà couvertes).
            for _label2, get2 in sources[i + 1:]:
                try:
                    s2 = get2()
                except Exception:  # noqa: BLE001
                    s2 = []
                if s2 and any(s for s in s2 if s):
                    _scan_views(s2, dims, plan_texts, note_errs)
            break
        n_views = nv
        errors += er
        details.extend(det)
    if chosen_source == "aucune" and not details:
        errors = max(errors, 1)
        details.append("aucune source de vues exploitable (feuille courante, GetViews, GetFirstView)")

    # dé-doublonnage : une même vue/cote atteinte par plusieurs sources
    seen: set = set()
    uniq_dims = []
    for d in dims:
        if d["name"] not in seen:
            seen.add(d["name"])
            uniq_dims.append(d)
    dims[:] = uniq_dims
    seen_t: set = set()
    uniq_texts = []
    for tx in plan_texts:
        if tx not in seen_t:
            seen_t.add(tx)
            uniq_texts.append(tx)
    plan_texts[:] = uniq_texts
    return dims, n_views, errors, details[:6], plan_texts, chosen_source


def _params_from_equations(model) -> list[dict]:
    """v21 : repli quand GetFirstDisplayDimension est vide sur TOUTES les features
    (état SW non résolu — cf. run v20 :0/153). L'EquationMgr liste les paramètres
    de cotes du modèle (D1@Sketch1 = …) : noms + valeurs (via Parameter.SystemValue,
    en mètres) — matière suffisante pour le comparatif plan ↔ modèle."""
    out: list[dict] = []
    try:
        em = sw_get(model, "GetEquationMgr")
        if em is None:
            return out
        n = int(sw_get(em, "GetCount") or 0)
    except Exception:  # noqa: BLE001
        return out
    for i in range(min(n, 500)):
        try:
            eq = str(sw_get(em, "GetEquation", i) or "")
            if "=" not in eq:
                continue
            name, _, _val = eq.partition("=")
            name = name.strip().strip('"')
            if "@" not in name:
                continue
            vmm = None
            try:
                prm = sw_get(model, "Parameter", name)
                if prm is not None:
                    vmm = _mm(float(sw_get(prm, "SystemValue") or 0.0))
            except Exception:  # noqa: BLE001
                vmm = None
            out.append({"name": name, "value_mm": vmm})
        except Exception:  # noqa: BLE001
            continue
    return out


_VBS_DIAG = r"""
Option Explicit
Dim sw, m, fso, out, path
path = "{path}"
Set sw = GetObject(, "SldWorks.Application")
Set m = sw.ActiveDoc
Set fso = CreateObject("Scripting.FileSystemObject")
Set out = fso.CreateTextFile(path, True)
If m Is Nothing Then
  out.WriteLine "ERR|no active doc"
  out.Close
  WScript.Quit 0
End If
On Error Resume Next
' --- propriétés custom du document (cartouche = props du .slddrw) ---
Dim cpm, names, i, nm, raw, res, t_nm
Err.Clear
Set cpm = m.Extension.CustomPropertyManager("")
names = cpm.GetNames
If Err.Number = 0 Then
  If Not IsEmpty(names) Then
    out.WriteLine "DBG|doc|arr=" & TypeName(names)
    For Each nm In names
      Err.Clear
      res = ""
      If IsNull(nm) Or IsEmpty(nm) Then
        out.WriteLine "PROP||"
      Else
        t_nm = CStr(nm)
        out.WriteLine "DBG|doc|tn=" & TypeName(nm) & "|nm=" & t_nm
        cpm.Get3 t_nm, False, raw, res
        If Err.Number = 0 Then
          out.WriteLine "PROP|" & t_nm & "|" & res
        Else
          out.WriteLine "PROP|" & t_nm & "|"
        End If
      End If
      Err.Clear
    Next
  End If
End If
Err.Clear
' --- proprietes des FEUILLES (certains cartouches y vivent, Treatment !) ---
Dim sNames, si, cpmS, namesS, snm, sraw, sres, t_snm
Err.Clear
sNames = m.GetSheetNames
If Err.Number = 0 Then
  If Not IsEmpty(sNames) Then
    For si = LBound(sNames) To UBound(sNames)
      Err.Clear
      Set cpmS = m.Extension.CustomPropertyManager(CStr(sNames(si)))
      If Err.Number = 0 Then
        If Not cpmS Is Nothing Then
          namesS = cpmS.GetNames
          If Err.Number = 0 Then
            If Not IsEmpty(namesS) Then
              out.WriteLine "DBG|feuille|arr=" & TypeName(namesS)
              For Each snm In namesS
                Err.Clear
                sres = ""
                If IsNull(snm) Or IsEmpty(snm) Then
                  out.WriteLine "SPROP|" & CStr(sNames(si)) & "||"
                Else
                  t_snm = CStr(snm)
                  out.WriteLine "DBG|feuille|tn=" & TypeName(snm) & "|nm=" & t_snm
                  cpmS.Get3 t_snm, False, sraw, sres
                  If Err.Number = 0 Then
                    out.WriteLine "SPROP|" & CStr(sNames(si)) & "|" & t_snm & "|" & sres
                  Else
                    out.WriteLine "SPROP|" & CStr(sNames(si)) & "|" & t_snm & "|"
                  End If
                End If
                Err.Clear
              Next
            End If
          End If
        End If
      End If
      Err.Clear
    Next
  End If
End If
Err.Clear
' --- proprietes de la configuration active (Matériau y vit) ---
Dim cm, ac, cfgName, cpmCfg, namesCfg
Err.Clear
Set cm = m.ConfigurationManager
Set ac = cm.ActiveConfiguration
cfgName = ""
If Err.Number = 0 Then cfgName = ac.Name
Err.Clear
If cfgName <> "" Then
  Set cpmCfg = m.Extension.CustomPropertyManager(cfgName)
  If Err.Number = 0 Then
    If Not cpmCfg Is Nothing Then
      namesCfg = cpmCfg.GetNames
      If Err.Number = 0 Then
        If Not IsEmpty(namesCfg) Then
          out.WriteLine "DBG|cfg|arr=" & TypeName(namesCfg)
          For Each nm In namesCfg
            Err.Clear
            res = ""
            If IsNull(nm) Or IsEmpty(nm) Then
              out.WriteLine "PROP||"
            Else
              t_nm = CStr(nm)
              out.WriteLine "DBG|cfg|tn=" & TypeName(nm) & "|nm=" & t_nm
              cpmCfg.Get3 t_nm, False, raw, res
              If Err.Number = 0 Then
                out.WriteLine "PROP|" & t_nm & "|" & res
              Else
                out.WriteLine "PROP|" & t_nm & "|"
              End If
            End If
            Err.Clear
          Next
        End If
      End If
    End If
  End If
End If
Err.Clear
' --- proprietes de la PIECE (Matériau vit en configuration de la piece ;
'     le scan ci-dessus ne voit que le dessin) ---
Dim partPath, partDoc, drawTitle, openedPart, cpmP, namesP, cfgP, acP, cpmPC, namesPC, nP, sysE, nVals
partPath = "{partpath}"
openedPart = False
nP = 0
Set partDoc = Nothing
If partPath <> "" Then
  Err.Clear
  Set partDoc = sw.GetOpenDocumentByName(partPath)
  Err.Clear
  If partDoc Is Nothing Then
    Err.Clear
    Set partDoc = sw.OpenDoc(partPath, 1)
    If Err.Number = 0 Then openedPart = True
    Err.Clear
  End If
  If Not partDoc Is Nothing Then
    Err.Clear
    Set cpmP = partDoc.Extension.CustomPropertyManager("")
    namesP = cpmP.GetNames
    If Err.Number = 0 Then
      If Not IsEmpty(namesP) Then
        out.WriteLine "DBG|piece|arr=" & TypeName(namesP)
        For Each nm In namesP
          Err.Clear
          res = ""
          If IsNull(nm) Or IsEmpty(nm) Then
            out.WriteLine "PPROP||"
          Else
            t_nm = CStr(nm)
            out.WriteLine "DBG|piece|tn=" & TypeName(nm) & "|nm=" & t_nm
            cpmP.Get3 t_nm, False, raw, res
            If Err.Number = 0 Then
              If res <> "" Then nVals = nVals + 1
              out.WriteLine "PPROP|" & t_nm & "|" & res
            Else
              out.WriteLine "PPROP|" & t_nm & "|"
            End If
          End If
          nP = nP + 1
          Err.Clear
        Next
      End If
    End If
    Err.Clear
    cfgP = ""
    Set acP = Nothing
    Err.Clear
    Set acP = partDoc.ConfigurationManager.ActiveConfiguration
    If Err.Number = 0 Then cfgP = acP.Name
    Err.Clear
    If cfgP <> "" Then
      Set cpmPC = partDoc.Extension.CustomPropertyManager(cfgP)
      If Err.Number = 0 Then
        If Not cpmPC Is Nothing Then
          namesPC = cpmPC.GetNames
          If Err.Number = 0 Then
            If Not IsEmpty(namesPC) Then
              out.WriteLine "DBG|piececfg|arr=" & TypeName(namesPC)
              For Each nm In namesPC
                Err.Clear
                res = ""
                If IsNull(nm) Or IsEmpty(nm) Then
                  out.WriteLine "PPROP||"
                Else
                  t_nm = CStr(nm)
                  out.WriteLine "DBG|piececfg|tn=" & TypeName(nm) & "|nm=" & t_nm
                  cpmPC.Get3 t_nm, False, raw, res
                  If Err.Number = 0 Then
                    If res <> "" Then nVals = nVals + 1
                    out.WriteLine "PPROP|" & t_nm & "|" & res
                  Else
                    out.WriteLine "PPROP|" & t_nm & "|"
                  End If
                End If
                nP = nP + 1
                Err.Clear
              Next
            End If
          End If
        End If
      End If
    End If
    Err.Clear
    ' --- v43 (idée utilisateur) : matériau de l'ARBRE — props SYSTÈMES
    '     SW-Matériau[ @config ] : GetNames ne les liste PAS, la prop
    '     custom « Matériau » est vide (run v41). v42 muet en cas d'échec →
    '     v43 : DBG À CHAQUE tentative (err/len = nom faux vs valeur vide)
    '     + repli Get2 quand Get3 rend vide.
    out.WriteLine "DBG|piece|vals=" & nVals & "/" & nP
    For Each sysE In Array("SW-Matériau", "SW-Material")
      t_nm = CStr(sysE)
      If Not cpmP Is Nothing Then
        res = ""
        cpmP.Get3 t_nm, False, raw, res
        out.WriteLine "DBG|sys|p3|" & t_nm & "|e" & Err.Number & "|l" & Len(res)
        If res = "" Then
          Err.Clear
          res = ""
          cpmP.Get2 t_nm, False, res
          out.WriteLine "DBG|sys|p2|" & t_nm & "|e" & Err.Number & "|l" & Len(res)
        End If
        If Err.Number = 0 And res <> "" Then
          out.WriteLine "PPROP|" & t_nm & "|" & res
          nP = nP + 1
        End If
        Err.Clear
      End If
      If Not cpmPC Is Nothing Then
        res = ""
        cpmPC.Get3 t_nm, False, raw, res
        out.WriteLine "DBG|sys|c3|" & t_nm & "|e" & Err.Number & "|l" & Len(res)
        If res = "" Then
          Err.Clear
          res = ""
          cpmPC.Get2 t_nm, False, res
          out.WriteLine "DBG|sys|c2|" & t_nm & "|e" & Err.Number & "|l" & Len(res)
        End If
        If Err.Number = 0 And res <> "" Then
          out.WriteLine "PPROP|" & t_nm & "|" & res
          nP = nP + 1
        End If
        Err.Clear
      End If
      If cfgP <> "" Then
        t_nm = "SW-Matériau@" & cfgP
        res = ""
        If Not cpmP Is Nothing Then
          cpmP.Get3 t_nm, False, raw, res
          out.WriteLine "DBG|sys|p3a|" & t_nm & "|e" & Err.Number & "|l" & Len(res)
          If Err.Number = 0 And res <> "" Then
            out.WriteLine "PPROP|" & t_nm & "|" & res
            nP = nP + 1
          End If
          Err.Clear
        End If
        t_nm = "SW-Material@" & cfgP
        res = ""
        If Not cpmP Is Nothing Then
          cpmP.Get3 t_nm, False, raw, res
          out.WriteLine "DBG|sys|p3a|" & t_nm & "|e" & Err.Number & "|l" & Len(res)
          If Err.Number = 0 And res <> "" Then
            out.WriteLine "PPROP|" & t_nm & "|" & res
            nP = nP + 1
          End If
          Err.Clear
        End If
      End If
    Next
    If openedPart Then
      Err.Clear
      drawTitle = m.GetTitle
      If InStrRev(drawTitle, ".") > 1 Then drawTitle = Left(drawTitle, InStrRev(drawTitle, ".") - 1)
      sw.ActivateDoc drawTitle
      Err.Clear
    End If
    If nP > 0 Then
      out.WriteLine "PARTOK|" & nP & " props, cfg=" & cfgP
    Else
      out.WriteLine "PARTFAIL|0 propriété lue (cfg=" & cfgP & ")"
    End If
  Else
    out.WriteLine "PARTFAIL|doc introuvable: " & partPath
  End If
Else
  out.WriteLine "PARTFAIL|chemin pièce absent"
End If
Err.Clear
' --- annotations du document ---
Call WalkAnns(m, "(doc)", out)
' --- vues : notes, annotations, textes de cotes ---
Dim sheets, r, c, v
Err.Clear
sheets = m.GetViews
If Err.Number = 0 Then
  For r = LBound(sheets, 1) To UBound(sheets, 1)
    For c = LBound(sheets, 2) To UBound(sheets, 2)
      Set v = sheets(r, c)
      If Not v Is Nothing Then
        Call WalkView(v, out)
      End If
    Next
  Next
End If
out.WriteLine "END|ok"
out.Close
Sub WalkView(v, out)
  Dim vname, notes, j, nt, dds, k, dd, txt, vscl
  Err.Clear
  vname = v.Name
  Err.Clear
  vscl = v.Scale
  If Err.Number = 0 Then out.WriteLine "VSCALE|" & vname & "|" & CStr(vscl)
  Err.Clear
  notes = v.GetNotes
  If Err.Number = 0 Then
    If Not IsEmpty(notes) Then
      For j = LBound(notes) To UBound(notes)
        Set nt = notes(j)
        If Not nt Is Nothing Then
          Err.Clear
          txt = nt.GetText
          If Err.Number = 0 Then
            If Len(Trim(txt)) > 0 Then out.WriteLine "NOTE|" & vname & "|" & txt
          End If
          Err.Clear
        End If
      Next
    End If
  End If
  Err.Clear
  Call WalkAnns(v, vname, out)
  Err.Clear
  dds = v.GetDisplayDimensions
  If Err.Number = 0 Then
    If Not IsEmpty(dds) Then
      For k = LBound(dds) To UBound(dds)
        Set dd = dds(k)
        If Not dd Is Nothing Then
          Err.Clear
          txt = dd.GetText
          If Err.Number = 0 Then
            If Len(Trim(txt)) > 0 Then out.WriteLine "DDTEXT|" & vname & "|" & txt
          End If
          Err.Clear
        End If
      Next
    End If
  End If
  Err.Clear
End Sub
Sub WalkAnns(host, hname, out)
  Dim ann, spec, txt, tn
  Err.Clear
  Set ann = host.GetFirstAnnotation2
  If Err.Number <> 0 Then
    Err.Clear
    Set ann = host.GetFirstAnnotation
  End If
  Err.Clear
  Do While Not ann Is Nothing
    Err.Clear
    tn = ""
    tn = ann.GetTypeName2
    If Err.Number <> 0 Then tn = CStr(ann.GetType)
    Err.Clear
    Set spec = ann.GetSpecificAnnotation
    Err.Clear
    txt = ""
    txt = spec.GetText
    If Err.Number = 0 Then
      If Len(Trim(txt)) > 0 Then out.WriteLine "NOTE|" & hname & "|" & txt
    End If
    Err.Clear
    out.WriteLine "ANN|" & hname & "|" & tn
    Set ann = ann.GetNext2
    If Err.Number <> 0 Then Exit Do
    Err.Clear
  Loop
  Err.Clear
End Sub
"""


def _write_vbs(path: str, script: str) -> None:
    """v34 : cscript lit les .vbs en ANSI (codepage système, fr = cp1252).
    Écrire en UTF-8 mojibakait les chemins non-ASCII (« pièce » → « piÃ¨ce »)
    et GetOpenDocumentByName échouait — run v33 : PARTFAIL doc introuvable."""
    with open(path, "w", encoding="cp1252", errors="replace") as fh:
        fh.write(script)


def _vbs_arr(names) -> str:
    """v37 : literal VBS Array() depuis une liste python — les noms sont lus
    côté PYTHON (GetNames python = prouvé, modele_ref), VBS ne fait que Get3.
    Fin des tableaux COM VBS dont l'itération rendait vide/peu d'éléments."""
    return "Array(" + ", ".join('"' + str(n).replace('"', '""') + '"'
                                for n in names) + ")"


def _vbs_script(ref_diag: dict, out_path: str) -> str:
    """v33 : construit le VBS de diagnostic. Le chemin de la PIÈCE est injecté
    BRUT (anti-slashs simples) — GetOpenDocumentByName compare les chemins
    littéralement ; le doublage copié du fichier de sortie cassait la recherche
    (run v32 : bloc pièce =0 prop, « VBS ok:2 props » = dessin seul)."""
    part_vbs = str((ref_diag or {}).get("chemin") or "").replace('"', '""')
    script = (_VBS_DIAG
              .replace("{partpath}", part_vbs)
              .replace("{path}", out_path.replace("\\", "\\\\")))
    # v37 : noms fournis par python → on remplace les GetNames VBS (fallback
    # conservé quand la lecture python a échoué = None)
    noms = (ref_diag or {}).get("vbs_noms") or {}
    swaps = (("names = cpm.GetNames", "doc"),
             ("namesCfg = cpmCfg.GetNames", "cfg"),
             ("namesP = cpmP.GetNames", "pdoc"),
             ("namesPC = cpmPC.GetNames", "pcfg"))
    for old_line, key in swaps:
        if isinstance(noms.get(key), list):
            script = script.replace(old_line, old_line.split(" = ")[0]
                                    + " = " + _vbs_arr(noms[key]))
    if isinstance(noms.get("feuilles"), dict) and noms["feuilles"]:
        script = script.replace(
            "sNames = m.GetSheetNames",
            "sNames = " + _vbs_arr(list(noms["feuilles"])))
        cases = "\n".join(
            f'  Case "{s.replace(chr(34), chr(34) * 2)}": namesS = {_vbs_arr(v)}'
            for s, v in noms["feuilles"].items())
        script = script.replace(
            "namesS = cpmS.GetNames",
            "Select Case CStr(sNames(si))\n" + cases
            + "\n  Case Else: namesS = cpmS.GetNames\nEnd Select")
    return script


def _vbs_enrich(plan_texts: list[str], ref_diag: dict) -> str:
    """v29 : extraction par VBScript via cscript (l'environnement de la macro
    utilisateur — là où l'API COM python rend None). Lecture seule : propriétés
    du document actif, notes, textes de cotes, types d'annotations.
    Retourne un résumé diagnostic (toujours, même en échec)."""
    import subprocess
    import tempfile
    try:
        d = tempfile.mkdtemp(prefix="swdiag_")
        vbs = os.path.join(d, "diag.vbs")
        out = os.path.join(d, "out.txt")
        _write_vbs(vbs, _vbs_script(ref_diag, out))
        proc = subprocess.run(
            ["cscript", "//NoLogo", "//B", vbs],
            capture_output=True, timeout=20,
        )
        if not os.path.exists(out):
            err = (proc.stderr or b"")[:200].decode("cp1252", "replace")
            return f"VBS: pas de sortie ({err or 'code ' + str(proc.returncode)})"
        lines = open(out, encoding="cp1252", errors="replace").read().splitlines()
        n_note = n_prop = n_ann = n_dd = 0
        mat_here = None
        part_diag = ""
        brut: list[str] = []
        dbg: list[str] = []
        ann_types: dict[str, int] = {}
        all_texts: list[str] = []
        for ln in lines:
            parts = ln.split("|", 3)
            if len(parts) < 2:
                continue
            kind = parts[0]
            if kind == "VSCALE" and len(parts) == 3:
                try:
                    ref_diag.setdefault("echelle_vues", {})[parts[1]] = float(
                        parts[2].strip().replace(",", "."))
                except ValueError:
                    pass
            elif kind in ("PROP", "PPROP", "SPROP") and len(brut) < 3:
                # échantillon brut — la preuve terrain (v35 : {"": ""} = nm vidé)
                brut.append(ln[:100])
            elif kind == "DBG" and len(dbg) < 14:
                # TypeName/éléments lus — la vérité sur For Each (v36)
                dbg.append(ln[:120])
            if kind == "PROP" and len(parts) == 3:
                n_prop += 1
                nm, val = parts[1], parts[2].strip()
                if nm and not val.startswith("<") and "@" not in val:
                    # v31 : on stocke aussi les props vides — « scanné mais
                    # vide » reste visible dans props_plan (comptage honnête).
                    ref_diag.setdefault("props_plan", {})[nm] = val
                    if not mat_here and val and re.search(
                            r"mat.r|material", nm, re.I):
                        mat_here = val
            elif kind == "NOTE" and len(parts) == 3:
                n_note += 1
                all_texts.append(parts[2])
                item = f"[{parts[1]}] {parts[2]}"
                if item not in plan_texts and len(plan_texts) < 80:
                    plan_texts.append(item)
            elif kind == "DDTEXT" and len(parts) == 3:
                n_dd += 1
                all_texts.append(parts[2])
                item = f"[{parts[1]}] {parts[2]}"
                if item not in plan_texts and len(plan_texts) < 80:
                    plan_texts.append(item)
            elif kind == "ANN" and len(parts) == 3:
                n_ann += 1
                tn = parts[2].strip() or "?"
                ann_types[tn] = ann_types.get(tn, 0) + 1
            elif kind == "PPROP" and len(parts) == 3 and parts[1]:
                # props de la PIÈCE (v34 : distinctes du dessin) — clé vide = garbage
                ref_diag.setdefault("props_piece", {})[parts[1]] = parts[2].strip()
                if not mat_here and parts[2].strip() and re.search(
                        r"mat.r|material", parts[1], re.I):
                    mat_here = parts[2].strip()
            elif kind == "SPROP" and len(parts) == 4 and parts[2]:
                # props de FEUILLE (cartouche lié à la feuille — piègé v34)
                ref_diag.setdefault("props_feuille", {}).setdefault(
                    parts[1], {})[parts[2]] = parts[3].strip()
                if not mat_here and parts[3].strip() and re.search(
                        r"mat.r|material", parts[2], re.I):
                    mat_here = parts[3].strip()
            elif kind == "PARTOK":
                part_diag = f" | pièce: {parts[1] if len(parts) > 1 else 'ok'}"
            elif kind == "PARTFAIL":
                part_diag = f" | pièce: ÉCHEC ({parts[1] if len(parts) > 1 else '?'})"
            elif kind == "ERR":
                return f"VBS: {parts[1]}"
        if mat_here:
            ref_diag["matiere_plan"] = mat_here
        if ann_types:
            ref_diag["ann_types"] = dict(sorted(ann_types.items(),
                                                key=lambda kv: -kv[1])[:12])
        if all_texts:
            ref_diag["symboles"] = _symboles_des_textes(all_texts)
        # v37 : diagnostics dans ref_diag (le résumé reste COURT — l'UI
        # tronque la fin du JSON, les preuves doivent être en TÊTE de
        # erreurs_detail, pas à la fin d'une longue chaîne)
        if brut:
            ref_diag["vbs_brut"] = brut
        if dbg:
            ref_diag["vbs_dbg"] = dbg
        # v43 : combien de textes ont été collectés (matière « dans les
        # textes du plan » ne prouve rien si0 note collectée)
        ref_diag["vbs_txt"] = f"{n_note}notes/{n_dd}dd/{n_ann}ann" 
        return (f"VBS ok: {n_prop} props, {n_note} notes, {n_dd} textes cote, "
                f"{n_ann} annotations{part_diag}"
                + (f", types: {ref_diag['ann_types']}" if ann_types else ""))
    except subprocess.TimeoutExpired:
        return "VBS: timeout20s"
    except Exception as e:  # noqa: BLE001
        return f"VBS: {e}"


def _matiere_from_model(ref) -> tuple[str | None, str]:
    """v26 : matière STRUCTURELLE depuis la pièce référencée (champ image lu
    « vide » à tort). Retourne (valeur, diagnostic) — le diagnostic est exposé
    dans modele_ref pour ne plus diagnostiquer en aveugle (run v25 : échec
    silencieux → override non déclenché)."""
    if ref is None:
        return None, "aucune pièce référencée"
    errs: list[str] = []
    try:
        v = sw_get(ref, "Material")
        if isinstance(v, str) and v.strip() and not v.strip().startswith("<"):
            return v.strip(), "propriété Material"
    except Exception as e:  # noqa: BLE001
        errs.append(f"Material: {e}")
    try:
        ext = sw_get(ref, "Extension")
        cpm = sw_get(ext, "CustomPropertyManager", "") if ext is not None else None
        if cpm is None:
            errs.append("CustomPropertyManager absent")
        else:
            names: list[str] = []
            try:
                # v28 : sw_get gère le cas « méthode zero-arg déjà invoquée en
                # property » (tuple) — l'appel direct cpm.GetNames() levait
                # « 'tuple' object is not callable » (run v27).
                r = sw_get(cpm, "GetNames")
                if isinstance(r, (list, tuple)):
                    names = [str(x) for x in r]
                elif isinstance(r, str) and r.strip():
                    names = [r]
            except Exception as e:  # noqa: BLE001
                errs.append(f"GetNames: {e}")
            # v27 : on balaye TOUS les noms (SW FR = « Matériau » possible) et on
            # garde l'échantillon de noms dans le diagnostic pour cibler au run+1.
            mat_like = [n for n in names
                        if re.search(r"mat.r|material|matter|stoff", n, re.I)]
            get3_err = ""
            for nm in dict.fromkeys(("Material", "Matière", "Matiere",
                                     "Matériau", *mat_like, *names)):
                try:
                    r = sw_get(cpm, "Get3", nm, False, "", "")
                    if isinstance(r, tuple):
                        # (retval, val, resolved) : retenir la valeur SANS « @ »
                        # ni guillemets (l'expression brute = « SW-Matériau@… »)
                        cands = [x for x in r if isinstance(x, str) and x.strip()
                                 and not x.strip().startswith("<")]
                        cands.sort(key=lambda s: ("@" in s or s.startswith('"')), )
                        if cands:
                            return cands[0].strip().strip('"'), f"propriété custom « {nm} »"
                    elif isinstance(r, str) and r.strip() and not r.startswith("<"):
                        return r.strip().strip('"'), f"propriété custom « {nm} »"
                except Exception as e:  # noqa: BLE001
                    if not get3_err:
                        get3_err = f"Get3({nm}): {e}"
                    continue
            sample = ", ".join(names[:15]) or "aucune"
            errs.append(f"props [{sample}] : aucune valeur matière"
                        + (f" ({get3_err})" if get3_err else ""))
    except Exception as e:  # noqa: BLE001
        errs.append(f"Extension/CPM: {e}")
    # v31 : propriétés de la CONFIGURATION active — la capture utilisateur
    # montre Matériau dans l'onglet « Propriétés de la configuration »
    # (expression « SW-Matériau@De base@… »), le scan doc seul rend « vide ».
    cfg_name = ""
    try:
        cfg = sw_get(sw_get(ref, "ConfigurationManager"), "ActiveConfiguration")
        cfg_name = str(sw_get(cfg, "Name") or "")
    except Exception as e:  # noqa: BLE001
        errs.append(f"config active: {type(e).__name__}")
    if cfg_name:
        try:
            ext2 = sw_get(ref, "Extension")
            cpm2 = (sw_get(ext2, "CustomPropertyManager", cfg_name)
                    if ext2 is not None else None)
            if cpm2 is not None:
                r = sw_get(cpm2, "GetNames")
                nms = ([str(x) for x in r] if isinstance(r, (list, tuple))
                       else [r] if isinstance(r, str) and r.strip() else [])
                mat_like = [n for n in nms
                            if re.search(r"mat.r|material|matter|stoff", n, re.I)]
                for nm in dict.fromkeys(("Material", "Matière", "Matiere",
                                         "Matériau", *mat_like, *nms)):
                    try:
                        r2 = sw_get(cpm2, "Get3", nm, False, "", "")
                        if isinstance(r2, tuple):
                            cands = [x for x in r2 if isinstance(x, str)
                                     and x.strip()
                                     and not x.strip().startswith("<")]
                            cands.sort(key=lambda s: ("@" in s
                                                      or s.startswith('"')))
                            if cands:
                                return (cands[0].strip().strip('"'),
                                        f"config « {cfg_name} » « {nm} »")
                        elif (isinstance(r2, str) and r2.strip()
                              and not r2.startswith("<")):
                            return (r2.strip().strip('"'),
                                    f"config « {cfg_name} » « {nm} »")
                    except Exception as e:  # noqa: BLE001
                        errs.append(f"Get3 cfg {nm}: {e}")
        except Exception as e:  # noqa: BLE001
            errs.append(f"config CPM: {type(e).__name__}: {e}")
    return None, " | ".join(errs) or "inconnu"


_MATERIAL_TOKENS = (
    "POM", "PA6", "PA66", "PA12", "PEEK", "PTFE", "PEHD", "PE1000", "ABS",
    "PMMA", "PC ", "POM-C", "POM C", "Acier", "Inox", "Aluminium", "Alu ",
    "Laiton", "Bronze", "Fonte", "PVC", "PEI", "PPSU",
)


def _symboles_des_textes(texts: list[str]) -> dict:
    """v30 : lecture STRUCTURELLE des symboles dans les textes de cotes/notes —
    Ø présent/absent tranché sans l'image (run v29 : le visionnel a déclaré
    « Ø coté » à tort)."""
    dia = sum(1 for t in texts if ("Ø" in t or "⌀" in t))
    threads = sorted({m.group(0).replace(" ", "").replace("×", "x").replace(",", ".")
                      for t in texts for m in _THREAD_RE.finditer(t)})
    return {"diameter": dia, "filetage": threads}


def _matiere_dans_textes(plan_texts: list[str]) -> str | None:
    """v26 : repli quand la propriété Material échoue — la matière figure
    presque toujours dans une note du cartouche."""
    for item in plan_texts:
        tx = item.partition("] ")[2] if "] " in item else item
        up = tx.upper()
        for tok in _MATERIAL_TOKENS:
            if tok.upper().strip() in up:
                return tok.strip()
    return None


_THREAD_RE = re.compile(r"M\s?\d+(?:[.,]\d+)?(?:\s?[x×*]\s?\d+(?:[.,]\d+)?)?", re.I)


def _redondance_appels(plan_texts: list[str]) -> list[dict]:
    """v25 : même appel de filetage (ex. M5x0,8) noté sur ≥2 vues distinctes =
    surcotation (ISO129-1 §1 : une seule cote par taille fonctionnelle).
    plan_texts = entrées « [vue] texte » (provenance préservée v25)."""
    seen: dict[str, set[str]] = {}
    for item in plan_texts:
        if "] " not in item:
            continue
        view, _, tx = item.partition("] ")
        view = view.lstrip("[")
        for m in _THREAD_RE.findall(tx):
            key = m.replace(",", ".").replace("×", "x").replace("*", "x")
            key = re.sub(r"\s+", "", key).lower()
            seen.setdefault(key, set()).add(view)
    out: list[dict] = []
    for key, vues in sorted(seen.items()):
        if len(vues) >= 2:
            out.append({
                "type": "redondance_appel",
                "cote": key.upper(),
                "vues": sorted(vues),
                "explication": (f"appel « {key.upper()} » répété sur {len(vues)} vues — "
                                "surcotation : une seule occurrence pilote (ISO129-1 §1)"),
            })
    return out


def _collect_features(model) -> tuple[list[dict], int, dict]:
    """Features du modèle + leurs cotes (FullName) — pur COM, erreurs comptées.
    v21 : stats dd = combien de features ont rendu GetFirstDisplayDimension."""
    out: list[dict] = []
    errors = 0
    stats = {"dd_none": 0, "dd_lues": 0}
    try:
        f = sw_get(model, "FirstFeature")
    except Exception:  # noqa: BLE001
        return out, 1, stats
    while f is not None:
        try:
            typeinfo.flag_methods(f, "IFeature")
            ftype = str(sw_get(f, "GetTypeName2") or "")
            fname = str(sw_get(f, "Name") or "")
            try:
                suppressed = bool(sw_get(f, "IsSuppressed"))
            except Exception:  # noqa: BLE001
                suppressed = False
            names: list[dict] = []
            if ftype not in _SKIP_FEATURE_TYPES and not suppressed:
                dd = sw_get(f, "GetFirstDisplayDimension")
                if dd is None:
                    stats["dd_none"] += 1
                else:
                    stats["dd_lues"] += 1
                guard = 0
                while dd is not None and guard < 64:
                    guard += 1
                    try:
                        typeinfo.flag_methods(dd, "IDisplayDimension")
                        dim = sw_get(dd, "GetDimension2", 0) or sw_get(dd, "GetDimension")
                        if dim is not None:
                            n = str(sw_get(dim, "FullName") or "")
                            if n:
                                try:
                                    vmm = _mm(float(sw_get(dim, "GetSystemValue2", "") or 0.0))
                                except Exception:  # noqa: BLE001
                                    vmm = None
                                names.append({"name": n, "value_mm": vmm})
                    except Exception:  # noqa: BLE001
                        errors += 1
                    dd = sw_get(dd, "GetNextDisplayDimension", dd)
            out.append({"name": fname, "type": ftype, "suppressed": suppressed, "dims": names})
        except Exception:  # noqa: BLE001
            errors += 1
        try:
            f = sw_get(f, "GetNextFeature")
        except Exception:  # noqa: BLE001
            break
    return out, errors, stats


def _drawing_model(view):
    """→ (model, None) si la vue référence un document déjà chargé."""
    try:
        m = sw_get(view, "ReferencedDocument")
        if m is not None:
            return m, None
    except Exception:  # noqa: BLE001
        pass
    try:
        path = str(sw_get(view, "GetReferencedModelName") or "")
    except Exception:  # noqa: BLE001
        return None, None
    if not path:
        return None, None
    return None, path


@tool(
    "audit_drawing",
    "Audit a drawing (.slddrw): detect over-dimensioning (dimensions displayed twice, "
    "reference/non-driving dimensions, closed dimension chains) and model dimensions "
    "missing from the plan. Returns a report to validate by a human — not a "
    "certification. Parts only for missing dimensions. The result carries "
    "'controle_visuel' (axis lines, one depth per tapped hole, cartouche, "
    "hatching≠knurling) — address EVERY item in your report, and read "
    "read_guidance('normes') before judging any hatching or thread.",
    params={
        "path": {
            "type": "string",
            "desc": "Path to the .slddrw. Omit to audit the active document (must be a drawing)",
            "default": "",
        },
    },
    category="drawing",
)
def audit_drawing(ctx: Context, path: str = ""):
    path = (path or "").strip().strip('"')
    opened_by_us = False
    model = None
    ref_model = None
    ref_path = None
    opened_ref = False

    if path:
        if not os.path.isfile(path):
            raise SWError(f"dossier ou fichier introuvable : {path}")
        if not path.lower().endswith(".slddrw"):
            raise SWError("audit_drawing attend un fichier .slddrw")
        try:
            model = ctx.sw.GetOpenDocumentByName(path)
        except Exception:  # noqa: BLE001
            model = None
        if model is None:
            from sw_agent.verify import _byref_int
            r = None
            attempts: list = []
            for make in (lambda: ctx.sw.OpenDoc6(path, 3, 1, "", _byref_int(), _byref_int()),
                         lambda: ctx.sw.OpenDoc6(path, 3, 1, "", 0, 0)):
                try:
                    r = make()
                except Exception as e:  # noqa: BLE001
                    attempts.append(str(e))
                    continue
                if r is not None:
                    break
            model = r[0] if isinstance(r, tuple) else r
            if model is None:
                raise SWError(
                    "échec d'ouverture du plan"
                    + (f" (tentatives : {' | '.join(attempts)})" if attempts else "")
                )
            opened_by_us = True
    else:
        model = ctx.sw.ActiveDoc
        if model is None:
            raise SWError("aucun document actif : ouvre le plan ou fournis path")
    try:
        if int(sw_get(model, "GetType") or 0) != 3:
            raise SWError("le document cible n'est pas un plan (.slddrw)")
        typeinfo.flag_methods(model, "IDrawingDoc")
        ann_view_errs: list[str] = []
        dims, n_views, dim_errors, dim_details, plan_texts, source_vues = _collect_dims(
            model, ann_view_errs)
        # v25 : notes au niveau DOCUMENT — le cartouche vit dans le format de
        # feuille (hors vues) : la traverse par vue ne le voyait jamais.
        walk_doc_err = ""
        try:
            _collect_via_annotations(model, "(feuille)", dims, plan_texts,
                                     want_notes=True, want_dims=False)
            if not plan_texts:
                walk_doc_err = "traverse document ok mais0 note (GetFirstAnnotation2 → None)"
        except Exception as e:  # noqa: BLE001
            walk_doc_err = str(e)
        # modèle référencé (pour les cotes manquantes) — analyse UNIQUEMENT si pièce
        ref_model = None
        ref_path = None
        report_matiere: str | None = None
        # ref_diag initialisé plus bas avec le bloc modèle référencé — si absent
        # au moment du call matière, on n'y touche pas (garde-fou).

        views = sw_get(model, "GetViews") or ()
        for sheet in views:
            if sheet is None:
                continue
            for view in sheet:
                if view is None:
                    continue
                typeinfo.flag_methods(view, "IView")
                m, p = _drawing_model(view)
                if m is not None:
                    # auto-référence possible (vue feuille → le plan lui-même) :
                    # on ne garde que pièces (1) et assemblages (2).
                    try:
                        mtype = int(sw_get(m, "GetType") or 0)
                    except Exception:  # noqa: BLE001
                        mtype = 0
                    if mtype in (1, 2):
                        ref_model = m
                        break
                if p and ref_path is None and not str(p).lower().endswith(".slddrw"):
                    ref_path = p
            if ref_model is not None or ref_path:
                break

        # v13 : si les vues n'ont rien donné (référence vide ou périmée), deux
        # sources de secours — le plan ET son modèle portent le même nom dans le
        # dossier P-G (vécu : aucune vue n'a rendu de chemin exploitable).
        ref_etape = "vues" if (ref_model is not None or ref_path) else ""
        dpath0 = path or str(sw_get(model, "GetPathName") or "")
        stem0 = os.path.splitext(os.path.basename(dpath0))[0]
        if ref_model is None and not ref_path:
            try:
                deps = sw_get(model, "GetDependencies", True, True, False) or ()
                cand = pick_model_path([str(d) for d in deps if d], stem0)
                if cand:
                    ref_path = cand
                    ref_etape = "dépendances du plan"
            except Exception:  # noqa: BLE001
                pass
        if ref_model is None and not ref_path:
            try:
                folder = os.path.dirname(dpath0)
                if folder and os.path.isdir(folder):
                    cand = same_stem_in_folder(folder, stem0, os.listdir(folder))
                    if cand:
                        ref_path = cand
                        ref_etape = "fichier homonyme dans le dossier"
            except Exception:  # noqa: BLE001
                pass

        ref_diag: dict = {"chemin": ref_path or "", "source": "", "erreur": "", "etape": ref_etape}
        if ref_model is None and ref_path:
            try:
                ref_model = ctx.sw.GetOpenDocumentByName(ref_path)
                if ref_model is not None:
                    ref_diag["source"] = "déjà ouvert"
            except Exception as e:  # noqa: BLE001
                ref_diag["erreur"] = f"GetOpenDocumentByName : {e}"
            if ref_model is None:
                from sw_agent.verify import _byref_int
                dt = 1 if ref_path.lower().endswith(".sldprt") else 2
                attempts: list = []
                r = None
                for make in (lambda: ctx.sw.OpenDoc6(ref_path, dt, 1, "", _byref_int(), _byref_int()),
                             lambda: ctx.sw.OpenDoc6(ref_path, dt, 1, "", 0, 0),
                             lambda: ctx.sw.OpenDoc(ref_path, dt)):
                    try:
                        r = make()
                    except Exception as e:  # noqa: BLE001
                        attempts.append(str(e))
                        continue
                    if r is not None:
                        break
                ref_model = r[0] if isinstance(r, tuple) else r
                opened_ref = ref_model is not None
                if ref_model is not None:
                    ref_diag["source"] = "ouvert par l'audit"
                else:
                    ref_diag["erreur"] = ref_diag["erreur"] or (" | ".join(attempts) or "OpenDoc a renvoyé vide")
        elif ref_model is not None:
            ref_diag["source"] = "document déjà chargé"
        elif not ref_path:
            ref_diag["erreur"] = (
                "aucune source : vues sans chemin, dépendances du plan sans .sldprt/.sldasm, "
                "aucun fichier homonyme dans le dossier du plan"
            )

        features: list[dict] = []
        model_kind = "unknown"
        feat_errors = 0
        if ref_model is not None:
            try:
                mtype = int(sw_get(ref_model, "GetType") or 0)
            except Exception:  # noqa: BLE001
                mtype = 0
            model_kind = {1: "part", 2: "assembly"}.get(mtype, "unknown")
            feat_stats: dict = {}
            if model_kind == "part":
                mat, mat_err = _matiere_from_model(ref_model)
                ref_diag["matiere"] = mat or f"non lue ({mat_err})"
                if mat:
                    report_matiere = mat
                features, feat_errors, feat_stats = _collect_features(ref_model)
                # v21 : zéro cote affichée sur153 features → repli EquationMgr
                if features and not any(f.get("dims") for f in features):
                    params = _params_from_equations(ref_model)
                    if params:
                        features = features + [{
                            "name": "paramètres du modèle (EquationMgr)",
                            "type": "equations",
                            "suppressed": False,
                            "dims": params,
                        }]

        # v29 : enrichissement VBScript (cscript = environnement macro) —
        # props du .slddrw (cartouche), notes, textes de cotes, annotations.
        # APRÈS ref_diag (initialisé ci-dessus) et AVANT analyze (les textes
        # alimentent la redondance d'appels).
        # v37 : les NOMS viennent de python (GetNames python = prouvé),
        # VBS ne fait que Get3 sur ces noms — les tableaux COM VBS rendaient
        # vide/peu d'éléments (runs v35/v36 : "PROP||", counts 2/15 → 1/2).
        def _py_names(mdl, scope):
            try:
                ext = sw_get(mdl, "Extension")
                cpm = (sw_get(ext, "CustomPropertyManager", scope)
                       if ext is not None else None)
                r = sw_get(cpm, "GetNames") if cpm is not None else None
                if isinstance(r, (list, tuple)):
                    return [str(x) for x in r if str(x).strip()]
                if isinstance(r, str) and r.strip():
                    return [r]
                return [] if r is not None else None
            except Exception:  # noqa: BLE001
                return None

        def _py_cfg_names(mdl):
            try:
                cfg = sw_get(sw_get(mdl, "ConfigurationManager"),
                             "ActiveConfiguration")
                cn = str(sw_get(cfg, "Name") or "")
                return _py_names(mdl, cn) if cn else None
            except Exception:  # noqa: BLE001
                return None

        noms_vbs = {"doc": _py_names(model, ""),
                    "cfg": _py_cfg_names(model)}
        # feuilles : noms de feuille + props par feuille
        try:
            sheets = sw_get(model, "GetSheetNames")
            if not isinstance(sheets, (list, tuple)) or not sheets:
                sh = sw_get(model, "GetCurrentSheet")
                nm_sh = sw_get(sh, "GetName") if sh is not None else None
                sheets = [str(nm_sh)] if nm_sh else []
            feuilles = {}
            for s in sheets:
                nn = _py_names(model, str(s))
                if nn is not None:
                    feuilles[str(s)] = nn
            noms_vbs["feuilles"] = feuilles
        except Exception:  # noqa: BLE001
            noms_vbs["feuilles"] = None
        if ref_model is not None:
            noms_vbs["pdoc"] = _py_names(ref_model, "")
            noms_vbs["pcfg"] = _py_cfg_names(ref_model)
        ref_diag["vbs_noms"] = noms_vbs
        vbs_summary = _vbs_enrich(plan_texts, ref_diag)
        if vbs_summary and ref_diag.get("matiere_plan") and not report_matiere:
            report_matiere = str(ref_diag["matiere_plan"])
            # v32 : la valeur lue remplace le diagnostic « non lue (…) » —
            # sinon la règle prompt sur modele_ref.matiere impose encore
            # « à confirmer » malgré matiere_modele présent.
            ref_diag["matiere"] = report_matiere

        report = analyze(dims, features, model_kind=model_kind)
        if not report_matiere:
            # v26 : repli — matière lisible dans les notes du plan (cartouche)
            mat_txt = _matiere_dans_textes(plan_texts)
            if mat_txt:
                report_matiere = mat_txt
                if isinstance(ref_diag, dict):
                    ref_diag["matiere"] = f"{mat_txt} (lu dans les textes du plan)"
        if not report_matiere and isinstance(ref_diag, dict) and ref_diag.get("matiere_plan"):
            report_matiere = str(ref_diag["matiere_plan"])
            ref_diag["matiere"] = report_matiere
        if isinstance(ref_diag, dict) and ref_diag.get("symboles"):
            report["infos"]["symboles_cotes"] = ref_diag["symboles"]
        if isinstance(ref_diag, dict) and ref_diag.get("ann_types"):
            report["infos"]["ann_types"] = ref_diag["ann_types"]
        if report_matiere:
            report["infos"]["matiere_modele"] = report_matiere
        elif isinstance(ref_diag, dict) and (ref_diag.get("matiere")
                                             or ref_diag.get("props_plan")):
            # v28 : bannière auto-portante — le modèle doit voir la consigne
            # DANS le JSON (run v27 : il a ignoré la règle de prompt).
            report["infos"]["matiere_consigne"] = (
                "MATIÈRE ABSENTE DE L'API — COMME POUR LE RESTE DU CARTOUCHE : "
                "LA LIRE SUR LA CAPTURE (cellule MATIÈRE du cartouche) et citer "
                "la valeur vue : « Matière : X (lu sur le plan) ». Seulement si "
                "la capture ne montre pas cette cellule : « Matière : à "
                "confirmer manuellement » [secondaire]. JAMAIS « vide » / "
                "« non renseignée ». PRIME sur bible §2 — non-lecture API ≠ "
                "matière vide ; [BLOQUANT] matière = seulement si une capture "
                "montre le champ cartouche BLANC."
            )
        # v34 : le cartouche doit être LU et PASSÉ AU MODÈLE — piège utilisateur
        # (Treatment rempli, rapport « champ vide ») : les props API = source.
        if isinstance(ref_diag, dict):
            cart = {k: v for k, v in (ref_diag.get("props_plan") or {}).items() if k}
            # v41 : la matière = un champ du cartouche comme les autres (même
            # dict) — elle vient de la PIÈCE ( Matériau config-scope ), pas du
            # dessin : on la range ici quand le pipeline l'a lue, pour que le
            # modèle la traite comme échelle/format (FACT, pas de cas spécial).
            if report_matiere and not any("mat" in str(k).lower() for k in cart):
                cart["matière"] = report_matiere
            if cart:
                report["infos"]["cartouche"] = cart
            else:
                report["infos"]["cartouche_etat"] = (
                    "aucune prop nommée lisible via API — voir l'échantillon "
                    "« brut: » de erreurs_detail ; ne JAMAIS conclure « à "
                    "compléter » sur cette base : échelle/unités sont dans "
                    "infos.echelle_vues / infos.unites"
                )
            feuille = {s: {k: v for k, v in d.items() if k}
                       for s, d in (ref_diag.get("props_feuille") or {}).items()}
            feuille = {s: d for s, d in feuille.items() if d}
            if feuille:
                report["infos"]["cartouche_feuille"] = feuille
            piece = {k: v for k, v in (ref_diag.get("props_piece") or {}).items() if k}
            if piece:
                report["infos"]["props_piece"] = piece
            if ref_diag.get("echelle_vues"):
                report["infos"]["echelle_vues"] = ref_diag["echelle_vues"]
            report["infos"]["cartouche_consigne"] = (
                "Cartouche lu par API (props dessin + feuilles + pièce) : toute "
                "valeur listée est VRAIE — ne jamais écrire « champ vide » pour "
                "elle. Traitement/finition vide = normal (jamais finding) ; "
                "valeur incompatible avec la matière (bible §12) = anomalie "
                "[BLOQUANT]. Matière absente de l'API : d'abord la lire sur la "
                "capture (comme échelle/format), puis matiere_consigne — "
                "jamais « vide »."
            )
        det = report.setdefault("erreurs_detail", [])
        # v37 : preuves EN TÊTE et courtes (l'UI tronque la queue du JSON)
        if isinstance(ref_diag, dict):
            if ref_diag.get("vbs_brut"):
                det.insert(0, "VBS brut: "
                          + " ⏎ ".join(ref_diag["vbs_brut"])[:200])
            if ref_diag.get("vbs_dbg"):
                det.insert(0, "VBS dbg: "
                          + " ⏎ ".join(ref_diag["vbs_dbg"])[:200])
            # v38 : MAIS erreurs_detail est en FIN de JSON (tronquée par l'UI)
            # → copie courte dans infos, qui elle est visible dans les pastes
            _d = []
            _noms = (ref_diag.get("vbs_noms") or {})
            if _noms:
                _cnt = []
                for _k in ("doc", "cfg", "pdoc", "pcfg", "feuilles"):
                    if _k not in _noms:
                        continue
                    _v = _noms[_k]
                    if isinstance(_v, list):
                        _cnt.append(f"{_k}={len(_v)}")
                    elif isinstance(_v, dict):
                        _cnt.append(f"{_k}={len(_v)}f")
                    else:
                        _cnt.append(f"{_k}={'None' if _v is None else _v}")
                if _cnt:
                    _d.append("noms(" + ",".join(_cnt) + ")")
            if ref_diag.get("vbs_txt"):
                _d.append("txt " + str(ref_diag["vbs_txt"]))
            if ref_diag.get("vbs_dbg"):
                _d.append("dbg: " + " ⏎ ".join(ref_diag["vbs_dbg"]))
            if ref_diag.get("vbs_brut"):
                _d.append("brut: " + " ⏎ ".join(ref_diag["vbs_brut"]))
            if _d:
                report["infos"]["vbs_diag"] = " | ".join(_d)[:400]
            # v39 : PROTOCOLE — sans image, axes/profondeur/Ø sont non
            # jugeables ; la sortie d'outil (canal prouvé) impose l'étape
            # suivante plutôt que de laisser le modèle conclure « non vérifié »
            report["infos"]["etape_suivante"] = (
                "OBLIGATOIRE avant toute synthèse : analyze_view(recapture=true) "
                "sur Vue de mise en plan1 PUIS Vue en coupe A-A — les DEUX "
                "captures sont obligatoires, n'écris la synthèse qu'après les "
                "DEUX. Axes, profondeur de taraudage et Ø/longueur ne sont "
                "jugables QUE sur image ; un verdict « présent » sur une vue "
                "exige la capture de CETTE vue dans ce run — jamais "
                "d'héritage d'une autre vue. Échec du service vision → "
                "nouvelle tentative ; « non vérifié » seulement après échec "
                "répété (le dire en première ligne)."
            )
        if vbs_summary and len(det) < 6:
            det.append(vbs_summary)
        if walk_doc_err and len(det) < 6:
            det.append(f"traverse annotations (document) : {walk_doc_err}")
        if ann_view_errs and len(det) < 6:
            det.append("traverse annotations (vues) : "
                       + " || ".join(ann_view_errs[:3]))
        for red in _redondance_appels(plan_texts):
            report["surcotation"].append(red)
        report["drawing"] = path or str(sw_get(model, "GetPathName") or "(non enregistré)")
        report["vues"] = n_views
        report["erreurs_extraction"] = dim_errors + feat_errors
        if dim_details:
            report["erreurs_detail"] = dim_details[:6]
        ref_diag["kind"] = model_kind
        report["modele_ref"] = ref_diag
        report["textes_plan"] = plan_texts[:40]
        report["infos"]["source_vues"] = source_vues
        # v20 : le flag n'est cru QUE s'il est validé par un probe COM — sur une
        # session propre (plan seul), ActiveSketch a rendu un objet non-None de
        # façon répétée (faux positif v19) : on exige un vrai croquis.
        editing = False
        sk_detail = "absent"
        try:
            act = ctx.sketch_mgr.ActiveSketch
            if act is not None:
                sk_detail = type(act).__name__
                try:
                    segs = sw_get(act, "GetSketchSegments")
                    if segs is not None:
                        editing = True
                        sk_detail += " avec segments"
                except Exception:  # noqa: BLE001
                    sk_detail += " sans segments (faux positif écarté)"
        except Exception as e:  # noqa: BLE001
            sk_detail = f"erreur : {e}"
        report["infos"]["editing_sketch"] = editing
        report["infos"]["editing_sketch_detail"] = sk_detail
        # sonde côté modèle : combien de features ont livré leurs cotes ?
        avec_cotes = sum(1 for f in features if f.get("dims"))
        report["infos"]["cotes_modele_lues"] = f"{avec_cotes}/{len(features)}"
        if feat_stats:
            report["infos"]["sonde_dd"] = (f"lues={feat_stats.get('dd_lues', 0)} "
                                           f"vides={feat_stats.get('dd_none', 0)}")
        _detail_cotes_vides(report, features, feat_stats)
        avis = conseil_croquis(report["infos"], editing)
        if avis:
            report["avertissement"] = avis
        # v36 : échelle = ScaleDecimal via GetCurrentSheet().GetViews()
        # (le canal exact de list_drawing_views — `v.Scale` n'existe pas)
        try:
            _sheet = sw_get(model, "GetCurrentSheet")
            if _sheet is not None:
                ech: dict = {}
                for _v in (sw_get(_sheet, "GetViews") or []):
                    try:
                        _n = sw_get(_v, "Name")
                        _s = sw_get(_v, "ScaleDecimal")
                        if _n and _s is not None:
                            ech[str(_n)] = _s
                    except Exception:  # noqa: BLE001
                        continue
                if ech:
                    report["infos"]["echelle_vues"] = ech
        except Exception:  # noqa: BLE001
            pass
        # unités : seulement si entier décodable — un tuple brut (run v35
        # « (0, 1, 0, 2, 0) ») induirait le modèle en erreur → clé absente.
        try:
            u = sw_get(model, "GetUnits")
            if isinstance(u, int) and not isinstance(u, bool):
                _un = {0: "in", 1: "cm", 2: "mm", 3: "ft", 4: "m"}
                report["infos"]["unites"] = _un.get(u, str(u))
        except Exception:  # noqa: BLE001
            pass
        report["build"] = "audit-v43"   # tampon : prouve quelle version a réellement tourné
        return report
    finally:
        if opened_by_us:
            try:
                ctx.sw.CloseDoc(str(sw_get(model, "GetTitle") or ""))
            except Exception:  # noqa: BLE001
                pass
        if opened_ref and ref_model is not None:
            try:
                ctx.sw.CloseDoc(str(sw_get(ref_model, "GetTitle") or ""))
            except Exception:  # noqa: BLE001
                pass
