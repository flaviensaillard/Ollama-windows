"""Pure tests for snapshot semantics; no SolidWorks or Windows COM is required."""
from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import snapshot_solidworks as snapshot


class FakeByRef:
    def __init__(self, value=""):
        self.value = value


class FakeCpm:
    def __init__(self, values):
        self.values = values

    def GetNames(self):
        return tuple(self.values)

    def Get3(self, name, use_cached, raw, resolved):
        result = self.values[name]
        if isinstance(result, (list, tuple)) and len(result) >= 3:
            raw.value = result[-2]
            resolved.value = result[-1]
            return result[0]
        return result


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

    @staticmethod
    def flag_members(obj, *members):
        obj.flagged_members.extend(members)
        return len(members)


class FakeNote:
    def GetText(self):
        return "M6 x 12 prof. 8"


class FakePosition:
    def GetPosition(self):
        return (0.01, 0.02, 0.0)


class FakeTolerance:
    def __init__(self):
        self.flagged_members = []
        # Raw values remain as returned; schema does not interpret their relation to nominal.
        self.GetMinValue = -0.0001
        self.GetMaxValue = 0.0002


class FakeDimension:
    FullName = "D1@Sketch1"
    Type = 0
    SystemValue = 0.02
    Tolerance = FakeTolerance()

    def GetSystemValue2(self, configuration):
        return 0.025

    def GetToleranceType(self):
        return 2

    def IsReference(self):
        return False


class FakeDisplayDimension:
    def __init__(self, text_parts=None):
        self.text_parts = text_parts or {1: "Ø", 2: "", 3: "", 4: ""}
        self.text_calls = []
        self.dimension_indices = []

    def GetDimension2(self, index):
        self.dimension_indices.append(index)
        return FakeDimension()

    def GetText(self, which_text):
        self.text_calls.append(which_text)
        return self.text_parts.get(which_text, "")

    def GetAnnotation(self):
        return FakePosition()


class com_error(Exception):
    def __init__(self, hresult, private_detail):
        self.hresult = hresult
        super().__init__(hresult, private_detail)


class FakeBrokenDisplayDimension(FakeDisplayDimension):
    def GetDimension2(self, index):
        raise com_error(-2147352571, "private model detail")

    def GetDimension(self):
        raise com_error(-2147352562, "private fallback detail")


class FakeFailingTextDisplayDimension(FakeDisplayDimension):
    def GetText(self, which_text):
        raise com_error(-2147352571, "private dimension text")


class FakeUnboundDisplayDimension:
    def __init__(self):
        self.typed = FakeDisplayDimension()
        self._oleobj_ = self.typed

    def GetDimension2(self, index):
        raise AttributeError("IDispatch member is not exposed on this proxy")

    def GetDimension(self):
        raise AttributeError("IDispatch member is not exposed on this proxy")


class FakeWin32Client:
    @staticmethod
    def CastTo(obj, interface):
        if interface not in {"IDisplayDimension", "ISheet"}:
            raise AttributeError("unexpected interface")
        return obj.typed


class FakeLateBoundTypeInfo(FakeTypeInfo):
    @staticmethod
    def is_late_bound(obj):
        return isinstance(obj, FakeLateBoundDisplayDimension)


class FakeLateBoundDisplayDimension(FakeUnboundDisplayDimension):
    def __init__(self):
        super().__init__()
        self.flagged_members = []

    def GetDimension2(self, index):
        if "GetDimension2" not in self.flagged_members:
            raise AttributeError("member has not been flagged")
        return self.typed.GetDimension2(index)

    def GetText(self, which_text):
        if "GetText" not in self.flagged_members:
            raise AttributeError("member has not been flagged")
        return self.typed.GetText(which_text)

    def GetAnnotation(self):
        if "GetAnnotation" not in self.flagged_members:
            raise AttributeError("member has not been flagged")
        return self.typed.GetAnnotation()


class FakeCastToTypeErrorClient:
    class dynamic:
        @staticmethod
        def Dispatch(raw):
            return raw

    @staticmethod
    def CastTo(obj, interface):
        raise TypeError("private CastTo implementation detail")


class FakeFailingCpm:
    def GetNames(self):
        return ("Treatment",)

    def Get3(self, name, use_cached, raw, resolved):
        raise com_error(-2147352571, "private property detail")


class FakeAnnotation:
    def __init__(self, annotation_type, specific, next_annotation=None):
        self.annotation_type = annotation_type
        self.specific = specific
        self.next_annotation = next_annotation
        self.flagged_members = []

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


class FakeSheetView:
    def __init__(self, name, model_path=None, configuration="", name2=None):
        self.Name = name
        self.name2 = name2
        self.model_path = model_path
        self.configuration = configuration

    def GetName2(self):
        return self.name2 if self.name2 is not None else self.Name

    def ReferencedConfiguration(self):
        return self.configuration

    def ReferencedDocument(self):
        return None

    def GetReferencedModelName(self):
        return self.model_path or ""


class FakeSheet:
    def __init__(self, custom_property_view, views=()):
        self.CustomPropertyView = custom_property_view
        self.views = tuple(views)
        self.flagged_members = []

    def GetViews(self):
        return self.views


class FakeUnboundSheet:
    def __init__(self, custom_property_view, views=()):
        self.CustomPropertyView = custom_property_view
        self.typed = FakeSheet(custom_property_view, views)
        self.flagged_members = []

    def GetViews(self):
        raise AttributeError("ISheet member is not exposed on this proxy")


class FakeDrawingWithSheet:
    def __init__(self, custom_property_view, views=()):
        self.sheet = FakeSheet(custom_property_view, views)

    def Sheet(self, name):
        return self.sheet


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


class FakeAssemblyComponent:
    def __init__(self, instance_name, path, configuration="Default", parent=None,
                 suppressed=False, model_doc=None):
        self.Name2 = instance_name
        self.flagged_members = []
        self.path = path
        self.configuration = configuration
        self.parent = parent
        self.suppressed = suppressed
        self.model_doc = model_doc

    def GetPathName(self):
        return self.path

    def ReferencedConfiguration(self):
        return self.configuration

    def IsSuppressed(self):
        return self.suppressed

    def GetSuppression(self):
        return 2

    def GetParent(self):
        return self.parent

    def GetModelDoc2(self):
        return self.model_doc


class FakeAssembly:
    def __init__(self, components):
        self.components = tuple(components)
        self.flagged_members = []

    def GetComponents(self, top_level_only):
        self.top_level_only = top_level_only
        return self.components


class FakeConfigurationDocument:
    def __init__(self, names):
        self.names = names
        self.flagged_members = []

    def GetConfigurationNames(self):
        return tuple(self.names)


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


class FakeNativeModelDocument(FakeOpenDocument):
    def GetType(self):
        return 1


class FakeNativeModelApp(FakeOpenApp):
    def __init__(self, documents=()):
        super().__init__(documents)
        self.ActiveDoc = self.documents[-1] if self.documents else None
        self.activated_titles = []
        self.open_doc_options = []

    def OpenDoc6(self, path, document_type, options, configuration, errors, warnings):
        self.open_doc_options.append(options)
        document = FakeNativeModelDocument(path, Path(path).name, read_only=True)
        self.documents.append(document)
        self.ActiveDoc = document
        return document

    def CloseDoc(self, title):
        super().CloseDoc(title)
        if self.ActiveDoc is not None and self.ActiveDoc.title == title:
            self.ActiveDoc = self.documents[-1] if self.documents else None

    def ActivateDoc3(self, title, rebuild, options, errors):
        self.activated_titles.append(title)
        self.ActiveDoc = next((doc for doc in self.documents if doc.title == title), None)
        return self.ActiveDoc


class FakeUnreadableOpenDocument:
    def GetPathName(self):
        raise RuntimeError("COM path lookup failed")


class FakeBrokenDimensionView(FakeView):
    def GetDisplayDimensions(self):
        return (FakeBrokenDisplayDimension(),)


class FakeBrokenDimensionDrawing:
    def GetFirstView(self):
        return FakeBrokenDimensionView()


class FakeSheetFormatView(FakeView):
    def GetDisplayDimensions(self):
        return None


class FakeSheetFormatDrawing:
    def GetFirstView(self):
        return FakeSheetFormatView()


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
        self.old_make_byref_bstr = snapshot.make_byref_bstr
        self.old_win32_client = snapshot.win32_client
        snapshot.sw_get = fake_sw_get
        snapshot.typeinfo = FakeTypeInfo
        snapshot.make_byref_bstr = FakeByRef

    def tearDown(self):
        snapshot.sw_get = self.old_sw_get
        snapshot.typeinfo = self.old_typeinfo
        snapshot.make_byref_bstr = self.old_make_byref_bstr
        snapshot.win32_client = self.old_win32_client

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
        self.assertEqual(prop["get3_return_value"], 0)
        self.assertEqual(prop["state"], "api_returned_value")

    def test_property_scope_reports_names_and_values_without_inference(self):
        cpm = FakeCpm({"Treatment": (1, "", "")})
        doc = FakeDocument({"": cpm})
        result = snapshot.SnapshotReader().collect_property_scope(doc, "", "drawing_document")
        self.assertEqual(result["status"], "api_returned_values")
        self.assertEqual(result["properties"][0]["name"], "Treatment")
        self.assertEqual(result["properties"][0]["state"], "api_returned_blank")
        self.assertEqual(result["properties"][0]["get3_return_value"], 1)
        self.assertEqual(result["properties"][0]["raw_value"], "")
        self.assertEqual(result["properties"][0]["resolved_value"], "")

    def test_get3_errors_keep_hresult_and_count_without_private_message(self):
        reader = snapshot.SnapshotReader()
        doc = FakeDocument({"": FakeFailingCpm()})
        result = reader.collect_property_scope(doc, "", "drawing_document")
        self.assertEqual(result["status"], "partial_api_error")
        self.assertEqual(result["properties"][0]["state"], "get_value_api_error")
        self.assertEqual(reader.errors[0]["api_member"], "Get3")
        self.assertEqual(reader.errors[0]["hresult"], "0x80020005")
        self.assertEqual(reader.errors[0]["count"], 1)
        self.assertNotIn("private property detail", str(reader.errors))
        reader.note_error("properties", "Get3", com_error(-2147352571, "another private message"))
        self.assertEqual(reader.errors[0]["count"], 2)
        self.assertNotIn("another private message", str(reader.errors))
        diagnostics = snapshot.safe_partial_diagnostics({"extraction_errors": reader.errors})
        self.assertIn("api_error_kinds=properties/Get3/com_error/0x80020005/unspecified:2", diagnostics)
        self.assertNotIn("private", diagnostics)

    def test_sheet_custom_properties_resolve_through_the_configured_model_view(self):
        reader = snapshot.SnapshotReader()
        views = [
            {"view_id": "sheet-0-view-000", "view_name": "Sheet1", "model_id": None,
             "referenced_configuration": None},
            {"view_id": "sheet-0-view-001", "view_name": "Vue de face", "model_id": "model-hash",
             "referenced_configuration": "Default"},
        ]
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet("Vue de face", [
                FakeSheetView("Vue de face", name2="alternate-name"),
            ]), "Sheet1", views, "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "resolved_model_view")
        self.assertEqual(source["sheet_view_count"], 1)
        self.assertEqual(source["sheet_view_names_read"], 1)
        self.assertEqual(source["sheet_view_name_match_count"], 1)
        self.assertEqual(source["source_view_id"], "sheet-0-view-001")
        self.assertEqual(source["source_model_id"], "model-hash")
        self.assertEqual(source["model_property_scope"], "model_configuration:Default")
        self.assertEqual(reader.errors, [])

    def test_default_custom_property_view_uses_first_drawing_view_in_api_chain(self):
        reader = snapshot.SnapshotReader()
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet("Par défaut", [
                FakeSheetView("Vue A"), FakeSheetView("Vue B"),
            ]), "Sheet1", [
                {"view_id": "sheet-0-view-000", "view_name": "Sheet1",
                 "is_sheet_format_view": True, "model_id": None,
                 "referenced_configuration": None},
                {"view_id": "sheet-0-view-001", "view_name": "Vue A",
                 "is_sheet_format_view": False, "model_id": "model-a",
                 "referenced_configuration": "Config A"},
                {"view_id": "sheet-0-view-002", "view_name": "Vue B",
                 "is_sheet_format_view": False, "model_id": "model-b",
                 "referenced_configuration": "Config B"},
            ], "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "resolved_model_view")
        self.assertEqual(source["custom_property_view_mode"], "default")
        self.assertEqual(source["source_view_id"], "sheet-0-view-001")
        self.assertEqual(source["source_model_id"], "model-a")
        self.assertEqual(source["source_configuration"], "Config A")
        self.assertEqual(source["model_property_scope"], "model_configuration:Config A")
        self.assertEqual(source["source_resolution_method"],
                         "default_first_drawing_view_in_chain")

    def test_default_custom_property_view_does_not_confuse_a_named_default_view(self):
        reader = snapshot.SnapshotReader()
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet("Default", [FakeSheetView("Default")]), "Sheet1", [
                {"view_id": "sheet-0-view-000", "is_sheet_format_view": True,
                 "model_id": None, "referenced_configuration": None},
                {"view_id": "sheet-0-view-001", "is_sheet_format_view": False,
                 "model_id": "model-a", "referenced_configuration": "Config A"},
            ], "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "custom_property_view_default_name_collision")
        self.assertIsNone(source["source_view_id"])
        self.assertIsNone(source["source_model_id"])

    def test_default_custom_property_view_does_not_skip_unresolved_first_view(self):
        reader = snapshot.SnapshotReader()
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet("default", [FakeSheetView("Vue A"), FakeSheetView("Vue B")]),
            "Sheet1", [
                {"view_id": "sheet-0-view-000", "is_sheet_format_view": True,
                 "model_id": None, "referenced_configuration": None},
                {"view_id": "sheet-0-view-001", "is_sheet_format_view": False,
                 "model_id": None, "referenced_configuration": None},
                {"view_id": "sheet-0-view-002", "is_sheet_format_view": False,
                 "model_id": "model-b", "referenced_configuration": "Config B"},
            ], "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "source_view_has_no_model")
        self.assertEqual(source["source_view_id"], "sheet-0-view-001")
        self.assertIsNone(source["source_model_id"])
        self.assertIsNone(source["model_property_scope"])

    def test_default_custom_property_view_requires_first_view_configuration(self):
        reader = snapshot.SnapshotReader()
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet("default", [FakeSheetView("Vue A"), FakeSheetView("Vue B")]),
            "Sheet1", [
                {"view_id": "sheet-0-view-000", "is_sheet_format_view": True,
                 "model_id": None, "referenced_configuration": None},
                {"view_id": "sheet-0-view-001", "is_sheet_format_view": False,
                 "model_id": "model-a", "referenced_configuration": None},
                {"view_id": "sheet-0-view-002", "is_sheet_format_view": False,
                 "model_id": "model-b", "referenced_configuration": "Config B"},
            ], "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "source_configuration_unavailable")
        self.assertEqual(source["source_view_id"], "sheet-0-view-001")
        self.assertEqual(source["source_model_id"], "model-a")
        self.assertIsNone(source["model_property_scope"])

    def test_sheet_getviews_attribute_error_retries_typed_interface(self):
        snapshot.win32_client = FakeWin32Client
        reader = snapshot.SnapshotReader()
        drawing = FakeDrawingWithSheet("Vue de face")
        drawing.sheet = FakeUnboundSheet(
            "Vue de face", [FakeSheetView("Vue de face")])
        source = reader.collect_sheet_property_source(
            drawing, "Sheet1", [{
                "view_id": "sheet-0-view-001", "view_name": "Vue de face",
                "model_id": "model-hash", "referenced_configuration": "Default",
            }], "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "resolved_model_view")
        self.assertIn("GetViews", drawing.sheet.flagged_members)
        self.assertEqual(reader.errors, [])
        self.assertEqual(reader.binding_fallbacks[("ISheet", "sheet_property_source")], 1)

    def test_sheet_custom_property_source_is_not_guessed_when_unset(self):
        reader = snapshot.SnapshotReader()
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet(""), "Sheet1", [
                {"view_id": "sheet-0-view-001", "view_name": "Vue de face",
                 "model_id": "model-hash", "referenced_configuration": "Default"},
            ], "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "custom_property_view_unset")
        self.assertIsNone(source["source_model_id"])

    def test_sheet_custom_property_source_rejects_ambiguous_sheet_view(self):
        reader = snapshot.SnapshotReader()
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet("Vue de face", [
                FakeSheetView("Vue de face"), FakeSheetView("Vue de face"),
            ]), "Sheet1", [{
                "view_id": "sheet-0-view-001", "view_name": "Vue de face",
                "model_id": "model-hash", "referenced_configuration": "Default",
            }], "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "custom_property_view_ambiguous")
        self.assertIsNone(source["source_model_id"])

    def test_sheet_custom_property_source_resolves_model_if_view_names_differ(self):
        reader = snapshot.SnapshotReader()
        model_path = "/models/part.sldprt"
        model_id = snapshot.path_id(model_path)
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet("CustomView", [FakeSheetView(
                "CustomView", model_path=model_path, configuration="Default",
            )]), "Sheet1", [{
                "view_id": "sheet-0-view-001", "view_name": "DifferentName",
                "model_id": model_id, "referenced_configuration": "Default",
            }], "/drawings/sample.slddrw")
        self.assertEqual(source["status"], "resolved_model_view")
        self.assertEqual(source["source_view_id"], "sheet-0-view-001")
        self.assertEqual(source["source_model_id"], model_id)
        self.assertEqual(source["source_configuration"], "Default")
        self.assertEqual(source["model_property_scope"], "model_configuration:Default")

    def test_sheet_custom_property_source_does_not_guess_missing_configuration(self):
        reader = snapshot.SnapshotReader()
        source = reader.collect_sheet_property_source(
            FakeDrawingWithSheet("Vue de face", [FakeSheetView("Vue de face")]),
            "Sheet1", [{
                "view_id": "sheet-0-view-001", "view_name": "Vue de face",
                "model_id": "model-hash", "referenced_configuration": None,
            }], "C:/private/sample.slddrw")
        self.assertEqual(source["status"], "source_configuration_unavailable")
        self.assertIsNone(source["model_property_scope"])

    def test_missing_property_manager_is_not_reported_as_empty(self):
        doc = FakeDocument({})
        result = snapshot.SnapshotReader().collect_property_scope(doc, "Sheet1", "sheet")
        self.assertEqual(result["status"], "property_manager_unavailable")
        self.assertEqual(result["properties"], [])

    def test_sequence_and_numeric_helpers(self):
        self.assertEqual(snapshot.sequence_items(("a", "b")), (True, ["a", "b"]))
        self.assertEqual(snapshot.as_number((1, 0.25)), 1.0)
        self.assertIsNone(snapshot.as_number(True))

    def test_read_only_guard_blocks_unapproved_member_before_com_dispatch(self):
        calls = []
        snapshot.sw_get = lambda *args: calls.append(args)
        reader = snapshot.SnapshotReader()

        ok, value = reader.call(SimpleNamespace(), "Save3", section="test")

        self.assertFalse(ok)
        self.assertIsNone(value)
        self.assertEqual(calls, [])
        self.assertEqual(len(reader.errors), 1)
        self.assertEqual(reader.errors[0]["api_member"], "read_only_policy_guard")
        self.assertEqual(reader.errors[0]["exception_type"], "ReadOnlyPolicyViolation")
        self.assertNotIn("Save3", str(reader.errors))

    def test_read_only_guard_allows_reviewed_query_members(self):
        marker = object()
        snapshot.sw_get = lambda obj, member, *args: (marker, member, args)
        reader = snapshot.SnapshotReader()

        ok, value = reader.call(SimpleNamespace(), "GetType", section="test")

        self.assertTrue(ok)
        self.assertEqual(value, (marker, "GetType", ()))
        self.assertEqual(reader.errors, [])

    def test_all_raw_bridge_reads_use_the_guarded_dispatch_wrapper(self):
        source = Path(snapshot.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        raw_calls = [node for node in ast.walk(tree)
                     if isinstance(node, ast.Call)
                     and isinstance(node.func, ast.Name)
                     and node.func.id == "sw_get"]
        self.assertEqual(len(raw_calls), 1)
        self.assertIn("return sw_get(obj, member, *args)", source)
        self.assertFalse(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr.casefold().startswith("save")
            for node in ast.walk(tree)
        ))

    def test_dimension_uses_documented_index_and_text_parts(self):
        reader = snapshot.SnapshotReader()
        display_dimension = FakeDisplayDimension()
        record = reader.dimension_record(display_dimension, "view-1", "test", "view:view-1")
        self.assertIsNotNone(record)
        self.assertEqual(display_dimension.dimension_indices, [0])
        self.assertEqual(display_dimension.text_calls, [1, 2, 3, 4])
        self.assertEqual(record["display_text_parts"]["prefix"], "Ø")
        self.assertEqual(record["display_text_part_states"]["suffix"], "api_returned_blank")
        self.assertEqual(record["system_value"], 0.02)
        self.assertEqual(record["system_value_api_state"], "api_returned_value")
        self.assertEqual(record["system_value_api_source"], "IDimension.SystemValue")
        self.assertEqual(record["tolerance"]["status"], "api_returned_values")
        self.assertEqual(record["tolerance"]["tolerance_type_api"], 2)
        self.assertEqual(record["tolerance"]["api_min_value"], -0.0001)
        self.assertEqual(record["tolerance"]["api_max_value"], 0.0002)
        self.assertNotIn("GetMinValue", FakeDimension.Tolerance.flagged_members)
        self.assertNotIn("GetMaxValue", FakeDimension.Tolerance.flagged_members)

    def test_dimension_nominal_falls_back_to_system_value2_when_property_is_unavailable(self):
        class NoSystemValueProperty(FakeDimension):
            @property
            def SystemValue(self):
                raise AttributeError("property is unavailable")

        class FallbackDisplayDimension(FakeDisplayDimension):
            def GetDimension2(self, index):
                return NoSystemValueProperty()

        reader = snapshot.SnapshotReader()
        record = reader.dimension_record(
            FallbackDisplayDimension(), "view-1", "test", "view:view-1")
        self.assertEqual(record["system_value"], 0.025)
        self.assertEqual(record["system_value_api_state"], "api_returned_value")
        self.assertEqual(record["system_value_api_source"], "IDimension.GetSystemValue2")

    def test_dimension_tolerance_none_is_not_inferred_as_zero(self):
        class NoToleranceDimension(FakeDimension):
            Tolerance = None

            def GetToleranceType(self):
                return 0

        class NoToleranceDisplay(FakeDisplayDimension):
            def GetDimension2(self, index):
                return NoToleranceDimension()

        reader = snapshot.SnapshotReader()
        record = reader.dimension_record(NoToleranceDisplay(), "view-1", "test", "view:view-1")
        self.assertEqual(record["tolerance"]["tolerance_type_api"], 0)
        self.assertEqual(record["tolerance"]["tolerance_object_api_state"], "api_returned_none")
        self.assertIsNone(record["tolerance"]["api_min_value"])
        self.assertIsNone(record["tolerance"]["api_max_value"])
        self.assertEqual(record["tolerance"]["status"], "partial_api_returned_none")

    def test_dimension_tolerance_partial_api_error_is_preserved(self):
        class MaximumOnlyTolerance:
            GetMaxValue = 0.0202

        class PartialToleranceDimension(FakeDimension):
            Tolerance = MaximumOnlyTolerance()

        class PartialToleranceDisplay(FakeDisplayDimension):
            def GetDimension2(self, index):
                return PartialToleranceDimension()

        reader = snapshot.SnapshotReader()
        record = reader.dimension_record(PartialToleranceDisplay(), "view-1", "test", "view:view-1")
        self.assertEqual(record["tolerance"]["api_max_value_state"], "api_returned_value")
        self.assertEqual(record["tolerance"]["api_min_value_state"], "api_error")
        self.assertEqual(record["tolerance"]["status"], "partial_api_error")
        self.assertIn("GetMinValue", [error["api_member"] for error in reader.errors])

    def test_dimension_dispatch_attribute_error_retries_typed_interface(self):
        snapshot.win32_client = FakeWin32Client
        reader = snapshot.SnapshotReader()
        display_dimension = FakeUnboundDisplayDimension()
        record = reader.dimension_record(
            display_dimension, "view-1", "GetDisplayDimensions", "view:view-1")
        self.assertIsNotNone(record)
        self.assertEqual(reader.errors, [])
        self.assertEqual(reader.binding_fallbacks[("IDisplayDimension", "GetDisplayDimensions")], 1)
        self.assertEqual(record["display_text_parts"]["prefix"], "Ø")
        diagnostic = snapshot.safe_partial_diagnostics({
            "interface_binding_fallbacks": [{
                "interface": "IDisplayDimension", "context": "GetDisplayDimensions", "count": 1,
            }],
        })
        self.assertIn("com_binding_fallbacks=IDisplayDimension/GetDisplayDimensions:1", diagnostic)

    def test_dimension_dynamic_dispatch_rebinds_when_castto_fails(self):
        snapshot.win32_client = FakeCastToTypeErrorClient
        reader = snapshot.SnapshotReader()
        record = reader.dimension_record(
            FakeUnboundDisplayDimension(), "view-1", "GetDisplayDimensions", "view:view-1")
        self.assertIsNotNone(record)
        self.assertEqual(reader.errors, [])
        self.assertEqual(reader.binding_fallbacks[("IDisplayDimension", "GetDisplayDimensions")], 1)

    def test_late_bound_dimension_retries_after_flagging_the_exact_member(self):
        snapshot.typeinfo = FakeLateBoundTypeInfo
        snapshot.win32_client = FakeCastToTypeErrorClient
        reader = snapshot.SnapshotReader()
        display_dimension = FakeLateBoundDisplayDimension()
        record = reader.dimension_record(
            display_dimension, "view-1", "GetDisplayDimensions", "view:view-1")
        self.assertIsNotNone(record)
        self.assertEqual(reader.errors, [])
        self.assertCountEqual(display_dimension.flagged_members,
                              ["GetDimension2", "GetText", "GetAnnotation"])
        self.assertEqual(reader.binding_fallbacks[("IDisplayDimension", "GetDisplayDimensions")], 3)

    def test_dimension_text_errors_keep_their_hresult_and_partial_state(self):
        reader = snapshot.SnapshotReader()
        record = reader.dimension_record(
            FakeFailingTextDisplayDimension(), "view-1", "test", "view:view-1")
        self.assertIsNotNone(record)
        self.assertEqual(record["display_text_api_state"], "api_error")
        self.assertEqual(reader.errors[0]["api_member"], "GetText")
        self.assertEqual(reader.errors[0]["hresult"], "0x80020005")
        self.assertEqual(reader.errors[0]["count"], 4)
        self.assertEqual(reader.dimension_issue_status("view:view-1", True), "partial_api_error")
        self.assertNotIn("private", str(reader.errors))

    def test_dimension_fallback_errors_are_not_replaced_by_generic_runtime_error(self):
        reader = snapshot.SnapshotReader()
        record = reader.dimension_record(
            FakeBrokenDisplayDimension(), "view-1", "test", "view:view-1")
        self.assertIsNone(record)
        self.assertEqual([error["api_member"] for error in reader.errors],
                         ["GetDimension2", "GetDimension"])
        self.assertEqual([error["hresult"] for error in reader.errors],
                         ["0x80020005", "0x8002000E"])
        self.assertEqual(reader.dimension_issue_status("view:view-1", False), "api_error")
        self.assertNotIn("private", str(reader.errors))

    def test_view_dimension_api_failures_propagate_to_incomplete_status(self):
        reader = snapshot.SnapshotReader()
        views, _, status = snapshot.collect_view_chain(
            reader, FakeBrokenDimensionDrawing(), "Sheet1", "C:/private/sample.slddrw")
        self.assertEqual(status, "api_returned_values")
        self.assertEqual(views[0]["dimensions"], [])
        self.assertEqual(views[0]["dimensions_status"], "api_error")
        self.assertIn("GetDimension2", [error["api_member"] for error in reader.errors])

    def test_view_chain_preserves_dimension_text_and_note_provenance(self):
        views, references, status = snapshot.collect_view_chain(
            snapshot.SnapshotReader(), FakeDrawing(), "Sheet1", "C:/private/sample.slddrw"
        )
        self.assertEqual(status, "api_returned_values")
        self.assertEqual(references, {})
        self.assertEqual(len(views), 1)
        dimension = views[0]["dimensions"][0]
        self.assertEqual(dimension["display_text_parts"]["prefix"], "Ø")
        self.assertEqual(dimension["display_text_api_state"], "api_returned_values")
        self.assertEqual(dimension["view_id"], "sheet-0-view-000")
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

    def test_annotation_specific_method_is_flagged_before_read(self):
        annotation = FakeAnnotation(1, FakeDisplayDimension())

        class SingleAnnotationView:
            def GetFirstAnnotation2(self):
                return annotation

        result = snapshot.SnapshotReader().collect_annotations(
            SingleAnnotationView(), "view-1", "view:view-1")
        self.assertEqual(result[3], "api_returned_values")
        self.assertIn("GetSpecificAnnotation", annotation.flagged_members)

    def test_complete_display_dimension_list_skips_redundant_annotation_dimension_calls(self):
        class UnavailableSpecificDimension(FakeAnnotation):
            def __init__(self):
                super().__init__(1, FakeDisplayDimension())
                self.specific_calls = 0

            def GetSpecificAnnotation(self):
                self.specific_calls += 1
                raise RuntimeError("unneeded specific annotation")

        annotation = UnavailableSpecificDimension()

        class AnnotatedView(FakeView):
            def GetFirstAnnotation2(self):
                return annotation

        class Drawing:
            def GetFirstView(self):
                return AnnotatedView()

        reader = snapshot.SnapshotReader()
        views, _, status = snapshot.collect_view_chain(
            reader, Drawing(), "Sheet1", "C:/private/sample.slddrw")
        self.assertEqual(status, "api_returned_values")
        self.assertEqual(views[0]["dimensions_status"], "api_returned_values")
        self.assertEqual(len(views[0]["dimensions"]), 1)
        self.assertEqual(annotation.specific_calls, 0)
        self.assertEqual(reader.errors, [])

    def test_annotation_traversal_is_a_fallback_for_dimensions_and_notes(self):
        views, _, status = snapshot.collect_view_chain(
            snapshot.SnapshotReader(), FakeAnnotationOnlyDrawing(), "Sheet1",
            "C:/private/sample.slddrw",
        )
        self.assertEqual(status, "api_returned_values")
        self.assertEqual(views[0]["dimensions_status"], "annotation_fallback")
        self.assertEqual(views[0]["dimensions"][0]["display_text_parts"]["prefix"], "Ø")
        self.assertEqual(views[0]["notes"][0]["text"], "M6 x 12 prof. 8")
        self.assertEqual(views[0]["annotations_status"], "api_returned_values")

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

    def test_ambiguous_document_title_is_never_used_to_close_a_reference(self):
        new_document = FakeOpenDocument("/new/part.sldprt", "part.sldprt")
        preexisting_document = FakeOpenDocument("/existing/part.sldprt", "part.sldprt")
        app = FakeOpenApp([new_document, preexisting_document])
        cleanup = {"new_references_closed_read_only": 0, "new_references_left_open": 0}
        snapshot.close_new_model_references(
            app, {"/new/part.sldprt": (True, True)}, cleanup
        )
        self.assertEqual(app.close_calls, [])
        self.assertEqual(app.documents, [new_document, preexisting_document])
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

    def test_snapshot_refuses_to_track_unidentifiable_preexisting_documents(self):
        with self.assertRaisesRegex(RuntimeError, "path could not be verified"):
            snapshot.verified_open_document_paths(
                FakeOpenApp([FakeUnreadableOpenDocument()]))

    def test_missing_dimension_tolerance_data_marks_snapshot_partial(self):
        report = {
            "drawing": {
                "views": [{
                    "is_sheet_format_view": False,
                    "dimensions": [{"tolerance": {"status": "partial_api_error"}}],
                }],
            },
        }
        reasons = snapshot.partial_reasons(report)
        diagnostics = snapshot.safe_partial_diagnostics(report)
        self.assertIn("dimension_tolerance_status", reasons)
        self.assertIn("dimension_tolerance_states_drawing_view=partial_api_error:1", diagnostics)

    def test_all_zero_nominal_values_are_flagged_as_a_snapshot_warning(self):
        dimensions = [{
            "system_value": 0.0,
            "system_value_api_state": "api_returned_value",
            "tolerance": {"status": "api_returned_values"},
        } for _ in range(5)]
        report = {"drawing": {"views": [{"dimensions": dimensions}]}}
        reasons = snapshot.partial_reasons(report)
        diagnostics = snapshot.safe_partial_diagnostics(report)
        self.assertIn("dimension_system_values_all_zero=5", reasons)
        self.assertIn("dimension_system_values_all_zero=5", diagnostics)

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
                "sheet_property_sources": [{
                    "sheet_name": "private-sheet-name",
                    "custom_property_view": "private-view-name",
                    "status": "custom_property_view_unmatched",
                    "sheet_view_count": 4,
                    "sheet_view_names_read": 4,
                    "sheet_view_name_match_count": 0,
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
            "interface_binding_fallbacks": [{
                "interface": "C:/private/interface-name", "context": "private-view-name",
                "count": 4,
            }],
            "truncations": [],
        }
        partial, _ = snapshot.summarize(report)
        reasons = snapshot.partial_reasons(report)
        diagnostics = snapshot.safe_partial_diagnostics(report)
        self.assertTrue(partial)
        self.assertEqual(reasons, ["dimension_status", "drawing_property_status",
                                   "drawing_sheet_property_source_status", "api_errors=1"])
        self.assertIn("dimension_states_drawing_view=api_error:1", diagnostics)
        self.assertIn("drawing_property_states_sheet=property_manager_unavailable:1", diagnostics)
        self.assertIn("drawing_sheet_property_source_states=custom_property_view_unmatched:1", diagnostics)
        self.assertIn("drawing_sheet_view_lookup=views:4,names_read:4,matches:0", diagnostics)
        self.assertIn("api_error_kinds=other/GetNames/RuntimeError/no_hresult/unspecified:1", diagnostics)
        self.assertIn("com_binding_fallbacks=other/unspecified:4", diagnostics)
        self.assertNotIn("private-name", diagnostics)
        self.assertNotIn("private-sheet-name", diagnostics)
        self.assertNotIn("private-value", diagnostics)
        self.assertNotIn("private/interface-name", diagnostics)
        self.assertNotIn("private-view-name", diagnostics)

    def test_configuration_names_are_read_without_activation(self):
        document = FakeConfigurationDocument(["Default", "Config-B"])
        names, status = snapshot.collect_configuration_names(snapshot.SnapshotReader(), document)
        self.assertEqual(names, ["Default", "Config-B"])
        self.assertEqual(status, "api_returned_values")
        self.assertIn("GetConfigurationNames", document.flagged_members)

    def test_assembly_component_snapshot_hashes_paths_and_keeps_occurrences(self):
        with tempfile.TemporaryDirectory() as directory:
            part_path = Path(directory) / "part.SLDPRT"
            part_path.write_bytes(b"local test fixture")
            parent = FakeAssemblyComponent("Subassembly-1", "")
            components = [
                FakeAssemblyComponent("Part-1", str(part_path), parent=parent,
                                      model_doc=FakePart()),
                FakeAssemblyComponent("Part-2", str(part_path), parent=parent,
                                      model_doc=FakePart()),
            ]
            assembly = FakeAssembly(components)
            result = snapshot.collect_assembly_components(
                snapshot.SnapshotReader(), assembly,
                str(Path(directory) / "root.sldasm"), "Default")
        self.assertEqual(assembly.top_level_only, False)
        self.assertIn("GetComponents", assembly.flagged_members)
        self.assertEqual(result["status"], "api_returned_values")
        self.assertEqual(result["component_count_recorded"], 2)
        self.assertEqual(result["unique_model_reference_count"], 1)
        self.assertEqual(result["components"][0]["instance_name"], "Part-1")
        self.assertEqual(result["components"][0]["parent_instance_name"], "Subassembly-1")
        self.assertEqual(result["components"][0]["model_document_type"], "part")
        self.assertTrue(result["components"][0]["file_exists"])
        for member in ("GetPathName", "GetSuppression", "GetParent", "GetModelDoc2"):
            self.assertIn(member, components[0].flagged_members)
        self.assertNotIn(str(directory), str(result))
        self.assertNotIn("path", result["components"][0])

    def test_virtual_or_unresolved_component_is_not_guessed_from_its_name(self):
        assembly = FakeAssembly([FakeAssemblyComponent("VirtualPart-1", "")])
        result = snapshot.collect_assembly_components(
            snapshot.SnapshotReader(), assembly, "/assemblies/root.sldasm", "Default")
        component = result["components"][0]
        self.assertIsNone(component["model_id"])
        self.assertIsNone(component["file_exists"])
        self.assertEqual(component["instance_name"], "VirtualPart-1")
        self.assertEqual(result["status"], "api_returned_values")

    def test_standalone_snapshot_reactivates_previously_active_document(self):
        with tempfile.TemporaryDirectory() as directory:
            model_path = Path(directory) / "selected.SLDPRT"
            model_path.write_bytes(b"local test fixture")
            previous = FakeOpenDocument(str(Path(directory) / "previous.SLDPRT"),
                                        "previous.SLDPRT")
            app = FakeNativeModelApp([previous])
            client = SimpleNamespace(
                GetActiveObject=lambda program_id: app,
                dynamic=SimpleNamespace(Dispatch=lambda dispatch: dispatch),
            )
            with patch.object(snapshot, "win32_client", client), \
                    patch.object(snapshot, "typeinfo", FakeTypeInfo), \
                    patch.object(snapshot, "sw_get", fake_sw_get), \
                    patch.object(snapshot, "_byref_int", lambda: FakeByRef(0)), \
                    patch.object(snapshot, "collect_model_snapshot_data",
                                 return_value={"active_configuration": "Default"}):
                report = snapshot.inspect_native_model_file(str(model_path))

        self.assertEqual(app.open_doc_options, [3])
        self.assertEqual(app.activated_titles, ["previous.SLDPRT"])
        self.assertIs(app.ActiveDoc, previous)
        self.assertTrue(report["cleanup"]["document_closed_by_script"])
        self.assertTrue(report["document"]["source_file_unchanged_during_snapshot"])

    def test_standalone_model_summary_uses_model_completeness_checks(self):
        report = {
            "document": {
                "type": "part", "opened_read_only": True,
                "source_file_unchanged_during_snapshot": True,
                "configuration_catalog_status": "api_returned_values",
                "configurations_reported": ["Default"],
                "property_scopes": [{"status": "api_returned_empty", "properties": []}],
                "feature_tree": {"status": "api_returned_empty", "features": []},
                "equations": {"status": "api_returned_empty", "equations": []},
                "assembly_structure": {"status": "not_applicable", "components": []},
            },
            "extraction_errors": [], "truncations": [],
            "cleanup": {"document_closed_by_script": True,
                        "new_references_closed_read_only": 0,
                        "new_references_left_open": 0},
        }
        partial, counts = snapshot.summarize(report)
        self.assertFalse(partial)
        self.assertEqual(counts["document_type"], "part")
        self.assertEqual(counts["configurations"], 1)


if __name__ == "__main__":
    unittest.main()
