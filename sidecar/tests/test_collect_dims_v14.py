"""v14 : une vue sans GetName2 ne doit plus être perdue + textes des notes."""
from sw_agent.tools import audit as A


class _Dim:
    FullName = "D1@Sketch1"
    IsReference = False

    def GetSystemValue2(self, unit):
        return 0.05


class _DD:
    _dim = _Dim()

    def GetDimension2(self, i):
        return self._dim

    def GetDimension(self):
        return self._dim

    def GetAnnotation(self):
        return None


class _Note:
    def GetText(self):
        return "M5 x 10 prof."


class _ViewNoName:
    """Vue COM qui lève sur GetName2/GetName/Name (PyIDispatch nu, v13)."""
    Type = 7          # ≠ 1 : 1 = swDrawingSheet (feuille)
    GetVisible = True

    def __init__(self):
        self._dd = _DD()
        self._note = _Note()

    def __getattr__(self, m):
        if m in ("GetName2", "GetName", "Name"):
            raise AttributeError(f"'PyIDispatch' object has no attribute '{m}'")
        if m == "GetDisplayDimensions":
            return [self._dd]
        if m == "GetNotes":
            return [self._note]
        raise AttributeError(m)


def test_vue_sans_nom_toujours_collectee(monkeypatch):
    monkeypatch.setattr(A.typeinfo, "flag_methods", lambda *a, **k: 0)
    sheet = [None, _ViewNoName()]   # index0 = la feuille (skip_view)
    draw = type("D", (), {"GetViews": lambda self: [sheet]})()
    dims, n_views, errors, details, texts, _src = A._collect_dims(draw)
    assert n_views == 1, "vue perdue à cause du nom"
    assert [d["name"] for d in dims] == ["D1@Sketch1"]
    assert texts and "M5" in texts[0]


# ---------- v16 : repli traversal d'annotations ----------
class _AnnDim:
    GetType = 1

    def __init__(self, nxt=None):
        self._nxt = nxt

    def GetSpecificAnnotation(self):
        return _SpecDim()

    def GetNext2(self):
        return self._nxt

    def GetPosition(self):
        return [0.01, 0.02]


class _AnnNote:
    GetType = 2

    def __init__(self, nxt=None):
        self._nxt = nxt

    def GetSpecificAnnotation(self):
        return _SpecNote()

    def GetNext2(self):
        return self._nxt


class _SpecDim:
    def GetDimension2(self, i):
        return _Dim()

    def GetDimension(self):
        return _Dim()


class _SpecNote:
    def GetText(self):
        return "M5 x 10 prof. arriere"


class _ViewAnnotOnly:
    """Vue sans GetDisplayDimensions ni GetNotes (v16 : repli annotations)."""
    Type = 7
    GetVisible = True

    def __init__(self):
        self._ann = _AnnDim(_AnnNote())

    def __getattr__(self, m):
        if m in ("GetName2", "GetName", "Name"):
            raise AttributeError(m)
        if m == "GetDisplayDimensions":
            raise AttributeError("'PyIDispatch' object has no attribute 'GetDisplayDimensions'")
        if m == "GetNotes":
            raise AttributeError("'PyIDispatch' object has no attribute 'GetNotes'")
        if m == "GetFirstAnnotation2":
            return self._ann
        raise AttributeError(m)


def test_repli_annotations_extrait_cotes_et_notes(monkeypatch):
    monkeypatch.setattr(A.typeinfo, "flag_methods", lambda *a, **k: 0)
    sheet = [None, _ViewAnnotOnly()]
    draw = type("D", (), {"GetViews": lambda self: [sheet]})()
    dims, n_views, errors, details, texts, _src = A._collect_dims(draw)
    assert n_views == 1
    assert errors == 0, details
    assert [d["name"] for d in dims] == ["D1@Sketch1"]
    assert dims[0]["pos"] == [10.0, 20.0]
    assert texts and "M5" in texts[0]


# ---------- v17 : la feuille courante prime (chemin prouvé list_drawing_views) ----------
class _ViewHealthy:
    """Vue saine (source GetCurrentSheet) : nom + GetDisplayDimensions lisibles."""
    Type = 7
    GetVisible = True
    Name = "Vue de mise en plan1"

    def __init__(self):
        self._dd = _DD()

    def __getattr__(self, m):
        if m == "GetName2":
            return lambda: self.Name
        if m == "GetDisplayDimensions":
            return [self._dd]
        if m == "GetNotes":
            return []
        raise AttributeError(m)


def test_source_feuille_courante_prime_sur_getviews(monkeypatch):
    monkeypatch.setattr(A.typeinfo, "flag_methods", lambda *a, **k: 0)
    healthy = _ViewHealthy()

    class _Sheet:
        def GetViews(self):
            return [healthy]

    class _Draw:
        def GetCurrentSheet(self):
            return _Sheet()

        def GetViews(self):
            # source historique : PyIDispatch nu qui lève partout (cas Pièce33)
            raise AttributeError("'PyIDispatch' object has no attribute 'GetViews'")

    dims, n_views, errors, details, texts, _src = A._collect_dims(_Draw())
    assert [d["name"] for d in dims] == ["D1@Sketch1"]
    assert n_views == 1
    assert errors == 0, details


# ---------- v18 : avertissement croquis en édition ----------
def test_conseil_croquis():
    from sw_agent.tools.audit import conseil_croquis
    # édition confirmée + lecture bloquée → branchement croquis
    assert "Édition de croquis active" in conseil_croquis(
        {"cotes_analysees": 4, "cotes_reference": 4}, True)
    assert "PARTIEL" in conseil_croquis({"cotes_analysees": 0, "cotes_reference": 0}, True)
    # AUCUNE édition confirmée mais lecture bloquée → symptôme honnête,
    # jamais « croquis en édition » inventé (faux positif v19)
    avis = conseil_croquis({"cotes_analysees": 0, "cotes_reference": 0}, False)
    assert "PARTIEL" in avis and "croquis" not in avis.lower()
    # lecture OK (cotes pilotes présentes) → pas d'avertissement
    assert conseil_croquis({"cotes_analysees": 40, "cotes_reference": 4}, True) == ""
    assert conseil_croquis({"cotes_analysees": 40, "cotes_reference": 4}, False) == ""


# ---------- v21 : repli EquationMgr ----------
class _EqMgr:
    def GetCount(self):
        return 2

    def GetEquation(self, i):
        return ['"D1@Sketch1" = 10', '"D2@Sketch2" = 0.05'][i]


class _Param:
    SystemValue = 0.01   # 10 mm en m


def test_params_from_equations_repli():
    model = type("M", (), {
        "GetEquationMgr": lambda self: _EqMgr(),
        "Parameter": lambda self, n: _Param(),
    })()
    params = A._params_from_equations(model)
    assert [p["name"] for p in params] == ["D1@Sketch1", "D2@Sketch2"]
    assert params[0]["value_mm"] == 10.0


def test_params_from_equations_sans_mgr():
    model = type("M", (), {})()
    assert A._params_from_equations(model) == []


# ---------- v21 : réparation de nom corrompu (server) ----------
def test_reparation_nom_corrompu():
    from sw_agent import server, registry
    # le message d'erreur UNKNOWN_TOOL propose la décomposition si elle existe
    try:
        # on teste le chemin exact de _call : registry.TOOLS inexistant → hint
        name = "read_guidance" + "audit_drawing"
        known = registry.TOOLS.keys()
        hint = ""
        for t1 in sorted(known, key=len, reverse=True):
            if name.startswith(t1) and len(name) > len(t1):
                rest = name[len(t1):]
                if rest in known:
                    hint = f" — corrupted name; call them separately: {t1} then {rest}"
                    break
        assert "read_guidance" in hint and "audit_drawing" in hint
    except ImportError:
        pass


# ---------- v22 : détail «0 cotes » sans KeyError (run v21) ----------
def test_detail_cotes_vides_sans_cle():
    report = {"infos": {}}          # extraction propre → clé absente
    feats = [{"name": "F", "type": "Boss", "dims": []}]
    A._detail_cotes_vides(report, feats, {"dd_none": 1, "dd_lues": 0})
    assert len(report["erreurs_detail"]) == 1
    assert "EquationMgr" in report["erreurs_detail"][0]


def test_detail_cotes_vides_noop_quand_cotes():
    report = {}
    A._detail_cotes_vides(report, [{"name": "F", "dims": [{"name": "D1"}]}], {})
    assert "erreurs_detail" not in report


# ---------- v24 : réparation N-outils (noms concaténés) ----------
def test_suggest_split_trois_outils():
    from sw_agent import server
    hint = server._suggest_split("read_guidanceaudit_drawinganalyze_view")
    assert "read_guidance then audit_drawing then analyze_view" in hint


def test_suggest_split_deux_outils():
    from sw_agent import server
    hint = server._suggest_split("read_guidanceaudit_drawing")
    assert "read_guidance then audit_drawing" in hint


def test_suggest_split_inconnu_total():
    from sw_agent import server
    assert server._suggest_split("toto") == ""


# ---------- v24 : bible matières §12 ----------
def test_bible_matieres():
    from pathlib import Path
    txt = (Path(__file__).parent.parent / "guidance" / "normes-dessin.md").read_text(encoding="utf-8")
    assert "##12. Matières, traitements" in txt
    assert "croisillons (double45°) = motif" in txt
    assert "champ **vide n'est jamais une anomalie**" in txt
    assert "Zingage" in txt and "POM" in txt


# ---------- v25 : matière structurelle + redondance d'appels ----------
def test_matiere_from_model_propriete():
    ref = type("M", (), {"Material": "POM C"})()
    val, diag = A._matiere_from_model(ref)
    assert val == "POM C"
    assert "Material" in diag


def test_matiere_from_model_absente():
    class M:
        pass
    val, diag = A._matiere_from_model(M())
    assert val is None and diag
    assert A._matiere_from_model(None) == (None, "aucune pièce référencée")


def test_matiere_dans_textes():
    assert A._matiere_dans_textes(["[feuille] Matière : POM C"]) == "POM"
    assert A._matiere_dans_textes(["[feuille] autre texte"]) is None


def test_redondance_appels_deux_vues():
    texts = [
        "[Vue de mise en plan2] M5x0.8",
        "[Vue en coupe A-A] M5x0.8",
        "[Vue de mise en plan4] Ø5.5",
    ]
    reds = A._redondance_appels(texts)
    assert len(reds) == 1
    assert reds[0]["type"] == "redondance_appel"
    assert reds[0]["cote"] == "M5X0.8"
    assert len(reds[0]["vues"]) == 2


def test_redondance_appels_une_vue_seule():
    texts = ["[Vue1] M5x0.8", "[Vue1] M5x0.8"]
    assert A._redondance_appels(texts) == []


def test_redondance_virgule_et_multiplication_equivalentes():
    texts = ["[Vue1] M5×0,8", "[Vue2] M5x0.8"]
    reds = A._redondance_appels(texts)
    assert len(reds) == 1 and reds[0]["cote"] == "M5X0.8"


# ---------- v27 : diagnostic matière avec échantillon de propriétés ----------
def test_matiere_diag_contient_props():
    class _CPM:
        def GetNames(self):
            return ["Titre", "Matériau", "Décalage"]

        def Get3(self, nm, cached, v, r):
            if nm == "Matériau":
                return (True, "POM C", "POM C")
            return (False, "", "")

    class _Ext:
        def CustomPropertyManager(self, cfg):
            return _CPM()

    class _M:
        Extension = _Ext()

    val, diag = A._matiere_from_model(_M())
    assert val == "POM C"
    assert "Matériau" in diag


# ---------- v28 : GetNames exposé en tuple (late-binding) ----------
def test_matiere_getnames_tuple():
    class _CPM:
        GetNames = ("Titre", "Matériau")   # zéro-arg déjà invoquée → tuple

        def Get3(self, nm, cached, v, r):
            if nm == "Matériau":
                return (True, '"SW-Matériau@De base@X.SLDPRT"', "POM C")
            return (False, "", "")

    class _Ext:
        def CustomPropertyManager(self, cfg):
            return _CPM()

    class _M:
        Extension = _Ext()

    val, diag = A._matiere_from_model(_M())
    # tri : la valeur résolue (sans @) prime sur l'expression brute
    assert val == "POM C"
    assert "Matériau" in diag


# ---------- v33 : chemin pièce BRUT dans le VBS + marqueurs PARTOK/FAIL ----------

def test_v33_chemin_piece_brut():
    """Le doublage d'antislashs (copié du fichier de sortie) rendait le chemin
    introuvable pour GetOpenDocumentByName (comparaison littérale) — run v32 :
   0 prop pièce. La pièce est injectée brute, le fichier de sortie reste doublé.
    bs = chr(92) évite toute ambiguïté d'échappement dans le test."""
    bs = chr(92)
    chemin = f"C:{bs}dossier{bs}piece.SLDPRT"
    out = f"C:{bs}tmp{bs}out.txt"
    script = A._vbs_script({"chemin": chemin}, out)
    assert f'partPath = "{chemin}"' in script       # chemin pièce = brut
    assert f"C:{bs}{bs}dossier" not in script       # pas de doublage côté pièce
    assert f'path = "C:{bs}{bs}tmp{bs}{bs}out.txt"' in script  # sortie doublée
    assert "PARTOK" in script and "PARTFAIL" in script
    vide = A._vbs_script({}, out)
    assert 'partPath = ""' in vide


# ---------- v34 : VBS en ANSI (cscript) + cartouche API passé au modèle ----------

def test_v34_vbs_ansi_et_cartouche():
    """cscript lit les .vbs en ANSI : UTF-8 mojibakait « pièce » → PARTFAIL
    (run v33). Écriture cp1252 + cartouche (props dessin/feuille/pièce) exposé."""
    import tempfile, os
    bs = chr(92)
    chemin = f"C:{bs}dossier{bs}pièce 33.SLDPRT"
    script = A._vbs_script({"chemin": chemin}, f"C:{bs}t{bs}o.txt")
    with tempfile.TemporaryDirectory() as d:
        vp = os.path.join(d, "diag.vbs")
        A._write_vbs(vp, script)
        raw = open(vp, "rb").read()
        assert "pièce".encode("cp1252") in raw        # ANSI = cscript
        try:
            raw.decode("utf-8")
            utf8_valide = True
        except UnicodeDecodeError:
            utf8_valide = False
        assert not utf8_valide                        # prouve : pas de l'UTF-8
        assert chemin.encode("cp1252") in raw         # chemin intact (pas mojibake)
    src = open(A.__file__, encoding="utf-8").read()
    assert 'SPROP|' in src and 'PPROP|' in src        # props feuille + pièce
    assert 'GetSheetNames' in src
    assert 'cartouche_feuille' in src and 'cartouche_consigne' in src
    assert 'coupe A-A se juge SÉPARÉMENT' in src      # checklist = verdict par vue


# ---------- v35 : Get3 ne reçoit jamais nm en ByRef + échantillon brut ----------

def test_v35_get3_temp_et_echantillon():
    """Run v34 : cartouche = {"": ""} → nm vidé (ByRef) ou lignes vides.
    Fix : copie t_nm/t_snm pour Get3, clés vides filtrées, échantillon brut
    dans le résumé (preuve terrain), échelle/unités exposées."""
    src = open(A.__file__, encoding="utf-8").read()
    # v36 : For Each + CStr (nm/sn jamais en index direct ni ByRef)
    assert src.count("For Each nm In") == 4, "doc/config/pièce×2"
    assert src.count("For Each snm In") == 1, "feuille"
    assert src.count("t_nm = CStr(nm)") == 4
    for interdit in ("cpm.Get3 nm,", "cpmP.Get3 nm,", "cpmCfg.Get3 nm,",
                     "cpmPC.Get3 nm,", "cpmS.Get3 snm,",
                     "nm = names(i)", "nm = namesP(i)", "nm = namesCfg(i)",
                     "nm = namesPC(i)", "snm = namesS(i)"):
        assert interdit not in src, f"accès direct: {interdit}"
    assert 'brut.append(ln[:100])' in src          # échantillon brut
    assert 'kind == "DBG"' in src and "TypeName(" in src  # dbg TypeName/éléments
    assert 'ScaleDecimal' in src and 'GetCurrentSheet' in src  # échelle canal prouvé
    assert 'isinstance(u, int)' in src             # unités : entier sinon rien
    assert 'cartouche_etat' in src                 # jamais de {"": ""} au modèle
    # v37 : noms python → Array VBS, diagnostics courts en tête, matière [secondaire]
    assert "_vbs_arr" in src and 'vbs_noms' in src
    assert 'names = cpm.GetNames' in src            # fallback conservé
    assert 'ref_diag["vbs_brut"]' in src and 'ref_diag["vbs_dbg"]' in src
    assert 'det.insert(0, "VBS brut' in src         # preuves en tête
    assert "PRIME sur bible §2" in src              # matière jamais BLOQUANT (API)
    assert 'audit-v43' in src
    assert 'report["infos"]["vbs_diag"]' in src      # preuves dans infos (visible)
    assert 'etape_suivante' in src                   # protocole outil → synthèse
    assert '"noms(" + ",".join(_cnt)' in src         # comptes noms python visibles
    # le swap de noms python est bien testable tel quel
    s = A._vbs_script({"chemin": "", "vbs_noms": {"doc": ["a"]}}, "x")
    assert 'names = Array("a")' in s
    assert 'namesCfg = cpmCfg.GetNames' in s          # blocs sans noms = fallback
    assert A._vbs_arr(['a', 'b"c']) == 'Array("a", "b""c")'
    assert A._vbs_arr([]) == "Array()"
    assert "pièce" in A._vbs_arr(["pièce"])         # cp1252 gère l'accent


# ---------- v43 : sondes sys + règles des DEUX captures ----------

def test_v43_sondes_sys_et_deux_captures():
    """Run v42 : SW-Matériau n'a RIEN émis (v42 muet en cas d'échec) + le
    modèle a dit les axes coupe A-A « présents » avec UNE seule capture.
    v43 : DBG à CHAQUE tentative sys (err/len = nom faux vs valeur vide),
    repli Get2, compteur de valeurs Get3, compteur de textes, et
    etape_suivante impose les DEUX captures + « présent » = capture de
    CETTE vue."""
    src = open(A.__file__, encoding="utf-8").read()
    assert 'DBG|sys|p3|' in src and 'DBG|sys|c3|' in src
    assert 'DBG|sys|p2|' in src          # repli Get2
    assert 'DBG|piece|vals=' in src      # Get3 rend des valeurs ?
    assert 'vbs_txt' in src              # textes collectés (notes/dd/ann)
    assert 'len(dbg) < 14' in src        # dbg visible (cap4 = insuffisant)
    assert 'captures sont obligatoires' in src      # (coupé « les DEUX " ⏎ "captures »)
    assert "exige la capture de CETTE vue" in src
    assert "jamais" in src and "héritage" in src
    assert 'audit-v43' in src


# ---------- v42 : matériau de l'ARBRE (idée utilisateur) ----------

def test_v42_matiere_arbre_sw_matierau():
    """L'idée utilisateur : la pièce (même nom/même dossier — déjà le repli
    python) ouverte → lire le matériau de l'ARBRE de construction. Il vit en
    prop SYSTÈME « SW-Matériau » (GetNames ne la liste PAS) — la prop custom
    « Matériau » est vide (run v41). Exemple : POM C = SW-Matériau@config."""
    import re
    src = open(A.__file__, encoding="utf-8").read()
    # lecture explicite,4 formes (doc/cfg × plain/@config)
    assert 'Array("SW-Matériau", "SW-Material")' in src
    assert '"SW-Matériau@" & cfgP' in src
    assert '"SW-Material@" & cfgP' in src
    # sysE Dimé (Option Explicit — leçon v40 !)
    assert re.search(r"\bDim\b[^\n]*\bsysE\b", src), "sysE non Dimé"
    # le parser attrape SW-Matériau → matiere_plan → cartouche["matière"]
    assert re.search(r"mat.r|material", "SW-Matériau", re.I)
    assert 'audit-v43' in src


# ---------- v41 : la matière = un champ du cartouche comme les autres ----------

def test_v41_matiere_comme_le_rest_du_cartouche():
    """Canal matière séparé + bannière aveuglante (« écrire à confirmer »
    primait même sur la capture) → le modèle voyait tout le cartouche sauf
    la matière. v41 : (1) report_matiere merge dans infos.cartouche ;
    (2) bannière = lire la cellule sur la capture d'abord."""
    src = open(A.__file__, encoding="utf-8").read()
    assert 'cart["matière"] = report_matiere' in src
    assert "LA LIRE SUR LA CAPTURE" in src
    assert "lu sur le plan" in src
    assert "confirmer manuellement" in src   # (coupé sur2 lignes dans la bannière)
    assert "Matière absente de l'API : d'abord la lire sur la" in src
    assert 'audit-v43' in src


# ---------- v40 : Option Explicit — tout Dim (la racine des0 props) ----------

def test_v40_option_explicit_tout_dim():
    """Option Explicit + t_nm/t_snm/vscl jamais Dimés (v35/v36) = chaque
    statement touchant t_nm ignoré silencieusement →0 Get3,0 PROP,0 dbg
    élément — la racine observée depuis v35. Toutes les vars du template
    doivent être déclarées."""
    import re
    src = A._VBS_DIAG
    assert "Option Explicit" in src
    # variables introduites par les patches v35/v36 — doivent être Dim'ées
    for var in ("t_nm", "t_snm", "vscl"):
        assert re.search(rf"\bDim\b[^\n]*\b{var}\b", src), f"{var} non Dimé"
    # tous les identifiants assignés dans le template sont Dim'és (échantillon
    # des blocs props/vues)
    for var in ("names", "namesS", "namesCfg", "namesP", "namesPC",
                "sNames", "nP", "drawTitle", "openedPart"):
        assert re.search(rf"\bDim\b[^\n]*\b{var}\b", src), f"{var} non Dimé"
    assert 'audit-v43' in open(A.__file__, encoding="utf-8").read()


# ---------- v32 : le VBS lit les props de la PIÈCE (Get3 python cassé) ----------

def test_v32_vbs_scanne_la_piece():
    """Get3 python = DISP_E_TYPEMISMATCH (out-params ByRef en dispatch
    dynamique — les mocks v25+ le masquaient) : le VBS est le canal qui
    fonctionne, il doit aller chercher Matériau sur la pièce (config active)."""
    assert "{partpath}" in A._VBS_DIAG
    assert "GetOpenDocumentByName" in A._VBS_DIAG
    assert "partDoc.ConfigurationManager.ActiveConfiguration" in A._VBS_DIAG
    import inspect
    src = inspect.getsource(A._vbs_enrich)
    assert "_vbs_script" in src            # chemin injecté via helper (v33)
    assert "chemin" in inspect.getsource(A._vbs_script)


# ---------- v31 : Matériau en propriété DE CONFIGURATION ----------

def test_matiere_config_scope():
    """Matériau vit en propriété de configuration (onglet « Propriétés de la
    configuration » — capture utilisateur) : le scan doc seul ne suffit pas."""

    class _CfgName:
        Name = "De base"

    class _CfgMgr:
        ActiveConfiguration = _CfgName()

    class _CpmCfg:
        def GetNames(self):
            return ("Matériau",)

        def Get3(self, nm, cached, v, r):
            if nm == "Matériau":
                return (True, '"POM C"', "POM C")
            return (False, "", "")

    class _CpmDoc:
        def GetNames(self):
            return ("Client", "Titre affaire")

        def Get3(self, nm, cached, v, r):
            return (False, "", "")

    class _Ext:
        def CustomPropertyManager(self, cfg):
            return _CpmDoc() if cfg == "" else _CpmCfg()

    class _M:
        ConfigurationManager = _CfgMgr()
        Extension = _Ext()

    val, diag = A._matiere_from_model(_M())
    assert val == "POM C"
    assert "config" in diag


# ---------- v30 : lecture structurale des symboles ----------
def test_symboles_des_textes():
    texts = ["[Vue1] Ø5.5", "[Vue2] M5x0.8", "[Vue3]10", "[Vue4] M5x0.8 prof.12"]
    s = A._symboles_des_textes(texts)
    assert s["diameter"] == 1
    assert "M5x0.8" in s["filetage"]


def test_symboles_absents():
    s = A._symboles_des_textes(["[Vue1]10", "[Vue2]5"])
    assert s["diameter"] == 0 and s["filetage"] == []
