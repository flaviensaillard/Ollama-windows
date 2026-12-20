#!/usr/bin/env python
"""Local, deterministic first-pass review of a SolidWorks snapshot.

This module consumes snapshot JSON only. It does not import COM, call Ollama,
access the network, modify CAD, or treat a candidate as a confirmed defect.
Reports contain business data and should remain on the local workstation.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATUSES = frozenset({
    "conforme", "defaut_confirme", "candidat_a_confirmer",
    "non_verifiable", "non_applicable",
})
FAMILIES = (
    ("DOC", "Document et sources"),
    ("DIM", "Définition dimensionnelle"),
    ("RED", "Redondance et surcotation"),
    ("TOL", "Tolérances"),
    ("TR", "Trous, filetages et fraisages"),
    ("VUE", "Vues et représentation"),
    ("SURF", "Matière et état de surface"),
    ("CART", "Cartouche et notes"),
    ("MOD", "Cohérence modèle–dessin"),
    ("PROC", "Adéquation au procédé"),
    ("ASM", "Assemblages et composants"),
    ("NORM", "Normes et exigences"),
)

# The tolerance is only a floating-point comparison allowance for values stored
# in metres. It is not a drawing tolerance or an engineering acceptance limit.
_CHAIN_FLOAT_EPSILON_M = 1e-9
_MAX_CHAIN_DIMENSIONS_PER_VIEW = 160
_LINEAR_DIMENSION_TYPE_API = 0  # SolidWorks swDimensionParamTypeDoubleLinear.


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def _document(snapshot: dict) -> tuple[str, dict]:
    drawing = snapshot.get("drawing")
    if isinstance(drawing, dict):
        return "drawing", drawing
    document = snapshot.get("document")
    if isinstance(document, dict):
        doc_type = document.get("type")
        if doc_type in ("part", "assembly"):
            return doc_type, document
    raise ValueError("Unsupported or malformed SolidWorks snapshot schema")


def _source_info(snapshot: dict, doc_type: str, document: dict) -> dict:
    return {
        "snapshot_schema": snapshot.get("schema"),
        "document_type": doc_type,
        "extension": document.get("extension"),
        "source_id": document.get("source_id"),
        "source_sha256": document.get("file_sha256_before"),
    }


def _initial_controls(doc_type: str, has_assembly: bool) -> dict[str, dict]:
    drawing_only = {"RED", "VUE", "CART"}
    defaults: dict[str, dict] = {}
    for control_id, label in FAMILIES:
        if doc_type in ("part", "assembly") and control_id in drawing_only:
            status = "non_applicable"
            reason = "Le snapshot porte sur un modèle 3D autonome, pas sur un dessin avec vues/cartouche."
        elif control_id == "ASM" and doc_type == "part":
            status = "non_applicable"
            reason = "Le document analysé est une pièce, pas un assemblage."
        elif control_id == "ASM" and doc_type == "drawing" and not has_assembly:
            status = "non_applicable"
            reason = "Aucune référence d’assemblage directe n’est présente dans le snapshot."
        elif control_id == "MOD" and doc_type in ("part", "assembly"):
            status = "non_verifiable"
            reason = "Aucun dessin lié n’est inclus pour établir la cohérence modèle–dessin."
        else:
            status = "non_verifiable"
            reason = "La preuve ou la règle d’ingénierie nécessaire n’est pas incluse dans le snapshot."
        defaults[control_id] = {
            "control_id": control_id,
            "family": label,
            "status": status,
            "severity": None,
            "location": None,
            "evidence": [],
            "rule_applied": "Aucune règle de conformité n’est appliquée automatiquement.",
            "reason": reason,
        }
    return defaults


def _finding(finding_id: str, control_id: str, title: str, status: str,
             location: dict | None, evidence: list[dict], rule: str,
             reason: str, source: str = "SolidWorks API") -> dict:
    if status not in STATUSES:
        raise ValueError(f"Invalid finding status: {status}")
    return {
        "finding_id": finding_id,
        "control_id": control_id,
        "title": title,
        "status": status,
        "severity": None,
        "location": location or {},
        "evidence": evidence,
        "source": source,
        "rule_applied": rule,
        "reason": reason,
        "human_review_required": True,
        "human_disposition": "pending",
    }


def _set_control(controls: dict[str, dict], control_id: str, status: str,
                 reason: str, evidence: list[dict] | None = None,
                 rule: str | None = None) -> None:
    if status not in STATUSES:
        raise ValueError(f"Invalid control status: {status}")
    control = controls[control_id]
    control["status"] = status
    control["reason"] = reason
    if evidence is not None:
        control["evidence"] = evidence
    if rule is not None:
        control["rule_applied"] = rule


def _drawing_dimensions(document: dict) -> list[dict]:
    dimensions: list[dict] = []
    for view in document.get("views", []):
        if not isinstance(view, dict):
            continue
        for dimension in view.get("dimensions", []):
            if not isinstance(dimension, dict):
                continue
            item = dict(dimension)
            item["_view_id"] = view.get("view_id")
            item["_view_name"] = view.get("view_name")
            item["_sheet_name"] = view.get("sheet_name")
            item["_model_id"] = view.get("model_id")
            dimensions.append(item)
    return dimensions


def _dimension_evidence(dimension: dict) -> dict:
    return {
        "dimension_name": dimension.get("dimension_name"),
        "view_id": dimension.get("_view_id", dimension.get("view_id")),
        "view_name": dimension.get("_view_name"),
        "sheet_name": dimension.get("_sheet_name"),
        "configuration": dimension.get("configuration"),
        "dimension_type_api": dimension.get("dimension_type_api"),
        "system_value": dimension.get("system_value"),
        "system_unit_note": dimension.get("system_unit_note"),
        "is_reference": dimension.get("is_reference"),
        "source_methods": dimension.get("source_methods", []),
    }


def _candidate_dimension_repeats(dimensions: list[dict], findings: list[dict]) -> int:
    by_name: dict[str, list[dict]] = defaultdict(list)
    for dimension in dimensions:
        name = dimension.get("dimension_name")
        if isinstance(name, str) and name.strip():
            by_name[name].append(dimension)

    added = 0
    for name, occurrences in sorted(by_name.items()):
        view_ids = [item.get("_view_id", item.get("view_id")) for item in occurrences]
        distinct_views = {view_id for view_id in view_ids if view_id is not None}
        if len(distinct_views) < 2:
            continue
        findings.append(_finding(
            f"F-{len(findings) + 1:04d}", "RED", "Cote API retrouvée plusieurs fois",
            "candidat_a_confirmer",
            {"dimension_name": name, "view_ids": list(dict.fromkeys(view_ids))},
            [_dimension_evidence(item) for item in occurrences],
            "Même nom de cote API observé plusieurs fois dans les enregistrements du dessin.",
            "La répétition peut être intentionnelle ou liée à la représentation ; vérifier les vues et le statut de chaque cote. Aucune surcotation n’est confirmée.",
        ))
        added += 1
    return added


def _candidate_closed_chains(dimensions: list[dict], findings: list[dict]) -> tuple[int, int]:
    grouped: dict[tuple[Any, Any], list[dict]] = defaultdict(list)
    for dimension in dimensions:
        value = _number(dimension.get("system_value"))
        view_id = dimension.get("_view_id", dimension.get("view_id"))
        if (value is None or value <= 0.0 or view_id is None
                or dimension.get("is_reference") is True
                or dimension.get("dimension_type_api") != _LINEAR_DIMENSION_TYPE_API):
            continue
        name = dimension.get("dimension_name")
        if not isinstance(name, str) or not name:
            continue
        grouped[(view_id, dimension.get("configuration"))].append(dimension)

    added = 0
    skipped = 0
    for (view_id, configuration), records in grouped.items():
        # Bound work and report any skipped view rather than silently treating it
        # as clear. Pair-sum lookup keeps the usual search near cubic, not quartic.
        if len(records) > _MAX_CHAIN_DIMENSIONS_PER_VIEW:
            skipped += 1
            continue
        unique: dict[str, dict] = {}
        for record in records:
            unique.setdefault(record["dimension_name"], record)
        items = list(unique.values())
        if len(items) < 3:
            continue
        values = [_number(item.get("system_value")) for item in items]
        if any(value is None for value in values):
            continue

        pair_sums: dict[int, list[tuple[int, int, float]]] = defaultdict(list)
        for left in range(len(items)):
            for right in range(left + 1, len(items)):
                total = values[left] + values[right]
                pair_sums[round(total / _CHAIN_FLOAT_EPSILON_M)].append((left, right, total))

        def matching_pairs(target: float):
            center = round(target / _CHAIN_FLOAT_EPSILON_M)
            for bucket in (center - 1, center, center + 1):
                for left, right, subtotal in pair_sums.get(bucket, []):
                    if abs(subtotal - target) <= _CHAIN_FLOAT_EPSILON_M:
                        yield left, right

        for total_index, total_record in enumerate(items):
            target = values[total_index]
            match: tuple[int, ...] | None = None
            # First check sums of two other dimensions.
            for left, right in matching_pairs(target):
                if total_index not in (left, right):
                    match = (left, right)
                    break
            # Then check sums of three other dimensions, using one dimension plus
            # a precomputed pair lookup. Emit at most one candidate per total.
            if match is None:
                for extra_index, extra_value in enumerate(values):
                    if extra_index == total_index:
                        continue
                    for left, right in matching_pairs(target - extra_value):
                        if total_index not in (left, right) and extra_index not in (left, right):
                            match = (left, right, extra_index)
                            break
                    if match is not None:
                        break
            if match is None:
                continue
            selected = [items[index] for index in match]
            findings.append(_finding(
                f"F-{len(findings) + 1:04d}", "RED", "Égalité arithmétique de cotes à vérifier",
                "candidat_a_confirmer",
                {"view_id": view_id, "configuration": configuration},
                [_dimension_evidence(total_record)] + [_dimension_evidence(item) for item in selected],
                "Somme de deux ou trois valeurs nominales linéaires API dans la même vue/configuration égale une autre valeur, à 1e-9 m près.",
                "Cette égalité numérique ne prouve ni une chaîne géométrique fermée ni une surcotation. Vérifier que les cotes décrivent les mêmes éléments et analyser les tolérances avant toute conclusion.",
            ))
            added += 1
    return added, skipped


def _candidate_model_dimensions(snapshot: dict, drawing: dict,
                                findings: list[dict]) -> tuple[int, int]:
    views = [view for view in drawing.get("views", []) if isinstance(view, dict)]
    references = [item for item in snapshot.get("direct_model_references", [])
                  if isinstance(item, dict)]
    added = 0
    unpaired_configs = 0
    for model in references:
        if (model.get("extension") != ".sldprt"
                or model.get("inspection_status") != "inspected_read_only"):
            continue
        feature_tree = model.get("feature_tree", {})
        if not isinstance(feature_tree, dict) or feature_tree.get("status") not in (
                "api_returned_values", "api_returned_empty"):
            continue
        feature_configuration = feature_tree.get("configuration")
        model_id = model.get("model_id")
        matching_views = [view for view in views
                          if view.get("model_id") == model_id
                          and view.get("referenced_configuration") == feature_configuration]
        if not matching_views:
            unpaired_configs += 1
            continue
        displayed = {
            dimension.get("dimension_name")
            for view in matching_views
            for dimension in view.get("dimensions", [])
            if isinstance(dimension, dict) and isinstance(dimension.get("dimension_name"), str)
        }
        for feature in feature_tree.get("features", []):
            if not isinstance(feature, dict) or feature.get("suppressed") is not False:
                continue
            missing = []
            for dimension in feature.get("dimensions", []):
                if not isinstance(dimension, dict):
                    continue
                name = dimension.get("dimension_name")
                if isinstance(name, str) and name and name not in displayed:
                    missing.append(dimension)
            if not missing:
                continue
            findings.append(_finding(
                f"F-{len(findings) + 1:04d}", "MOD", "Cotes de fonction modèle non appariées au dessin",
                "candidat_a_confirmer",
                {"model_id": model_id, "feature_id": feature.get("feature_id"),
                 "feature_name": feature.get("name"),
                 "configuration": feature_configuration,
                 "view_ids": [view.get("view_id") for view in matching_views]},
                [{"dimension_name": dimension.get("dimension_name"),
                  "system_value": dimension.get("system_value"),
                  "system_unit_note": dimension.get("system_unit_note"),
                  "source_methods": dimension.get("source_methods", [])}
                 for dimension in missing],
                "Correspondance exacte des noms API entre dimensions de fonctions d’une pièce et dimensions extraites des vues associées.",
                "Une cote de fonction absente du dessin n’est pas automatiquement requise pour fabriquer ou contrôler la pièce. Confirmer la géométrie, la configuration et l’intention avant de conclure.",
            ))
            added += 1
    return added, unpaired_configs


def _component_report(document: dict, direct_models: list[dict]) -> tuple[list[dict], dict]:
    structures: list[dict] = []
    if document.get("type") == "assembly":
        structures.append(document.get("assembly_structure", {}))
    for model in direct_models:
        if model.get("extension") == ".sldasm":
            structures.append(model.get("assembly_structure", {}))
    structures = [item for item in structures if isinstance(item, dict)]
    components = [component for structure in structures
                  for component in structure.get("components", [])
                  if isinstance(component, dict)]
    counts = Counter((component.get("model_id"), component.get("model_extension"),
                      component.get("referenced_configuration"))
                     for component in components)
    summary = [
        {"model_id": model_id, "extension": extension,
         "configuration": configuration, "occurrence_count": count}
        for (model_id, extension, configuration), count in sorted(
            counts.items(), key=lambda item: tuple(str(value) for value in item[0]))
        if model_id is not None
    ]
    return structures, {
        "structure_count": len(structures),
        "component_occurrence_count": len(components),
        "unique_referenced_models": len({item["model_id"] for item in components
                                           if item.get("model_id") is not None}),
        "occurrences_by_model_and_configuration": summary,
    }


def _evidence_gaps(controls: list[dict], source_checks: list[dict]) -> list[dict]:
    """Expose unverifiable coverage as structured gaps, never as defects."""
    gaps = []
    for source_check in source_checks:
        if source_check.get("status") == "non_verifiable":
            control_id = source_check.get("control_id")
            gaps.append({
                "gap_id": f"GAP-{control_id}",
                "scope": "source_check",
                "control_id": control_id,
                "status": "open",
                "reason": source_check.get("reason"),
            })
    for control in controls:
        if control.get("status") == "non_verifiable":
            control_id = control.get("control_id")
            gaps.append({
                "gap_id": f"GAP-{control_id}",
                "scope": "control_family",
                "control_id": control_id,
                "status": "open",
                "reason": control.get("reason"),
            })
    return gaps


def build_audit_report(snapshot: dict) -> dict:
    """Create a traceable, conservative audit report from a local snapshot."""
    if not isinstance(snapshot, dict):
        raise ValueError("Snapshot must be a JSON object")
    doc_type, document = _document(snapshot)
    direct_models = [item for item in snapshot.get("direct_model_references", [])
                     if isinstance(item, dict)] if doc_type == "drawing" else []
    has_assembly = (doc_type == "assembly"
                    or any(item.get("extension") == ".sldasm" for item in direct_models))
    controls = _initial_controls(doc_type, has_assembly)
    findings: list[dict] = []

    # Extraction-safety checks are deliberately separate from design controls.
    read_only = document.get("opened_read_only")
    read_only_status = "conforme" if read_only is True else "non_verifiable"
    source_unchanged = document.get("source_file_unchanged_during_snapshot")
    integrity_status = "conforme" if source_unchanged is True else "non_verifiable"
    source_checks = [
        {"control_id": "SRC-READONLY", "status": read_only_status,
         "evidence": {"opened_read_only": read_only},
         "reason": ("SolidWorks a confirmé l’ouverture en lecture seule."
                    if read_only is True else "La lecture seule n’est pas confirmée par le snapshot.")},
        {"control_id": "SRC-INTEGRITY", "status": integrity_status,
         "evidence": {"source_file_unchanged_during_snapshot": source_unchanged,
                      "sha256_before": document.get("file_sha256_before"),
                      "sha256_after": document.get("file_sha256_after")},
         "reason": ("Les empreintes avant/après correspondent."
                    if source_unchanged is True else "L’intégrité du fichier source n’est pas confirmée.")},
    ]
    if doc_type == "drawing":
        reference_accessible = bool(direct_models) and all(
            item.get("file_exists") is True
            and item.get("inspection_status") == "inspected_read_only"
            for item in direct_models
        )
        source_checks.append({
            "control_id": "SRC-DIRECT-REFERENCES",
            "status": "conforme" if reference_accessible else "non_verifiable",
            "evidence": [{"model_id": item.get("model_id"),
                          "extension": item.get("extension"),
                          "file_exists": item.get("file_exists"),
                          "inspection_status": item.get("inspection_status")}
                         for item in direct_models],
            "reason": ("Les références directes extraites sont accessibles localement et inspectées en lecture seule ; cela ne valide pas les exigences du dessin."
                       if reference_accessible else "La présence ou l’inspection de toutes les références directes n’est pas établie."),
        })
    elif doc_type == "assembly":
        structure = document.get("assembly_structure", {})
        components = structure.get("components", []) if isinstance(structure, dict) else []
        components_accessible = (
            isinstance(structure, dict)
            and structure.get("status") in ("api_returned_values", "api_returned_empty")
            and bool(components)
            and all(isinstance(item, dict)
                    and item.get("model_id") is not None
                    and item.get("file_exists") is True for item in components)
        )
        source_checks.append({
            "control_id": "SRC-COMPONENT-REFERENCES",
            "status": "conforme" if components_accessible else "non_verifiable",
            "evidence": {"assembly_structure_status": structure.get("status") if isinstance(structure, dict) else None,
                         "component_occurrence_count": len(components)},
            "reason": ("Les occurrences extraites sont reliées à des fichiers locaux ; cela ne valide ni leur rôle ni l’assemblage."
                       if components_accessible else "La résolution locale de toutes les occurrences n’est pas établie."),
        })

    if doc_type == "drawing":
        references = direct_models
        if references and all(item.get("file_exists") is True
                              and item.get("inspection_status") == "inspected_read_only"
                              for item in references):
            _set_control(
                controls, "DOC", "non_verifiable",
                "Les références directes présentes dans le snapshot sont accessibles localement, mais la révision, les unités, l’exhaustivité et les exigences du dossier ne sont pas vérifiées.",
                [{"model_id": item.get("model_id"), "extension": item.get("extension"),
                  "inspection_status": item.get("inspection_status"),
                  "file_exists": item.get("file_exists")}
                 for item in references],
                "Contrôle limité aux références exposées par les vues ; il ne vérifie pas l’ensemble du dossier documentaire.",
            )
        elif references:
            _set_control(
                controls, "DOC", "non_verifiable",
                "Au moins une référence directe est absente, non inspectée ou n’a pas pu être vérifiée localement.",
                [{"model_id": item.get("model_id"), "extension": item.get("extension"),
                  "inspection_status": item.get("inspection_status"),
                  "file_exists": item.get("file_exists")}
                 for item in references],
            )
            for item in references:
                if item.get("file_exists") is not True or item.get("inspection_status") != "inspected_read_only":
                    findings.append(_finding(
                        f"F-{len(findings) + 1:04d}", "DOC", "Référence locale non vérifiée",
                        "non_verifiable",
                        {"model_id": item.get("model_id"), "extension": item.get("extension")},
                        [{"file_exists": item.get("file_exists"),
                          "inspection_status": item.get("inspection_status"),
                          "referenced_by_view_ids": item.get("referenced_by_view_ids", [])}],
                        "La référence directe doit être disponible et contrôlée dans le bon type/configuration.",
                        "L’absence locale ou l’échec d’ouverture n’établit pas que la référence est invalide dans le dossier source.",
                    ))
        else:
            _set_control(controls, "DOC", "non_verifiable",
                         "Le snapshot ne contient aucune référence directe inspectable ; vérifier le modèle source et la couverture des vues.")

        dimensions = _drawing_dimensions(document)
        duplicate_count = _candidate_dimension_repeats(dimensions, findings)
        chain_count, skipped_chain_views = _candidate_closed_chains(dimensions, findings)
        model_candidate_count, unpaired_configs = _candidate_model_dimensions(
            snapshot, document, findings)
        if duplicate_count or chain_count:
            _set_control(
                controls, "RED", "candidat_a_confirmer",
                "Une ou plusieurs répétitions/égalités numériques sont proposées pour revue ; aucune surcotation n’est confirmée.",
                [{"duplicate_name_groups": duplicate_count,
                  "arithmetic_chain_candidates": chain_count,
                  "chain_search_skipped_views": skipped_chain_views}],
                "Heuristiques d’égalité de nom et d’arithmétique sur les données API d’une même vue.",
            )
        if model_candidate_count:
            _set_control(
                controls, "MOD", "candidat_a_confirmer",
                "Des cotes de fonctions du modèle ne sont pas appariées exactement aux noms extraits du dessin ; elles ne sont pas automatiquement requises.",
                [{"feature_groups_with_unmatched_dimensions": model_candidate_count,
                  "model_configurations_not_compared": unpaired_configs}],
            )
            _set_control(
                controls, "DIM", "candidat_a_confirmer",
                "Un candidat de cote non appariée est présent ; son caractère nécessaire à la fabrication ou au contrôle reste à valider.",
                [{"feature_groups_with_unmatched_dimensions": model_candidate_count}],
            )
        elif duplicate_count or chain_count:
            _set_control(
                controls, "DIM", "candidat_a_confirmer",
                "Des relations numériques candidates entre cotes nécessitent une vérification géométrique humaine.",
                [{"duplicate_name_groups": duplicate_count,
                  "arithmetic_chain_candidates": chain_count}],
            )
        if skipped_chain_views:
            controls["RED"]["reason"] += " La recherche de chaînes a été omise pour certaines vues dépassant la limite de sécurité."

        assembly_models = [item for item in direct_models if item.get("extension") == ".sldasm"]
        if assembly_models:
            assembly_structures = [item.get("assembly_structure", {}) for item in assembly_models]
            all_components = [component for structure in assembly_structures
                              if isinstance(structure, dict)
                              for component in structure.get("components", [])
                              if isinstance(component, dict)]
            structures_complete = all(
                item.get("inspection_status") == "inspected_read_only"
                and isinstance(item.get("assembly_structure"), dict)
                and item["assembly_structure"].get("status") in ("api_returned_values", "api_returned_empty")
                for item in assembly_models
            )
            components_resolved = bool(all_components) and all(
                component.get("model_id") is not None and component.get("file_exists") is True
                for component in all_components
            )
            if structures_complete and components_resolved:
                _set_control(
                    controls, "ASM", "non_verifiable",
                    "La liste des occurrences de l’assemblage référencé est extraite pour sa configuration active, mais la nomenclature, les mates, les interfaces et les exigences d’assemblage ne sont pas validés.",
                    [{"assembly_reference_count": len(assembly_models),
                      "component_occurrence_count": len(all_components)}],
                    "Extraction locale de la structure uniquement ; aucune règle de conformité d’assemblage n’est appliquée.",
                )
            else:
                _set_control(
                    controls, "ASM", "non_verifiable",
                    "La structure d’au moins un assemblage référencé ou certaines références de composants ne sont pas vérifiables localement.",
                    [{"assembly_reference_count": len(assembly_models),
                      "component_occurrence_count": len(all_components)}],
                )
                for model, structure in zip(assembly_models, assembly_structures):
                    components = structure.get("components", []) if isinstance(structure, dict) else []
                    for component in components:
                        if component.get("model_id") is not None and component.get("file_exists") is True:
                            continue
                        findings.append(_finding(
                            f"F-{len(findings) + 1:04d}", "ASM", "Composant d’assemblage non vérifiable localement",
                            "non_verifiable",
                            {"assembly_model_id": model.get("model_id"),
                             "component_id": component.get("component_id"),
                             "instance_name": component.get("instance_name")},
                            [{"model_id": component.get("model_id"),
                              "model_extension": component.get("model_extension"),
                              "file_exists": component.get("file_exists"),
                              "referenced_configuration": component.get("referenced_configuration")}],
                            "Une occurrence doit être reliée à un fichier local et à une configuration lisible pour poursuivre son examen.",
                            "Une référence locale absente ou virtuelle n’est pas automatiquement un défaut de l’assemblage source.",
                        ))

    elif doc_type == "assembly":
        structure = document.get("assembly_structure", {})
        components = structure.get("components", []) if isinstance(structure, dict) else []
        components = [item for item in components if isinstance(item, dict)]
        structure_status = structure.get("status") if isinstance(structure, dict) else None
        all_resolved = bool(components) and all(
            component.get("model_id") is not None and component.get("file_exists") is True
            for component in components)
        if structure_status in ("api_returned_values", "api_returned_empty") and all_resolved:
            _set_control(
                controls, "ASM", "non_verifiable",
                "La structure des occurrences est extraite pour la configuration active, mais la nomenclature, les contraintes, les interfaces et les exigences d’assemblage ne sont pas validés.",
                [{"assembly_structure_status": structure_status,
                  "component_occurrence_count": len(components),
                  "components_with_local_files": sum(item.get("file_exists") is True for item in components)}],
                "Extraction de IAssemblyDoc.GetComponents uniquement ; aucune règle de conformité d’assemblage n’est appliquée.",
            )
        else:
            _set_control(
                controls, "ASM", "non_verifiable",
                "La structure des composants est absente, partielle ou contient des références qui ne sont pas vérifiables localement.",
                [{"assembly_structure_status": structure_status,
                  "component_occurrence_count": len(components)}],
            )
            for component in components:
                if component.get("model_id") is None or component.get("file_exists") is not True:
                    findings.append(_finding(
                        f"F-{len(findings) + 1:04d}", "ASM", "Composant non vérifiable localement",
                        "non_verifiable",
                        {"component_id": component.get("component_id"),
                         "instance_name": component.get("instance_name")},
                        [{"model_id": component.get("model_id"),
                          "model_extension": component.get("model_extension"),
                          "file_exists": component.get("file_exists"),
                          "referenced_configuration": component.get("referenced_configuration"),
                          "suppressed_api": component.get("suppressed_api")}],
                        "Un composant doit être relié à une référence locale et à une configuration lisible pour poursuivre son examen.",
                        "Une référence introuvable sur ce poste peut être virtuelle, déplacée, réseau ou non résolue ; ne pas la déclarer défectueuse sans vérifier la source d’assemblage.",
                    ))

    elif doc_type == "part":
        # A standalone part can provide model evidence, but cannot establish that
        # the part is completely dimensioned for an external manufacturing task.
        feature_tree = document.get("feature_tree", {})
        if isinstance(feature_tree, dict) and feature_tree.get("status") in (
                "api_returned_values", "api_returned_empty"):
            controls["DIM"]["reason"] = (
                "Les données de fonctions du modèle sont disponibles, mais aucun dessin ni cahier d’exigences n’est associé pour juger la définition de fabrication."
            )

    # Family status follows the strongest evidence available, never a model score.
    for family_control in controls.values():
        if family_control["status"] not in STATUSES:
            family_control["status"] = "non_verifiable"

    component_structures, component_summary = _component_report(document, direct_models)
    evidence_gaps = _evidence_gaps(list(controls.values()), source_checks)
    direct_reference_summary = [
        {"model_id": item.get("model_id"), "extension": item.get("extension"),
         "file_exists": item.get("file_exists"),
         "inspection_status": item.get("inspection_status"),
         "referenced_by_view_ids": item.get("referenced_by_view_ids", []),
         "referenced_configurations": item.get("referenced_configurations", [])}
        for item in direct_models
    ]
    views = document.get("views", []) if doc_type == "drawing" else []
    dimensions = _drawing_dimensions(document) if doc_type == "drawing" else []
    feature_count = 0
    if doc_type == "part":
        feature_count = len(document.get("feature_tree", {}).get("features", []))
    elif doc_type == "drawing":
        feature_count = sum(len(item.get("feature_tree", {}).get("features", []))
                            for item in direct_models if isinstance(item, dict))
    elif doc_type == "assembly":
        feature_count = len(document.get("feature_tree", {}).get("features", []))

    source_error_count = len(snapshot.get("extraction_errors", []))
    limitations = [
        "Ce rapport est une aide à la revue locale, pas un audit exhaustif, une certification ou une décision de fabrication.",
        "Aucun modèle d’IA, service distant, Ollama ou réseau n’est appelé par l’analyse déterministe.",
        "Les candidats issus de l’API ne sont pas des défauts confirmés ; preuve géométrique, règle applicable et revue humaine restent nécessaires.",
        "Aucune norme, édition, exigence client, fonction produit ou capacité fournisseur n’est chargée automatiquement.",
    ]
    if doc_type == "drawing":
        limitations.extend([
            "L’extracteur de dessin accepte un seul fichier et une seule feuille ; la revue visuelle de chaque vue n’est pas faite par ce rapport.",
            "Seules les références directes exposées par les vues sont inspectées ; les composants imbriqués d’un assemblage ne sont pas inspectés individuellement.",
            "Les fragments de texte API ne remplacent pas l’image réelle du dessin, notamment pour les symboles, tolérances, hachures et cartouche.",
        ])
    elif doc_type == "part":
        limitations.extend([
            "Le rapport de pièce couvre le modèle seul et la configuration active pour l’arbre de fonctions ; il ne prouve pas qu’un plan de fabrication existe ou est complet.",
            "Les tolérances API brutes, propriétés et dimensions de fonctions ne sont pas interprétées comme exigences de conception ou de fabrication.",
        ])
    else:
        limitations.extend([
            "L’arbre de composants est limité aux occurrences renvoyées pour la configuration active ; les composants ne sont pas ouverts et audités récursivement.",
            "Les contraintes/mates, interférences, nomenclature approuvée, interfaces et exigences d’assemblage ne sont pas validés par cette version.",
        ])

    return {
        "schema": "alice-solidworks-local-audit-v2",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "status": "revue_humaine_requise",
        "human_review": {
            "required": True,
            "disposition": "pending",
            "reviewed_utc": None,
        },
        "normative_basis": {
            "status": "not_configured",
            "standards": [],
            "customer_requirements": [],
            "note": "Aucune norme ni exigence client n’est chargée ou appliquée automatiquement.",
        },
        "source_snapshot": _source_info(snapshot, doc_type, document),
        "source_checks": source_checks,
        "evidence_gaps": evidence_gaps,
        "controls": list(controls.values()),
        "findings": findings,
        "coverage": {
            "evidence_gap_count": len(evidence_gaps),
            "candidate_finding_count": sum(
                1 for finding in findings
                if finding.get("status") == "candidat_a_confirmer"),
            "drawing_view_count": len(views),
            "drawing_dimension_count": len(dimensions),
            "direct_reference_count": len(direct_reference_summary),
            "feature_count_extracted": feature_count,
            "component_structure_count": component_summary["structure_count"],
            "component_occurrence_count": component_summary["component_occurrence_count"],
            "unique_component_model_count": component_summary["unique_referenced_models"],
            "extraction_error_records": source_error_count,
            "truncations": snapshot.get("truncations", []),
            "chain_search_skipped_views": sum(
                1 for finding in findings
                if finding.get("title") == "Recherche de chaînes omise par limite de sécurité"),
            "model_configurations_not_compared": (
                unpaired_configs if doc_type == "drawing" else 0),
        },
        "direct_model_references": direct_reference_summary,
        "component_structures": component_structures,
        "component_summary": component_summary,
        "limitations": limitations,
        "final_disclaimer": (
            "Toute décision et tout verdict de conformité appartiennent à un humain qualifié. "
            "L’absence de constat ne signifie pas que le document est conforme."
        ),
    }


def _markdown_cell(value: Any) -> str:
    text = "—" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_markdown(report: dict) -> str:
    source = report.get("source_snapshot", {})
    status_labels = {
        "conforme": "CONFORME (extraction seulement)",
        "defaut_confirme": "DÉFAUT CONFIRMÉ",
        "candidat_a_confirmer": "CANDIDAT À CONFIRMER",
        "non_verifiable": "NON VÉRIFIABLE",
        "non_applicable": "NON APPLICABLE",
    }
    human_review = report.get("human_review", {})
    normative_basis = report.get("normative_basis", {})
    lines = [
        "# Rapport d’analyse locale SolidWorks",
        "",
        "> Rapport déterministe V2 issu d’un snapshot natif. **Revue humaine requise** ; ce document n’est ni une certification ni une validation de fabrication.",
        "",
        f"- Type de document : **{_markdown_cell(source.get('document_type'))}** ({_markdown_cell(source.get('extension'))})",
        f"- Identifiant local haché : `{_markdown_cell(source.get('source_id'))}`",
        f"- Schéma du snapshot : `{_markdown_cell(source.get('snapshot_schema'))}`",
        f"- Statut du rapport : **{_markdown_cell(report.get('status'))}**",
        f"- Disposition humaine : **{_markdown_cell(human_review.get('disposition', 'pending'))}**",
        f"- Référentiel normatif : **{_markdown_cell(normative_basis.get('status', 'not_configured'))}**",
        "",
        "## Synthèse de couverture",
        "",
    ]
    coverage = report.get("coverage", {})
    for key, label in (
        ("evidence_gap_count", "Lacunes de preuve ouvertes"),
        ("candidate_finding_count", "Candidats à confirmer"),
        ("drawing_view_count", "Vues de dessin extraites"),
        ("drawing_dimension_count", "Cotes API de dessin extraites"),
        ("direct_reference_count", "Références directes"),
        ("feature_count_extracted", "Fonctions extraites"),
        ("component_occurrence_count", "Occurrences de composants"),
        ("unique_component_model_count", "Modèles distincts référencés par l’assemblage"),
        ("extraction_error_records", "Enregistrements d’erreur API"),
    ):
        if key in coverage:
            lines.append(f"- {label} : **{coverage.get(key, 0)}**")
    lines.extend(["", "## Contrôles", "", "| Famille | Statut | Sévérité | Motif |", "|---|---|---|---|"])
    for control in report.get("controls", []):
        lines.append("| {family} | {status} | {severity} | {reason} |".format(
            family=_markdown_cell(control.get("family")),
            status=status_labels.get(control.get("status"), _markdown_cell(control.get("status"))),
            severity=_markdown_cell(control.get("severity")),
            reason=_markdown_cell(control.get("reason")),
        ))

    lines.extend(["", "## Lacunes de preuve (distinctes des défauts)", ""])
    gaps = report.get("evidence_gaps", [])
    if not gaps:
        lines.append("Aucune lacune de preuve n’est recensée par ce rapport; cela ne vaut pas conformité.")
    for gap in gaps:
        lines.append(
            f"- **{_markdown_cell(gap.get('gap_id'))} — {_markdown_cell(gap.get('scope'))} "
            f"({_markdown_cell(gap.get('control_id'))})** : {_markdown_cell(gap.get('reason'))}"
        )

    lines.extend(["", "## Constats et points à examiner", ""])
    findings = report.get("findings", [])
    if not findings:
        lines.append("Aucun candidat déterministe n’a été émis. Cela ne vaut pas constat de conformité.")
    for finding in findings:
        lines.append(f"### {finding.get('finding_id')} — {_markdown_cell(finding.get('title'))}")
        lines.append("")
        lines.append(f"- Statut : **{status_labels.get(finding.get('status'), finding.get('status'))}**")
        lines.append(f"- Disposition humaine : **{_markdown_cell(finding.get('human_disposition', 'pending'))}**")
        lines.append(f"- Contrôle : `{_markdown_cell(finding.get('control_id'))}`")
        lines.append(f"- Sévérité : {_markdown_cell(finding.get('severity'))}")
        lines.append(f"- Localisation : `{_markdown_cell(json.dumps(finding.get('location', {}), ensure_ascii=False, sort_keys=True))}`")
        lines.append(f"- Règle/heuristique : {_markdown_cell(finding.get('rule_applied'))}")
        lines.append(f"- Explication : {_markdown_cell(finding.get('reason'))}")
        lines.append(f"- Preuve : `{_markdown_cell(json.dumps(finding.get('evidence', []), ensure_ascii=False, sort_keys=True))}`")
        lines.append("")

    lines.extend(["## Vérifications d’extraction", ""])
    for check in report.get("source_checks", []):
        status = status_labels.get(check.get("status"), check.get("status"))
        evidence = json.dumps(check.get("evidence", {}), ensure_ascii=False, sort_keys=True)
        lines.append(f"- **{_markdown_cell(check.get('control_id'))} — {status}** : {_markdown_cell(check.get('reason'))} (`{_markdown_cell(evidence)}`)")
    lines.extend(["", "## Limites déclarées", ""])
    lines.extend(f"- {item}" for item in report.get("limitations", []))
    lines.extend(["", f"> {report.get('final_disclaimer', '')}", ""])
    return "\n".join(lines)


def write_audit_files(snapshot: dict, output_dir: str | Path,
                      timestamp: str | None = None) -> tuple[Path, Path, dict]:
    report = build_audit_report(snapshot)
    source_id = report.get("source_snapshot", {}).get("source_id")
    if not isinstance(source_id, str) or not source_id:
        source_id = "unknown-source"
    stamp = timestamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"audit-{source_id}-{stamp}.json"
    markdown_path = directory / f"audit-{source_id}-{stamp}.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, markdown_path, report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a deterministic local report from one SolidWorks snapshot JSON"
    )
    parser.add_argument("snapshot_json", help="Existing snapshot JSON; it is read locally and never uploaded")
    args = parser.parse_args()
    try:
        snapshot_path = Path(args.snapshot_json)
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        if not isinstance(snapshot, dict):
            raise ValueError("Snapshot JSON root is not an object")
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            print("AUDIT_ERROR: LOCALAPPDATA is not set; no report was written.")
            return 4
        output_dir = Path(local_app_data) / "AliceSolidWorksPilot" / "audits"
        json_path, markdown_path, report = write_audit_files(snapshot, output_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"AUDIT_ERROR: {type(exc).__name__}; no remote service was contacted.")
        return 2
    finding_count = len(report.get("findings", []))
    control_count = len(report.get("controls", []))
    print("AUDIT_WRITTEN")
    print(f"Controls: {control_count}; findings/points to review: {finding_count}; status: {report['status']}.")
    print(f"Local JSON and Markdown saved under %LOCALAPPDATA%\\AliceSolidWorksPilot\\audits ({json_path.name}, {markdown_path.name}).")
    print("The report contains business names, dimensions and properties. Do not upload or send it.")
    print("No model, network, Ollama, PDF, cloud service or CAD write operation was used by this audit step.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
