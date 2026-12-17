import os

"""Tests de la logique PURE d'audit_drawing (aucun COM requis)."""
from sw_agent.tools.audit import analyze, _mm


def _dim(name, view="Vue1", value=0.05, reference=False, pos=None):
    return {"name": name, "view": view, "value_m": value,
            "pos": pos, "reference": reference}


def _feat(name="Boss", ftype="Extrusion", suppressed=False, dims=()):
    return {"name": name, "type": ftype, "suppressed": suppressed, "dims": list(dims)}


# ---------- surcotation ----------

def test_doublon_meme_cote_deux_fois():
    dims = [_dim("D1@Sketch1", "Vue1"), _dim("D1@Sketch1", "Vue2")]
    r = analyze(dims, [])
    kinds = [s["type"] for s in r["surcotation"]]
    assert "doublon" in kinds
    doublon = next(s for s in r["surcotation"] if s["type"] == "doublon")
    assert doublon["vues"] == ["Vue1", "Vue2"]
    assert "2 fois" in doublon["explication"]


def test_cote_reference_signalee():
    r = analyze([_dim("D2@Sketch1", reference=True)], [])
    refs = [s for s in r["surcotation"] if s["type"] == "reference"]
    assert len(refs) == 1
    assert refs[0]["cote"] == "D2@Sketch1"
    assert "référence" in refs[0]["explication"]


def test_chaine_fermee_dans_une_vue():
    #30 +40 =70 dans la même vue → le total est signalé
    dims = [_dim("D1", "Vue1", 0.030), _dim("D2", "Vue1", 0.040),
            _dim("D3", "Vue1", 0.070)]
    r = analyze(dims, [])
    chains = [s for s in r["surcotation"] if s["type"] == "chaine_possible"]
    assert len(chains) == 1
    assert chains[0]["total"]["cote"] == "D3"
    assert {p["cote"] for p in chains[0]["parties"]} == {"D1", "D2"}
    assert chains[0]["total"]["valeur_mm"] == 70.0


def test_chaine_fermee_cotes_de_vues_differentes_ignorees():
    dims = [_dim("D1", "Vue1", 0.030), _dim("D2", "Vue1", 0.040),
            _dim("D3", "Vue2", 0.070)]
    r = analyze(dims, [])
    assert not [s for s in r["surcotation"] if s["type"] == "chaine_possible"]


def test_chaine_fermee_tolerance_001mm():
    dims = [_dim("D1", "V", 0.030), _dim("D2", "V", 0.040),
            _dim("D3", "V", 0.070005)]  #5 µm d'écart → accepté
    r = analyze(dims, [])
    assert [s for s in r["surcotation"] if s["type"] == "chaine_possible"]


def test_sans_fausse_chaine():
    dims = [_dim("D1", "V", 0.030), _dim("D2", "V", 0.040),
            _dim("D3", "V", 0.075)]
    r = analyze(dims, [])
    assert not [s for s in r["surcotation"] if s["type"] == "chaine_possible"]


# ---------- cotes manquantes ----------

def test_feature_sans_cote_sur_plan_signalee():
    features = [_feat("Trou1", "HoleWiz", dims=["D1@Sketch5", "D2@Sketch5"])]
    r = analyze([], features, model_kind="part")
    assert len(r["manquantes"]) == 1
    m = r["manquantes"][0]
    assert m["feature"] == "Trou1"
    assert m["cotes_modele"] == ["D1@Sketch5", "D2@Sketch5"]


def test_feature_cotee_sur_plan_ok():
    features = [_feat("Trou1", "HoleWiz", dims=["D1@Sketch5"])]
    r = analyze([_dim("D1@Sketch5")], features, model_kind="part")
    assert r["manquantes"] == []


def test_cote_omise_dans_feature_partiellement_cotee():
    # Le cas réel : le plan montre la profondeur (D2) mais PAS le Ø extérieur (D1)
    features = [_feat("Boss", "Extrusion", dims=["D1@Sketch1", "D2@Sketch1"])]
    r = analyze([_dim("D2@Sketch1")], features, model_kind="part")
    assert len(r["manquantes"]) == 1
    m = r["manquantes"][0]
    assert m["cotes_absentes"] == ["D1@Sketch1"]
    assert m["cotes_modele"] == ["D1@Sketch1", "D2@Sketch1"]
    assert m["norme"] == "ISO 129-1"
    assert "D1@Sketch1" in m["explication"]


def test_cote_absente_dedupliquee_entre_features():
    features = [
        _feat("Boss", "Extrusion", dims=["D1@Sketch1"]),
        _feat("Sketch1", "ProfileFeature", dims=["D1@Sketch1"]),
    ]
    r = analyze([], features, model_kind="part")
    assert len(r["manquantes"]) == 1
    assert r["manquantes"][0]["cotes_absentes"] == ["D1@Sketch1"]


def test_skip_view():
    from sw_agent.tools.audit import skip_view
    assert skip_view(0, 1, None) is True            # feuille (Type=swDrawingSheet)
    assert skip_view(0, 6, None) is False           # idx0 mais vraie vue si Type le dit
    assert skip_view(3, 1, True) is True            # feuille n'importe où
    assert skip_view(2, None, True) is False        # Type illisible, pas en tête → vue
    assert skip_view(0, None, True) is True         # Type illisible, en tête → feuille
    assert skip_view(1, 6, False) is True           # vue CACHÉE
    assert skip_view(1, 6, True) is False           # vue visible → comptée


def test_features_supprimees_et_ref_ignorees():
    features = [
        _feat("Boss2", "Extrusion", suppressed=True, dims=["D1@Sketch2"]),
        _feat("Pl1", "RefPlane", dims=["D1@Pl1"]),
    ]
    r = analyze([], features, model_kind="part")
    assert r["manquantes"] == []


def test_esquisse_sourcee_maintenant():
    # ProfileFeature n'est plus blacklistée : ses cotes doivent être réclamées
    features = [_feat("Sketch1", "ProfileFeature", dims=["D1@Sketch1"])]
    r = analyze([], features, model_kind="part")
    assert len(r["manquantes"]) == 1
    assert r["manquantes"][0]["cotes_absentes"] == ["D1@Sketch1"]


def test_feature_sans_cotes_modele_ignoree():
    features = [_feat("Move1", "MoveCopyBody")]
    r = analyze([], features, model_kind="part")
    assert r["manquantes"] == []


def test_assemblage_non_analyse():
    features = [_feat("X", "Extrusion", dims=["D1@S"])]
    r = analyze([], features, model_kind="assembly")
    assert r["manquantes"] == []
    assert "assemblage" in r["infos"]["note"]


def test_modele_inconnu_note_dediee():
    r = analyze([], [], model_kind="unknown")
    assert r["manquantes"] == []
    assert "introuvable" in r["infos"]["note"]


# ---------- divers ----------

def test_mm_arrondi():
    assert _mm(0.070005) == 70.005
    assert _mm(0.05) == 50.0


def test_infos_et_reserve():
    r = analyze([_dim("D1", reference=True)], [_feat(dims=["D1"])])
    assert r["infos"]["cotes_analysees"] == 1
    assert r["infos"]["cotes_reference"] == 1
    assert "valider" in r["reserve"]


def test_pick_model_path():
    from sw_agent.tools.audit import pick_model_path
    # l'homonyme du plan gagne, même classé après
    assert pick_model_path(["C:/a/other.SLDPRT", "C:/b/M-26.SLDPRT"], "M-26") == "C:/b/M-26.SLDPRT"
    # seuls .sldprt/.sldasm sont des candidats
    assert pick_model_path(["x.slddrw", "y.sldasm"], "y") == "y.sldasm"
    assert pick_model_path(["x.slddrw"], "x") is None
    assert pick_model_path([], "s") is None
    # sans homonyme → le premier candidat
    assert pick_model_path(["C:/p/zzz.SLDPRT"], "autre") == "C:/p/zzz.SLDPRT"


def test_same_stem_in_folder():
    from sw_agent.tools.audit import same_stem_in_folder
    got = same_stem_in_folder("/d", "Pièce 33", ["notes.txt", "PIÈCE 33.SLDPRT"])
    assert got == os.path.join("/d", "PIÈCE 33.SLDPRT")
    assert same_stem_in_folder("/d", "absent", ["a.sldprt"]) is None
    assert same_stem_in_folder("/d", "x", ["x.slddrw"]) is None

def test_controle_visuel_present():
    """v14 : chaque audit porte la checklist (axes, taraudages, cartouche, moletage)."""
    r = analyze([], [])
    cv = r.get("controle_visuel") or []
    assert len(cv) >= 5
    joined = " ".join(cv)
    assert "axe" in joined
    assert "taraudage" in joined
    assert "moletage" in joined
    assert "redondance" in joined
    assert "read_guidance" in r["reserve"]
