"""Pure tests for snapshot semantics; no SolidWorks or Windows COM is required."""
from __future__ import annotations

import unittest

import snapshot_solidworks as snapshot


class FakeCpm:
    def __init__(self, values):
        self.values = values

    def GetNames(self):
        return tuple(self.values)

    def Get3(self, name, use_cached, raw, resolved):
        return self.values[name]


class FakeExtension:
    def __init__(self, scopes):
        self.scopes = scopes

    def CustomPropertyManager(self, scope):
        return self.scopes.get(scope)


class FakeDocument:
    def __init__(self, scopes):
        self.Extension = FakeExtension(scopes)


def fake_sw_get(obj, member, *args):
    value = getattr(obj, member)
    return value(*args) if callable(value) else value


class FakeTypeInfo:
    @staticmethod
    def flag_methods(*args, **kwargs):
        return 0

    @staticmethod
    def flag_doc(*args, **kwargs):
        return 0


class FakeNote:
    def GetText(self):
        return "M6 x 12 prof. 8"


class FakePosition:
    def GetPosition(self):
        return (0.01, 0.02, 0.0)


class FakeDimension:
    FullName = "D1@Sketch1"
    Type = 0

    def GetSystemValue2(self, configuration):
        return 0.02

    def IsReference(self):
        return False


class FakeDisplayDimension:
    def GetDimension2(self, index):
        return FakeDimension()

    def GetText(self):
        return "Ø20"

    def GetAnnotation(self):
        return FakePosition()


class FakeAnnotation:
    def __init__(self, annotation_type, specific, next_annotation=None):
        self.annotation_type = annotation_type
        self.specific = specific
        self.next_annotation = next_annotation

    def GetType(self):
        return self.annotation_type

    def GetTypeName2(self):
        return "Dimension" if self.annotation_type == 1 else "Note"

    def GetSpecificAnnotation(self):
        return self.specific

    def GetPosition(self):
        return (0.01, 0.02, 0.0)

    def GetNext2(self):
        return self.next_annotation


class FakeView:
    Type = 7
    ScaleDecimal = 1.0

    def GetName2(self):
        return "Vue de face"

    def GetVisible(self):
        return True

    def ReferencedDocument(self):
        return None

    def GetReferencedModelName(self):
        return ""

    def ReferencedConfiguration(self):
        return ""

    def GetDisplayDimensions(self):
        return (FakeDisplayDimension(),)

    def GetNotes(self):
        return (FakeNote(),)

    def GetFirstAnnotation2(self):
        return None

    def GetNextView(self):
        return None


class FakeDrawing:
    def GetFirstView(self):
        return FakeView()


class FakeFeature:
    Name = "Extrusion1"

    def GetTypeName2(self):
        return "Boss"

    def IsSuppressed(self):
        return False

    def GetFirstDisplayDimension(self):
        return FakeDisplayDimension()

    def GetFirstSubFeature(self):
        return None

    def GetNextFeature(self):
        return None


class FakePart:
    FirstFeature = FakeFeature()

    def GetType(self):
        return 1


class FakeOpenDocument:
    def __init__(self, path, title, read_only=True):
        self.path = path
        self.title = title
        self.read_only = read_only

    def GetPathName(self):
        return self.path

    def GetTitle(self):
        return self.title

    def IsOpenedReadOnly(self):
        return self.read_only


class FakeOpenApp:
    def __init__(self, documents=(), close_succeeds=True):
        self.documents = list(documents)
        self.close_succeeds = close_succeeds
        self.close_calls = []

    def GetDocuments(self):
        return tuple(self.documents)

    def CloseDoc(self, title):
        self.close_calls.append(title)
        if self.close_succeeds:
            self.documents = [doc for doc in self.documents if doc.title != title]


class FakeUnreadableOpenDocument:
    def GetPathName(self):
        raise RuntimeError("COM path lookup failed")


class FakeSheetFormatView(FakeView):
    def GetDisplayDimensions(self):
        return None


class FakeSheetFormatDrawing:
    def GetFirstView(self):
        return FakeSheetFormatView()


class FakeUnknownTypeAnnotation(FakeAnnotation):
    def GetTypeName2(self):
        return "Unknown"


class FakeUnknownTypeAnnotationView(FakeView):
    def GetDisplayDimensions(self):
        return ()

    def GetNotes(self):
        return ()

    def GetFirstAnnotation2(self):
        return FakeUnknownTypeAnnotation(-1, FakeDisplayDimension())


class FakeAnnotationOnlyView(FakeView):
    def GetDisplayDimensions(self):
        raise AttributeError("GetDisplayDimensions unavailable")

    def GetNotes(self):
        raise AttributeError("GetNotes unavailable")

    def GetFirstAnnotation2(self):
        note = FakeAnnotation(2, FakeNote())
        dimension = FakeAnnotation(1, FakeDisplayDimension(), note)
        return dimension


class FakeAnnotationOnlyDrawing:
    def GetFirstView(self):
        return FakeAnnotationOnlyView()


class SnapshotSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.old_sw_get = snapshot.sw_get
        self.old_typeinfo = snapshot.typeinfo
        snapshot.sw_get = fake_sw_get
        snapshot.typeinfo = FakeTypeInfo

    def tearDown(self):
        snapshot.sw_get = self.old_sw_get
        snapshot.typeinfo = self.old_typeinfo

    def test_get3_blank_is_not_a_visual_blank_cartouche(self):
        prop = snapshot.property_payload("Matériau", (1, "", ""), "drawing_sheet:Sheet1")
        self.assertEqual(prop["state"], "api_returned_blank")
        evidence = snapshot.material_evidence(
            [{"properties": [prop]}],
            [{"configuration": "Default", "state": "api_returned_blank"}],
        )
        self.assertEqual(evidence["cartouche_visual_status"], "not_captured")
        self.assertEqual(evidence["custom_property_matches"][0]["property_name"], "Matériau")
        self.assertIn("not evidence", evidence["interpretation"])
        non_material = snapshot.material_evidence(
            [{"properties": [{"name": "Format", "scope": "drawing", "state": "api_returned_value"}]}],
            [],
        )
        self.assertEqual(non_material["custom_property_matches"], [])

    def test_get3_keeps_raw_and_resolved_values_separate(self):
        prop = snapshot.property_payload("Matière", (0, "SW-Matériau@Default", "POM-C"), "model")
        self.assertEqual(prop["raw_value"], "SW-Matériau@Default")
        self.assertEqual(prop["resolved_value"], "POM-C")
        self.assertEqual(prop["get3_result_code"], 0)
        self.assertEqual(prop["state"], "api_returned_value")

    def test_property_scope_reports_names_and_values_without_inference(self):
        cpm = FakeCpm({"Treatment": (1, "", "")})
        doc = FakeDocument({"": cpm})
        result = snapshot.SnapshotReader().collect_property_scope(doc, "", "drawing_document")
        self.assertEqual(result["status"], "api_returned_values")
        self.assertEqual(result["properties"][0]["name"], "Treatment")
        self.assertEqual(result["properties"][0]["state"], "api_returned_blank")

    def test_missing_property_manager_is_not_reported_as_empty(self):
        doc = FakeDocument({})
        result = snapshot.SnapshotReader().collect_property_scope(doc, "Sheet1", "sheet")
        self.assertEqual(result["status"], "property_manager_unavailable")
        self.assertEqual(result["properties"], [])

    def test_sequence_and_numeric_helpers(self):
        self.assertEqual(snapshot.sequence_items(("a", "b")), (True, ["a", "b"]))
        self.assertEqual(snapshot.as_number((1, 0.25)), 1.0)
        self.assertIsNone(snapshot.as_number(True))

    def test_view_chain_preserves_dimension_text_and_note_provenance(self):
        views, references, status = snapshot.collect_view_chain(
            snapshot.SnapshotReader(), FakeDrawing(), "Sheet1", "C:/private/sample.slddrw"
        )
        self.assertEqual(status, "api_returned_values")
        self.assertEqual(references, {})
        self.assertEqual(len(views), 1)
        self.assertEqual(views[0]["dimensions"][0]["display_text"], "Ø20")
        self.assertEqual(views[0]["dimensions"][0]["view_id"], "sheet-0-view-000")
        self.assertEqual(views[0]["notes"][0]["text"], "M6 x 12 prof. 8")
        self.assertEqual(views[0]["notes"][0]["source_methods"], ["GetNotes"])

    def test_sheet_format_view_with_no_dimension_array_is_an_empty_result(self):
        views, _, status = snapshot.collect_view_chain(
            snapshot.SnapshotReader(), FakeSheetFormatDrawing(), "Sheet1",
            "C:/private/sample.slddrw",
        )
        self.assertEqual(status, "api_returned_values")
        self.assertTrue(views[0]["is_sheet_format_view"])
        self.assertEqual(views[0]["dimension_sources"]["GetDisplayDimensions"], "api_returned_none")
        self.assertEqual(views[0]["dimensions_status"], "api_returned_empty")

    def test_annotation_traversal_is_a_fallback_for_dimensions_and_notes(self):
        views, _, status = snapshot.collect_view_chain(
            snapshot.SnapshotReader(), FakeAnnotationOnlyDrawing(), "Sheet1",
            "C:/private/sample.slddrw",
        )
        self.assertEqual(status, "api_returned_values")
        self.assertEqual(views[0]["dimensions_status"], "annotation_fallback")
        self.assertEqual(views[0]["dimensions"][0]["display_text"], "Ø20")
        self.assertEqual(views[0]["notes"][0]["text"], "M6 x 12 prof. 8")
        self.assertEqual(views[0]["annotations_status"], "api_returned_values")

    def test_unknown_annotation_type_is_not_guessed_as_dimension_or_note(self):
        reader = snapshot.SnapshotReader()
        annotations, notes, dimensions, status = reader.collect_annotations(
            FakeUnknownTypeAnnotationView(), "sheet-0-view-001", "view:test"
        )
        self.assertEqual(status, "api_returned_values")
        self.assertEqual(len(annotations), 1)
        self.assertEqual(annotations[0]["annotation_type_api"], -1)
        self.assertEqual(annotations[0]["annotation_type_name_api"], "Unknown")
        self.assertEqual(annotations[0]["specific_text"], "Ø20")
        self.assertEqual(notes, [])
        self.assertEqual(dimensions, [])
        self.assertEqual(reader.errors, [])

    def test_feature_dimensions_keep_configuration_and_feature_identity(self):
        tree = snapshot.SnapshotReader().collect_features(FakePart(), "Default")
        self.assertEqual(tree["status"], "api_returned_values")
        self.assertEqual(tree["configuration"], "Default")
        dimension = tree["features"][0]["dimensions"][0]
        self.assertEqual(dimension["configuration"], "Default")
        self.assertEqual(dimension["feature_id"], "feature-0001")
        self.assertNotIn("view_id", dimension)

    def test_reference_unloaded_with_drawing_is_not_reported_left_open(self):
        app = FakeOpenApp()
        cleanup = {"new_references_closed_read_only": 0, "new_references_left_open": 0}
        snapshot.close_new_model_references(
            app, {"/models/part.sldprt": (True, True)}, cleanup
        )
        self.assertEqual(cleanup["new_references_closed_read_only"], 1)
        self.assertEqual(cleanup["new_references_left_open"], 0)
        self.assertEqual(app.close_calls, [])

    def test_reference_close_uses_live_document_and_verifies_it_is_gone(self):
        doc = FakeOpenDocument("/models/part.sldprt", "part.sldprt")
        app = FakeOpenApp([doc])
        cleanup = {"new_references_closed_read_only": 0, "new_references_left_open": 0}
        snapshot.close_new_model_references(
            app, {"/models/part.sldprt": (True, True)}, cleanup
        )
        self.assertEqual(app.close_calls, ["part.sldprt"])
        self.assertEqual(cleanup["new_references_closed_read_only"], 1)
        self.assertEqual(cleanup["new_references_left_open"], 0)

    def test_reference_that_cannot_be_closed_is_reported_left_open(self):
        doc = FakeOpenDocument("/models/part.sldprt", "part.sldprt")
        app = FakeOpenApp([doc], close_succeeds=False)
        cleanup = {"new_references_closed_read_only": 0, "new_references_left_open": 0}
        snapshot.close_new_model_references(
            app, {"/models/part.sldprt": (True, True)}, cleanup
        )
        self.assertEqual(cleanup["new_references_closed_read_only"], 0)
        self.assertEqual(cleanup["new_references_left_open"], 1)

    def test_preexisting_reference_is_never_closed(self):
        doc = FakeOpenDocument("/models/part.sldprt", "part.sldprt")
        app = FakeOpenApp([doc])
        cleanup = {"new_references_closed_read_only": 0, "new_references_left_open": 0}
        snapshot.close_new_model_references(
            app, {"/models/part.sldprt": (False, True)}, cleanup
        )
        self.assertEqual(app.close_calls, [])
        self.assertEqual(cleanup["new_references_closed_read_only"], 0)
        self.assertEqual(cleanup["new_references_left_open"], 0)

    def test_unreadable_open_document_is_not_mistaken_for_a_closed_reference(self):
        app = FakeOpenApp([FakeUnreadableOpenDocument()])
        cleanup = {"new_references_closed_read_only": 0, "new_references_left_open": 0}
        snapshot.close_new_model_references(
            app, {"/models/part.sldprt": (True, True)}, cleanup
        )
        self.assertEqual(app.close_calls, [])
        self.assertEqual(cleanup["new_references_closed_read_only"], 0)
        self.assertEqual(cleanup["new_references_left_open"], 1)

    def test_partial_diagnostics_expose_only_aggregate_reason_codes(self):
        report = {
            "drawing": {
                "view_chain_status": "api_returned_values",
                "views": [{
                    "is_sheet_format_view": False,
                    "dimensions_status": "api_error",
                    "notes_status": "api_returned_values",
                    "annotations_status": "api_returned_values",
                }],
                "property_scopes": [{
                    "scope": "drawing_sheet:private-sheet-name",
                    "status": "property_manager_unavailable",
                }],
                "source_file_unchanged_during_snapshot": True,
            },
            "direct_model_references": [{
                "inspection_status": "inspected_read_only",
                "property_scopes": [{"status": "api_returned_empty"}],
                "feature_tree": {"status": "api_returned_empty", "features": []},
                "equations": {"equations": []},
                "source_file_unchanged_during_snapshot": True,
            }],
            "cleanup": {
                "drawing_closed_by_script": True,
                "new_references_closed_read_only": 1,
                "new_references_left_open": 0,
            },
            "extraction_errors": [{
                "section": "private-name", "api_member": "GetNames",
                "exception_type": "RuntimeError", "detail": "private-value",
            }],
            "truncations": [],
        }
        partial, _ = snapshot.summarize(report)
        reasons = snapshot.partial_reasons(report)
        diagnostics = snapshot.safe_partial_diagnostics(report)
        self.assertTrue(partial)
        self.assertEqual(reasons, ["dimension_status", "drawing_property_status", "api_errors=1"])
        self.assertIn("dimension_states_drawing_view=api_error:1", diagnostics)
        self.assertIn("drawing_property_states_sheet=property_manager_unavailable:1", diagnostics)
        self.assertIn("api_error_kinds=other/GetNames/RuntimeError:1", diagnostics)
        self.assertNotIn("private-name", diagnostics)
        self.assertNotIn("private-sheet-name", diagnostics)
        self.assertNotIn("private-value", diagnostics)


if __name__ == "__main__":
    unittest.main()
