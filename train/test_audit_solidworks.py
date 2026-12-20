"""Pure tests for the deterministic local report; no SolidWorks or network is required."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import audit_solidworks as audit


def _dimension(name, view_id="view-1", value=0.03, dimension_type=0,
               configuration="Default", reference=False):
    return {
        "dimension_name": name,
        "view_id": view_id,
        "configuration": configuration,
        "dimension_type_api": dimension_type,
        "system_value": value,
        "system_unit_note": "metres for length; radians for angle",
        "is_reference": reference,
        "source_methods": ["IDimension.SystemValue"],
    }


def _drawing_snapshot(dimensions=(), references=()):
    return {
        "schema": "alice-solidworks-local-snapshot-v6",
        "drawing": {
            "source_id": "source-hash",
            "extension": ".slddrw",
            "opened_read_only": True,
            "file_sha256_before": "before",
            "file_sha256_after": "before",
            "source_file_unchanged_during_snapshot": True,
            "sheet_count": 1,
            "views": [{
                "view_id": "view-1",
                "view_name": "Front",
                "sheet_name": "Sheet1",
                "model_id": "part-hash",
                "referenced_configuration": "Default",
                "dimensions": list(dimensions),
            }],
        },
        "direct_model_references": list(references),
        "extraction_errors": [],
        "truncations": [],
    }


class AuditSolidWorksTests(unittest.TestCase):
    def test_report_enumerates_all_families_and_keeps_unknowns_explicit(self):
        report = audit.build_audit_report(_drawing_snapshot([_dimension("D1")]))
        self.assertEqual(report["schema"], "alice-solidworks-local-audit-v2")
        self.assertEqual({item["control_id"] for item in report["controls"]},
                         {control_id for control_id, _ in audit.FAMILIES})
        self.assertTrue(all(item["status"] in audit.STATUSES for item in report["controls"]))
        self.assertEqual(report["status"], "revue_humaine_requise")
        self.assertEqual(report["human_review"], {
            "required": True, "disposition": "pending", "reviewed_utc": None,
        })
        self.assertEqual(report["normative_basis"]["status"], "not_configured")
        self.assertEqual(report["normative_basis"]["standards"], [])
        expected_gap_ids = {
            f"GAP-{record['control_id']}"
            for record in [*report["source_checks"], *report["controls"]]
            if record.get("status") == "non_verifiable"
        }
        self.assertEqual({gap["gap_id"] for gap in report["evidence_gaps"]}, expected_gap_ids)
        self.assertTrue(all(gap["status"] == "open" for gap in report["evidence_gaps"]))
        self.assertEqual(report["coverage"]["evidence_gap_count"], len(expected_gap_ids))
        self.assertEqual(report["source_checks"][0]["status"], "conforme")
        self.assertNotIn("defaut_confirme", {item["status"] for item in report["controls"]})
        markdown = audit.render_markdown(report)
        self.assertIn("Aucun candidat", markdown)
        self.assertIn("Lacunes de preuve (distinctes des défauts)", markdown)
        self.assertIn("not_configured", markdown)

    def test_repeated_dimension_name_is_only_a_candidate(self):
        first = _dimension("D1@Sketch1", "view-1")
        second = _dimension("D1@Sketch1", "view-2")
        snapshot = _drawing_snapshot([first])
        snapshot["drawing"]["views"].append({
            "view_id": "view-2", "view_name": "Side", "sheet_name": "Sheet1",
            "model_id": "part-hash", "referenced_configuration": "Default",
            "dimensions": [second],
        })
        report = audit.build_audit_report(snapshot)
        duplicate = next(item for item in report["findings"]
                         if item["title"] == "Cote API retrouvée plusieurs fois")
        self.assertEqual(duplicate["status"], "candidat_a_confirmer")
        self.assertEqual(duplicate["human_disposition"], "pending")
        self.assertIsNone(duplicate["severity"])
        self.assertEqual(duplicate["location"]["view_ids"], ["view-1", "view-2"])
        self.assertEqual(next(item for item in report["controls"]
                              if item["control_id"] == "RED")["status"],
                         "candidat_a_confirmer")
        self.assertNotIn("defaut_confirme", {item["status"] for item in report["findings"]})

    def test_arithmetic_chain_is_a_candidate_only_in_same_view_and_configuration(self):
        dimensions = [
            _dimension("D1", "view-1", 0.03),
            _dimension("D2", "view-1", 0.04),
            _dimension("D3", "view-1", 0.07),
        ]
        report = audit.build_audit_report(_drawing_snapshot(dimensions))
        chains = [item for item in report["findings"]
                  if item["title"] == "Égalité arithmétique de cotes à vérifier"]
        self.assertEqual(len(chains), 1)
        self.assertEqual(chains[0]["status"], "candidat_a_confirmer")
        self.assertIn("ne prouve", chains[0]["reason"])

        mixed_snapshot = _drawing_snapshot(dimensions[:2])
        mixed_snapshot["drawing"]["views"].append({
            "view_id": "view-2", "view_name": "Side", "sheet_name": "Sheet1",
            "model_id": "part-hash", "referenced_configuration": "Default",
            "dimensions": [_dimension("D3", "view-2", 0.07)],
        })
        mixed_report = audit.build_audit_report(mixed_snapshot)
        self.assertFalse([item for item in mixed_report["findings"]
                          if item["title"] == "Égalité arithmétique de cotes à vérifier"])

    def test_angle_dimensions_are_not_compared_as_linear_values(self):
        dimensions = [
            _dimension("A1", value=0.03, dimension_type=1),
            _dimension("A2", value=0.04, dimension_type=1),
            _dimension("A3", value=0.07, dimension_type=1),
        ]
        report = audit.build_audit_report(_drawing_snapshot(dimensions))
        self.assertFalse([item for item in report["findings"]
                          if item["title"] == "Égalité arithmétique de cotes à vérifier"])

    def test_unmatched_model_dimensions_require_same_configuration_and_remain_candidates(self):
        reference = {
            "model_id": "part-hash",
            "extension": ".sldprt",
            "file_exists": True,
            "inspection_status": "inspected_read_only",
            "referenced_configurations": ["Default"],
            "feature_tree": {
                "status": "api_returned_values",
                "configuration": "Default",
                "features": [{
                    "feature_id": "feature-0001",
                    "name": "Boss-Extrude1",
                    "suppressed": False,
                    "dimensions": [_dimension("D9@Sketch2", "feature-0001", 0.012)],
                }],
            },
        }
        snapshot = _drawing_snapshot([_dimension("D1")], [reference])
        report = audit.build_audit_report(snapshot)
        finding = next(item for item in report["findings"]
                       if item["title"] == "Cotes de fonction modèle non appariées au dessin")
        self.assertEqual(finding["status"], "candidat_a_confirmer")
        self.assertEqual(finding["evidence"][0]["dimension_name"], "D9@Sketch2")
        self.assertEqual(next(item for item in report["controls"]
                              if item["control_id"] == "MOD")["status"],
                         "candidat_a_confirmer")

        reference["feature_tree"]["configuration"] = "Config-Other"
        mismatch = audit.build_audit_report(snapshot)
        self.assertFalse([item for item in mismatch["findings"]
                          if item["title"] == "Cotes de fonction modèle non appariées au dessin"])
        self.assertEqual(mismatch["coverage"]["model_configurations_not_compared"], 1)

    def test_missing_local_drawing_reference_is_non_verifiable_not_a_confirmed_defect(self):
        reference = {
            "model_id": "missing-hash", "extension": ".sldprt",
            "file_exists": False, "inspection_status": "referenced_file_missing",
            "referenced_by_view_ids": ["view-1"], "referenced_configurations": [],
        }
        report = audit.build_audit_report(_drawing_snapshot([], [reference]))
        finding = next(item for item in report["findings"]
                       if item["title"] == "Référence locale non vérifiée")
        self.assertEqual(finding["status"], "non_verifiable")
        self.assertNotEqual(finding["status"], "defaut_confirme")

    def test_assembly_component_occurrences_are_summarized_not_judged_as_duplicates(self):
        document = {
            "type": "assembly", "source_id": "assembly-hash", "extension": ".sldasm",
            "opened_read_only": True, "file_sha256_before": "a", "file_sha256_after": "a",
            "source_file_unchanged_during_snapshot": True,
            "assembly_structure": {
                "status": "api_returned_values",
                "components": [
                    {"component_id": "component-0001", "model_id": "part-hash",
                     "model_extension": ".sldprt", "file_exists": True,
                     "referenced_configuration": "Default"},
                    {"component_id": "component-0002", "model_id": "part-hash",
                     "model_extension": ".sldprt", "file_exists": True,
                     "referenced_configuration": "Default"},
                ],
            },
        }
        report = audit.build_audit_report({
            "schema": "alice-solidworks-local-model-snapshot-v1",
            "document": document, "extraction_errors": [], "truncations": [],
        })
        asm_control = next(item for item in report["controls"] if item["control_id"] == "ASM")
        self.assertEqual(asm_control["status"], "non_verifiable")
        self.assertEqual(report["component_summary"]["component_occurrence_count"], 2)
        self.assertEqual(report["component_summary"]["unique_referenced_models"], 1)
        self.assertFalse(report["findings"])

    def test_drawing_reference_to_assembly_reports_only_structure_coverage(self):
        reference = {
            "model_id": "assembly-hash", "extension": ".sldasm",
            "file_exists": True, "inspection_status": "inspected_read_only",
            "assembly_structure": {
                "status": "api_returned_values",
                "components": [{"component_id": "component-00001",
                                "model_id": "part-hash", "model_extension": ".sldprt",
                                "file_exists": True,
                                "referenced_configuration": "Default"}],
            },
        }
        report = audit.build_audit_report(_drawing_snapshot([], [reference]))
        asm_control = next(item for item in report["controls"] if item["control_id"] == "ASM")
        self.assertEqual(asm_control["status"], "non_verifiable")
        self.assertIn("ne sont pas validés", asm_control["reason"])
        source_check = next(item for item in report["source_checks"]
                            if item["control_id"] == "SRC-DIRECT-REFERENCES")
        self.assertEqual(source_check["status"], "conforme")
        self.assertEqual(report["coverage"]["component_occurrence_count"], 1)
        self.assertFalse(report["findings"])

    def test_part_without_a_drawing_does_not_claim_manufacturing_completeness(self):
        report = audit.build_audit_report({
            "schema": "alice-solidworks-local-model-snapshot-v1",
            "document": {
                "type": "part", "source_id": "part-hash", "extension": ".sldprt",
                "opened_read_only": True, "source_file_unchanged_during_snapshot": True,
                "feature_tree": {"status": "api_returned_values", "features": []},
            },
        })
        statuses = {item["control_id"]: item["status"] for item in report["controls"]}
        self.assertEqual(statuses["VUE"], "non_applicable")
        self.assertEqual(statuses["ASM"], "non_applicable")
        self.assertEqual(statuses["DIM"], "non_verifiable")
        self.assertEqual(statuses["MOD"], "non_verifiable")

    def test_report_files_are_written_to_the_supplied_local_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            json_path, markdown_path, report = audit.write_audit_files(
                _drawing_snapshot([_dimension("D1")]), directory, "20261215-120000")
            self.assertTrue(json_path.is_file())
            self.assertTrue(markdown_path.is_file())
            self.assertIn("source-hash", json_path.name)
            self.assertNotIn("/drawings/", json_path.name)
            self.assertIn("alice-solidworks-local-audit-v2", json_path.read_text(encoding="utf-8"))
            self.assertIn("Rapport d’analyse locale SolidWorks",
                          markdown_path.read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "revue_humaine_requise")

    def test_malformed_snapshot_is_rejected(self):
        with self.assertRaises(ValueError):
            audit.build_audit_report({"schema": "unknown"})

    def test_markdown_states_human_review_and_no_certification(self):
        report = audit.build_audit_report(_drawing_snapshot())
        markdown = audit.render_markdown(report)
        self.assertIn("revue humaine requise", markdown.lower())
        self.assertIn("pas un audit exhaustif", markdown)
        self.assertIn("L’absence de constat ne signifie pas que le document est conforme", markdown)


if __name__ == "__main__":
    unittest.main()
