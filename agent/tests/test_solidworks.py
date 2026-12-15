"""Tests du pont SolidWorks sur des doubles Python (le COM n'est pas disponible ici)."""

from __future__ import annotations

import pytest

from ollama_mech_agent import solidworks as sw


class FakeMassProperty:
    Volume = 2.0e-6
    SurfaceArea = 0.03
    Mass = 1.2
    Density = 600.0
    CenterOfMass = (1.0e-3, 2.0e-3, 3.0e-3)
    PrincipleMomentsOfInertia = (1.0e-6, 2.0e-6, 3.0e-6)
    UseSystemUnits = False


class FakeExtension:
    def __init__(self, mass_property=None, error=None):
        self._mass = mass_property
        self._error = error

    def CreateMassProperty(self):
        if self._error is not None:
            raise self._error
        return self._mass


class FakeDocument:
    def __init__(
        self,
        *,
        title="Pièce.SLDPRT",
        doc_type=1,
        extension=None,
        mass=None,
        error=None,
        path=r"C:\MesPieces\Pièce.SLDPRT",
    ):
        self._title = title
        self._doc_type = doc_type
        self._path = path
        self.Extension = (
            extension if extension is not None else FakeExtension(mass_property=mass)
        )
        self._mass = mass
        self._error = error

    def GetTitle(self):
        return self._title

    def GetPathName(self):
        return self._path

    def GetType(self):
        return self._doc_type

    def GetComponents(self, recursive):
        return []

    def CreateMassProperty(self):
        if self._error is not None:
            raise self._error
        return self._mass


class FakeApplication:
    RevisionNumber = "2026"
    Visible = True

    def __init__(self, document, enumeration=True, active_doc_error=None):
        self._document = document
        self._enumeration = enumeration
        self._active_doc_error = active_doc_error

    @property
    def ActiveDoc(self):
        if self._active_doc_error is not None:
            raise AttributeError(self._active_doc_error)
        return self._document

    @property
    def GetFirstDocument(self):
        if not self._enumeration:
            raise AttributeError("SldWorks.Application.GetFirstDocument")
        return lambda: None


def make_bridge(document):
    bridge = sw.SolidWorksBridge()
    bridge._app = FakeApplication(document)
    return bridge


def test_inspect_document_lit_les_proprietes_de_masse():
    bridge = make_bridge(FakeDocument(mass=FakeMassProperty()))
    result = bridge.inspect_document()

    assert result["ok"] is True
    assert result["document"]["type"] == "part"
    props = result["mass_properties"]
    assert props["mass_kg"] == pytest.approx(1.2)
    assert props["volume_mm3"] == pytest.approx(2000.0)
    assert props["volume_cm3"] == pytest.approx(2.0)
    assert props["center_of_mass_mm"] == {"x": 1.0, "y": 2.0, "z": 3.0}
    assert props["principal_moments_kg_m2"] == pytest.approx([1.0e-6, 2.0e-6, 3.0e-6])
    assert props["principal_moments_kg_mm2"] == pytest.approx([1.0, 2.0, 3.0])
    assert result["components"] == {"count": 0, "names": []}


def test_inspect_document_replie_sur_la_methode_du_document():
    document = FakeDocument(
        extension=FakeExtension(error=AttributeError("methode absente")),
        mass=FakeMassProperty(),
    )
    result = make_bridge(document).inspect_document()

    assert result["ok"] is True
    assert result["mass_properties"]["mass_kg"] == pytest.approx(1.2)


def test_inspect_document_rend_les_causes_en_echec():
    document = FakeDocument(
        extension=FakeExtension(error=AttributeError("methode absente")),
        mass=None,
        error=RuntimeError("HRESULT 0x80004005"),
    )
    with pytest.raises(sw.SolidWorksError) as excinfo:
        make_bridge(document).inspect_document()

    message = str(excinfo.value)
    assert "IMassProperty" in message
    assert "Extension.CreateMassProperty" in message
    assert "document.CreateMassProperty" in message
    assert "0x80004005" in message


def test_inspect_document_signale_une_replique_inutile():
    document = FakeDocument(extension=FakeExtension(mass_property=None), mass=None)
    with pytest.raises(sw.SolidWorksError) as excinfo:
        make_bridge(document).inspect_document()
    assert "aucune méthode exploitable" in str(excinfo.value)


def test_inspect_document_refuse_un_dessin():
    bridge = make_bridge(FakeDocument(doc_type=3, mass=FakeMassProperty()))
    with pytest.raises(sw.SolidWorksError) as excinfo:
        bridge.inspect_document()
    assert "dessin" in str(excinfo.value)


def test_status_rend_le_type_et_les_caps():
    bridge = make_bridge(FakeDocument(mass=FakeMassProperty()))
    status = bridge.status()

    assert status["connected"] is True
    assert status["active_document_type"] == 1
    assert status["capabilities"]["mass_properties"] is True
    # Le document actif figure dans la liste même si l'énumération ne renvoie rien.
    assert status["open_document_count"] == 1

def test_list_documents_replie_sur_le_document_actif():
    bridge = sw.SolidWorksBridge()
    bridge._app = FakeApplication(FakeDocument(mass=FakeMassProperty()), enumeration=False)

    documents = bridge.list_documents()

    assert [item["title"] for item in documents] == ["Pièce.SLDPRT"]
    assert documents[0]["active"] is True


def test_status_reste_utilisable_sans_enumerations():
    bridge = sw.SolidWorksBridge()
    bridge._app = FakeApplication(FakeDocument(mass=FakeMassProperty()), enumeration=False)

    status = bridge.status()

    assert status["connected"] is True
    assert status["open_document_count"] == 1
    assert status["capabilities"]["mass_properties"] is True
    assert status["capabilities"]["document_enumeration"] is False


def test_status_rend_l_erreur_du_document_actif():
    bridge = sw.SolidWorksBridge()
    bridge._app = FakeApplication(None, active_doc_error="ActiveDoc indisponible")

    status = bridge.status()

    assert status["active_document_title"] is None
    assert status["active_document_error"] == "AttributeError: ActiveDoc indisponible"
    assert status["open_document_count"] == 0


class FakeApplicationOpenDoc6(FakeApplication):
    def GetOpenDocSpec(self, path):
        raise AttributeError("SldWorks.Application.GetOpenDocSpec")

    def OpenDoc6(self, path, doc_type, options, errors, warnings):
        return 0


class FakeApplicationNoOpening(FakeApplication):
    def GetOpenDocSpec(self, path):
        raise AttributeError("SldWorks.Application.GetOpenDocSpec")

    def OpenDoc6(self, path, doc_type, options, errors, warnings):
        raise RuntimeError("refus")


def test_open_document_replie_sur_open_doc6(tmp_path):
    path = tmp_path / "Pièce.SLDPRT"
    path.write_text("")
    bridge = sw.SolidWorksBridge()
    bridge._app = FakeApplicationOpenDoc6(FakeDocument(mass=FakeMassProperty()))

    document = bridge.open_document(path)

    assert document is not None


def test_open_document_signale_les_deux_echecs(tmp_path):
    path = tmp_path / "Pièce.SLDPRT"
    path.write_text("")
    bridge = sw.SolidWorksBridge()
    bridge._app = FakeApplicationNoOpening(FakeDocument())

    with pytest.raises(sw.SolidWorksError) as excinfo:
        bridge.open_document(path)

    message = str(excinfo.value)
    assert "GetOpenDocSpec" in message
    assert "OpenDoc6" in message
    assert "refus" in message


def test_open_document_reutilise_le_document_deja_actif(tmp_path):
    path = tmp_path / "Pièce.SLDPRT"
    path.write_text("")
    document = FakeDocument(mass=FakeMassProperty(), path=str(path))
    bridge = sw.SolidWorksBridge()
    bridge._app = FakeApplication(document)

    assert bridge.open_document(path) is document


def test_inspect_document_nomme_le_type_en_echec():
    document = FakeDocument(
        extension=FakeExtension(error=AttributeError("CreateMassProperty")),
        mass=None,
        error=RuntimeError("refus"),
    )
    with pytest.raises(sw.SolidWorksError) as excinfo:
        make_bridge(document).inspect_document()
    assert "type pièce" in str(excinfo.value)


def test_recherche_d_instance_sans_com_est_sereine():
    bridge = sw.SolidWorksBridge()
    assert bridge._find_instance_with_document() is None
