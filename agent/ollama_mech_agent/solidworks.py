"""Pont COM entre l'agent et SolidWorks.

Le module utilise ``pywin32`` (``win32com.client``) et le type library
``SldWorks.Application``. Il privilégie des appels stables et largement
utilisés : ``OpenDoc7`` pour l'ouverture en lecture seule,
``CreateMassProperty`` pour les propriétés de masse et ``SaveAs2`` pour
l'export STEP.

Points importants :
* les unités internes de l'API sont généralement métriques (m, kg, m²,
  kg·m²) ; l'outil de conversion d'unités de l'agent les traduit ;
* l'ouverture d'un document se fait en lecture seule par défaut ;
* aucune sauvegarde automatique n'est déclenchée par l'agent ;
* un client COM ne doit pas faire tourner plusieurs commandes simultanément ;
  c'est pourquoi le pont est protégé par un verrou.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

DOCUMENT_TYPES = {
    ".sldprt": 1,  # swDocPART
    ".sldasm": 2,  # swDocASSEMBLY
    ".slddrw": 3,  # swDocDRAWING
}

DOCUMENT_TYPE_NAMES = {1: "part", 2: "assembly", 3: "drawing"}


def _member(obj: Any, name: str) -> Any:
    """Lit un membre COM qui, selon la version, est exposé comme méthode ou
    comme propriété (GetTitle, GetPathName, GetType varient ainsi)."""
    value = getattr(obj, name)
    if callable(value):
        return value()
    return value


class SolidWorksError(RuntimeError):
    """Erreur générale du pont SolidWorks."""


class SolidWorksUnavailable(SolidWorksError):
    """SolidWorks n'est pas installé, pas démarré ou inaccessible."""


class SolidWorksBridge:
    """Connexion paresseuse à une instance de SolidWorks."""

    def __init__(self) -> None:
        self._app: Any = None
        self._lock = threading.RLock()
        self._connected = False
        self._active_document_error: Optional[str] = None
        self._enumeration_error: Optional[str] = None

    @property
    def connected(self) -> bool:
        return self._app is not None

    def connect(self) -> Any:
        """Connecte l'agent à SolidWorks, en relançant une session si nécessaire."""

        with self._lock:
            if self._app is not None:
                return self._app

            try:
                import pythoncom  # type: ignore
                import win32com.client  # type: ignore
            except ImportError as exc:  # pragma: no cover - dépend de l'OS
                raise SolidWorksUnavailable(
                    "Le module pywin32 n'est pas installé. Lancez "
                    "'pip install -r requirements.txt' dans l'environnement "
                    "de l'agent."
                ) from exc

            # SolidWorks est une application COM locale. CoInitialize est
            # nécessaire si le pont est utilisé depuis un thread dédié.
            try:
                pythoncom.CoInitialize()
            except Exception:
                pass

            app = None
            attached = False
            try:
                try:
                    app = win32com.client.GetActiveObject("SldWorks.Application")
                    attached = True
                except Exception:
                    app = win32com.client.Dispatch("SldWorks.Application")
                    attached = False
            except Exception as exc:
                raise SolidWorksUnavailable(
                    "SolidWorks n'est pas installé ou n'a pas pu être démarré. "
                    "Vérifiez que SolidWorks est installé, puis lancez-le "
                    "au moins une fois."
                ) from exc

            if app is None:
                raise SolidWorksUnavailable("SolidWorks n'a renvoyé aucune application.")

            # Force l'affichage si l'agent a dû lancer une session neuve.
            if not attached:
                try:
                    app.Visible = True
                except Exception:
                    pass

            try:
                revision = str(app.RevisionNumber)
            except Exception as exc:
                raise SolidWorksUnavailable(
                    "SolidWorks a répondu, mais sa version n'a pas pu être lue."
                ) from exc

            # Le proxy par défaut peut pointer sur une instance vide alors que
            # l'instance utile est ailleurs dans le registre COM. On cherche
            # alors une instance possédant réellement un document actif.
            if self._active_document(app) is None:
                selected = self._find_instance_with_document()
                if selected is not None:
                    app = selected

            self._app = app
            self._connected = True
            return app

    def disconnect(self) -> None:
        """Oublie la référence COM sans quitter SolidWorks."""

        with self._lock:
            self._app = None
            self._connected = False

    def _find_instance_with_document(self) -> Any:
        """Parcourt les objets COM enregistrés pour trouver une instance
        SolidWorks ayant un document actif.

        Le proxy obtenu par ``GetActiveObject`` n'est pas garanti de pointer sur
        l'instance qui contient le document affiché : selon l'ordre d'enregistrement,
        il peut s'agir d'une instance vide. Cette recherche ne fait que lire le
        registre COM ; en cas d'échec, l'appelant conserve l'instance courante.
        """
        try:
            import pythoncom  # type: ignore
            import win32com.client  # type: ignore
        except Exception:  # pragma: no cover - dépend de l'OS
            return None
        try:
            context = pythoncom.CreateBindCtx(0)
            monikers = pythoncom.GetRunningObjectTable()
        except Exception:  # pragma: no cover - dépend de l'OS
            return None
        for moniker in monikers:
            try:
                display = moniker.GetDisplayName(context, None)
            except Exception:  # pragma: no cover - dépend de l'OS
                continue
            if "sldworks" not in str(display).upper():
                continue
            try:
                dispatch = moniker.BindToObject(context, None, pythoncom.IID_IDispatch)
                candidate = win32com.client.Dispatch(dispatch)
            except Exception:  # pragma: no cover - dépend de l'OS
                continue
            try:
                if candidate.ActiveDoc is not None:
                    return candidate
            except Exception:  # pragma: no cover - dépend de l'OS
                continue
        return None

    def _require_app(self) -> Any:
        if not self.connected:
            self.connect()
        app = self._app
        if app is None:  # pragma: no cover - defensive
            raise SolidWorksUnavailable("Aucune session SolidWorks active.")
        # Un redémarrage de SolidWorks invalide le proxy COM : l'appel suivant
        # échouerait. On vérifie l'état de l'instance et on reconnecte si besoin.
        try:
            app.RevisionNumber
        except Exception:
            self.disconnect()
            self.connect()
            app = self._app
        return app

    @staticmethod
    def document_type(path: str | Path) -> int:
        suffix = Path(path).suffix.lower()
        if suffix not in DOCUMENT_TYPES:
            raise SolidWorksError(
                f"Extension non reconnue : {suffix!r}. "
                "Formats acceptés : .sldprt, .sldasm, .slddrw."
            )
        return DOCUMENT_TYPES[suffix]

    def list_documents(self) -> List[Dict[str, Any]]:
        """Liste les documents ouverts dans la session SolidWorks."""

        app = self._require_app()
        documents: List[Dict[str, Any]] = []
        active = self._active_document(app)
        active_title = None
        if active is not None:
            try:
                active_title = str(_member(active, "GetTitle"))
            except Exception:
                active_title = None

        try:
            document = app.GetFirstDocument()
        except Exception as exc:
            document = None
            self._enumeration_error = f"{type(exc).__name__}: {exc}"
        while document is not None:
            try:
                title = str(_member(document, "GetTitle"))
                documents.append(
                    {
                        "title": title,
                        "path": str(_member(document, "GetPathName") or ""),
                        "type": DOCUMENT_TYPE_NAMES.get(_member(document, "GetType"), "unknown"),
                        "active": title == active_title,
                    }
                )
            except Exception:
                # Un document peut être dans un état transitoire : on ignore
                # l'entrée plutôt que de casser toute la liste.
                pass
            try:
                document = document.GetNext()
            except Exception:
                break

        # Repli : si l'énumération n'est pas disponible, au moins le document
        # actif doit apparaître dans la liste.
        if active is not None and active_title is not None:
            known = {item["title"] for item in documents}
            if active_title not in known:
                try:
                    documents.append(
                        {
                            "title": active_title,
                            "path": str(_member(active, "GetPathName") or ""),
                            "type": DOCUMENT_TYPE_NAMES.get(_member(active, "GetType"), "unknown"),
                            "active": True,
                        }
                    )
                except Exception:
                    pass
        return documents

    def _active_document(self, app: Any) -> Any:
        """Document actif, ou ``None`` ; l'erreur éventuelle est conservée
        pour que ``sw_status`` puisse la rendre visible."""
        try:
            return app.ActiveDoc
        except Exception as exc:
            self._active_document_error = f"{type(exc).__name__}: {exc}"
            return None

    def _find_document(self, document: Optional[str] = None) -> Any:
        app = self._require_app()
        if document is None:
            active = self._active_document(app)
            if active is None:
                raise SolidWorksError(
                    "Aucun document actif dans SolidWorks. Ouvrez une pièce "
                    "puis relancez la demande."
                )
            return active

        wanted = str(document).strip()
        if not wanted:
            return self._find_document(None)

        candidates = self.list_documents()
        wanted_normalized = os.path.normcase(os.path.abspath(wanted))
        for item in candidates:
            if item["title"] == wanted:
                return self._document_by_title(app, wanted)
        for item in candidates:
            if item["path"] and os.path.normcase(os.path.abspath(item["path"])) == wanted_normalized:
                return self._document_by_title(app, item["title"])
        for item in candidates:
            if item["path"] and Path(item["path"]).name == wanted:
                return self._document_by_title(app, item["title"])

        raise SolidWorksError(
            f"Document introuvable : {wanted!r}. Documents ouverts : "
            + ", ".join(item["title"] for item in candidates)
            + "."
        )

    @staticmethod
    def _document_by_title(app: Any, title: str) -> Any:
        # SolidWorks identifie un document par son titre ; l'objet retourné
        # par ActiveDoc après activation est celui que l'on veut.
        try:
            app.ActivateDoc3(title, False, 0, 0)
        except Exception as exc:
            # Le document peut déjà être actif ; dans ce cas, ActiveDoc
            # suffit.
            try:
                active = app.ActiveDoc
            except Exception:
                active = None
            if active is not None and str(_member(active, "GetTitle")) == title:
                return active
            raise SolidWorksError(
                f"Impossible d'activer le document {title!r} : {exc}"
            ) from exc
        try:
            active = app.ActiveDoc
        except Exception as exc:
            raise SolidWorksError(
                f"Impossible de récupérer le document actif : {exc}"
            ) from exc
        if active is None or str(_member(active, "GetTitle")) != title:
            raise SolidWorksError(
                f"SolidWorks n'a pas activé le document demandé : {title!r}."
            )
        return active

    def open_document(self, path: str | Path) -> Any:
        """Ouvre une pièce/assemblage en lecture seule."""

        app = self._require_app()
        resolved = Path(path).expanduser().resolve()
        if not resolved.exists():
            raise FileNotFoundError(f"Fichier introuvable : {resolved}")
        if not resolved.is_file():
            raise IsADirectoryError(f"Le chemin pointe vers un répertoire : {resolved}")

        doc_type = self.document_type(resolved)

        # Si le document est déjà ouvert et actif, on le réutilise plutôt que
        # de le rouvrir (SolidWorks verrouille un fichier par instance).
        active = self._active_document(app)
        if active is not None:
            try:
                active_path = _member(active, "GetPathName")
                if active_path and os.path.normcase(os.path.abspath(str(active_path))) == os.path.normcase(str(resolved)):
                    return active
            except Exception:
                pass

        spec = None
        spec_error = None
        try:
            spec = app.GetOpenDocSpec(str(resolved))
        except Exception as exc:
            spec_error = f"{type(exc).__name__}: {exc}"

        if spec is not None:
            try:
                spec.DocumentType = doc_type
                spec.ReadOnly = True
                spec.Silent = True
            except Exception:
                pass
            try:
                document = app.OpenDoc7(spec)
            except Exception as exc:
                raise SolidWorksError(
                    f"Ouverture de {resolved.name} impossible : {exc}"
                ) from exc
            if document is None:
                code = getattr(spec, "Error", None)
                raise SolidWorksError(
                    f"Ouverture de {resolved.name} refusée par SolidWorks "
                    f"(code {code}). Le fichier est peut-être verrouillé ou "
                    "ouvert dans une autre session."
                )
            return document

        # Repli : certaines versions n'exposent pas GetOpenDocSpec(). OpenDoc6
        # reprend le nom du fichier et les options de lecture seule/silencieux.
        try:
            app.OpenDoc6(str(resolved), doc_type, 3, _variant_int32(0), _variant_int32(0))
        except Exception as exc:
            raise SolidWorksError(
                f"Ouverture de {resolved.name} impossible : GetOpenDocSpec "
                f"indisponible ({spec_error}) et OpenDoc6 a échoué "
                f"({type(exc).__name__}: {exc}). Ouvrez le document manuellement."
            ) from exc

        document = self._active_document(app)
        if document is None:
            raise SolidWorksError(
                "OpenDoc6 n'a ouvert aucun document : vérifiez que le fichier "
                "n'est pas verrouillé par une autre session."
            )
        return document

    @staticmethod
    def _create_mass_property(document: Any) -> Any:
        """Crée l'objet IMassProperty d'un document, avec repli et diagnostic.

        L'API le prévoit sur ``IModelDocExtension``. Selon la version de
        SolidWorks et la façon dont pywin32 expose le typelib, la méthode peut
        manquer ou refuser le document (dessin, document sans corps solides) ;
        plusieurs exemples de l'API l'appellent aussi directement sur
        ``IModelDoc2``. On essaie donc les deux, puis on signale l'erreur réelle
        plutôt qu'un message générique — les causes étant trop variées pour être
        anticipées (dessin actif, interface absente du typelib, corps vides).
        """
        errors: List[str] = []

        try:
            extension = document.Extension
        except Exception as exc:  # pragma: no cover - dépend de la version
            extension = None
            errors.append(f"document.Extension : {type(exc).__name__}: {exc}")

        if extension is not None:
            try:
                mass_property = extension.CreateMassProperty()
            except Exception as exc:
                errors.append(
                    f"Extension.CreateMassProperty : {type(exc).__name__}: {exc}"
                )
            else:
                if mass_property is not None:
                    return mass_property

        try:
            mass_property = document.CreateMassProperty()
        except Exception as exc:
            errors.append(f"document.CreateMassProperty : {type(exc).__name__}: {exc}")
        else:
            if mass_property is not None:
                return mass_property

        detail = " | ".join(errors) if errors else "aucune méthode exploitable"
        raise SolidWorksError(
            "Impossible de créer l'objet de masse (IMassProperty) pour ce "
            f"document. Détails : {detail}"
        )

    def inspect_document(
        self,
        document: Optional[str] = None,
        *,
        include_components: bool = True,
        include_inertia: bool = True,
    ) -> Dict[str, Any]:
        """Renvoie masse, volume, centre de masse et inertie d'un document."""

        doc = self._find_document(document)
        if doc is None:
            raise SolidWorksError("Document introuvable.")

        try:
            document_kind = int(_member(doc, "GetType"))
        except Exception:
            document_kind = None
        if document_kind == 3:
            raise SolidWorksError(
                "Le document actif est un dessin (swDocDRAWING) : les propriétés "
                "de masse ne s'y appliquent pas. Activez une pièce ou un "
                "assemblage, puis relancez la demande."
            )

        try:
            mass_property = self._create_mass_property(doc)
        except SolidWorksError as exc:
            kind = {1: "pièce", 2: "assemblage", 3: "feuille de dessin"}.get(
                document_kind, "inconnu"
            )
            raise SolidWorksError(
                f"{exc} Document actif de type {kind}. Masse et volume ne sont "
                "définis que sur les pièces et les assemblages ; un plan de "
                "dessin 2D n'en possède pas."
            ) from exc

        if mass_property is None:
            raise SolidWorksError("SolidWorks n'a renvoyé aucun objet de masse.")

        # True demande des unités système MKS (m, kg, m², kg·m²). Si la
        # propriété n'est pas disponible, on continue avec les unités par
        # défaut et on l'indique dans le rapport.
        units_forced = False
        try:
            mass_property.UseSystemUnits = True
            units_forced = True
        except Exception:
            pass

        try:
            volume_m3 = float(mass_property.Volume)
            surface_m2 = float(mass_property.SurfaceArea)
            mass_kg = float(mass_property.Mass)
            density = float(mass_property.Density)
            center = tuple(float(v) for v in mass_property.CenterOfMass)
        except Exception as exc:
            raise SolidWorksError(
                f"Propriétés de masse illisibles : {exc}"
            ) from exc

        if len(center) != 3:
            raise SolidWorksError(
                "Le centre de masse renvoyé par SolidWorks ne contient pas 3 coordonnées."
            )

        principal: Optional[List[float]] = None
        if include_inertia:
            try:
                principal = [float(v) for v in mass_property.PrincipleMomentsOfInertia]
            except Exception:
                principal = None

        components: Dict[str, Any] = {"count": 0, "names": []}
        is_assembly = False
        try:
            is_assembly = _member(doc, "GetType") == 2
        except Exception:
            pass

        if include_components and is_assembly:
            try:
                raw = doc.GetComponents(False)
                if raw is None:
                    components = {"count": None, "names": []}
                else:
                    names = [str(getattr(item, "Name", item)) for item in raw]
                    components = {"count": len(names), "names": names[:100]}
            except Exception:
                components = {"count": None, "names": []}

        notes: List[str] = []
        if density == 1000.0:
            notes.append(
                "Densité = 1000 kg/m³ : si aucun matériau n'est attribué à la "
                "pièce, SolidWorks utilise cette valeur par défaut (eau)."
            )
        if is_assembly:
            notes.append(
                "Pour un assemblage, les composants légers ou non chargés "
                "peuvent ne pas contribuer à la masse. Résolvez les composants "
                "légères dans SolidWorks si nécessaire."
            )
        if mass_kg == 0.0:
            notes.append(
                "La masse est nulle : le document ne contient peut-être aucun "
                "corps solide ou son matériau n'est pas défini."
            )
        if not units_forced:
            notes.append(
                "La propriété UseSystemUnits n'a pas pu être forcée ; les "
                "unités renvoyées peuvent dépendre du document."
            )

        return {
            "ok": True,
            "document": {
                "title": str(_member(doc, "GetTitle")),
                "path": str(_member(doc, "GetPathName") or ""),
                "type": DOCUMENT_TYPE_NAMES.get(_member(doc, "GetType"), "unknown"),
            },
            "mass_properties": {
                "mass_kg": mass_kg,
                "mass_g": mass_kg * 1e3,
                "volume_mm3": volume_m3 * 1e9,
                "volume_cm3": volume_m3 * 1e6,
                "surface_area_mm2": surface_m2 * 1e6,
                "density_kg_m3": density,
                "center_of_mass_mm": {
                    "x": center[0] * 1e3,
                    "y": center[1] * 1e3,
                    "z": center[2] * 1e3,
                },
                "principal_moments_kg_m2": principal,
                "principal_moments_kg_mm2": (
                    [value * 1e6 for value in principal] if principal else None
                ),
            },
            "components": components,
            "notes": notes,
        }

    def export_step(
        self,
        document: Optional[str] = None,
        output_path: Optional[str | Path] = None,
        *,
        overwrite: bool = False,
        default_directory: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Exporte une pièce ou un assemblage en STEP.

        L'export ne modifie pas le document source. Il utilise la
        configuration active et l'état de chargement actuel des composants.
        """

        doc = self._find_document(document)
        if doc is None:
            raise SolidWorksError("Document introuvable.")

        app = self._require_app()
        self._activate_document(app, doc)

        if output_path is None:
            if default_directory is None:
                raise ValueError("Un répertoire de destination est requis.")
            title = str(_member(doc, "GetTitle")).strip() or "piece"
            safe_title = "".join(
                char if char.isalnum() or char in "-_." else "_" for char in title
            )
            output_path = default_directory / f"{safe_title}.step"
        else:
            output_path = Path(output_path).expanduser()

        if output_path.suffix.lower() not in {".step", ".stp"}:
            output_path = output_path.with_suffix(".step")
        output_path = output_path.resolve()

        if output_path.exists() and not overwrite:
            raise FileExistsError(
                f"Le fichier existe déjà : {output_path}. Utilisez overwrite=true "
                "pour l'écraser."
            )
        output_path.parent.mkdir(parents=True, exist_ok=True)

        errors = _variant_int32(0)
        warnings = _variant_int32(0)
        nothing = _variant_dispatch(None)
        add_prefix = _variant_bool(False)

        try:
            success = doc.Extension.SaveAs2(
                str(output_path),
                0,
                1,
                nothing,
                "",
                add_prefix,
                errors,
                warnings,
            )
        except Exception as exc:
            raise SolidWorksError(
                f"Export STEP impossible : {exc}. Vérifiez que le document "
                "est actif et que tous les composants sont chargés."
            ) from exc

        size = output_path.stat().st_size if output_path.exists() else 0
        if success is False or size == 0:
            error_code = getattr(errors, "value", None)
            warning_code = getattr(warnings, "value", None)
            raise SolidWorksError(
                "SolidWorks n'a pas produit le fichier STEP "
                f"(code erreur : {error_code}, avertissement : {warning_code})."
            )

        return {
            "ok": True,
            "path": str(output_path),
            "size_bytes": size,
            "format": "STEP (profil défini par les options SolidWorks)",
            "note": (
                "L'export utilise la configuration active et l'état de "
                "chargement actuel. STEP contient la géométrie, pas l'historique "
                "de fonctionnalités."
            ),
        }

    @staticmethod
    def _activate_document(app: Any, doc: Any) -> None:
        title = str(_member(doc, "GetTitle"))
        try:
            app.ActivateDoc3(title, False, 0, 0)
        except Exception:
            pass
        active = None
        try:
            active = app.ActiveDoc
        except Exception:
            pass
        if active is not None and str(_member(active, "GetTitle")) != title:
            raise SolidWorksError(
                f"{title!r} n'est pas le document actif ; SolidWorks exige "
                "le document actif pour un export neutre."
            )

    def run_script(self, script_path: str | Path) -> Dict[str, Any]:
        """Exécute un script VBScript/JScript via l'API RunScript."""

        app = self._require_app()
        path = Path(script_path).expanduser().resolve()
        if not path.exists():
            raise FileNotFoundError(f"Script introuvable : {path}")
        if not path.is_file():
            raise IsADirectoryError(f"Le chemin pointe vers un répertoire : {path}")

        try:
            app.RunScript(str(path))
        except Exception as exc:
            raise SolidWorksError(
                f"Exécution du script impossible : {exc}. Vérifiez les "
                "paramètres de sécurité des macros dans SolidWorks."
            ) from exc

        return {
            "ok": True,
            "script_path": str(path),
            "note": (
                "RunScript ne renvoie pas de code de sortie : vérifiez le "
                "document ou regardez les éventuelles fenêtres de SolidWorks."
            ),
        }

    def _safe_document_count(self) -> Optional[int]:
        """Nombre de documents ouverts, ``None`` si l'énumération échoue."""
        try:
            return len(self.list_documents())
        except SolidWorksError:
            return None

    def status(self) -> Dict[str, Any]:
        app = self._require_app()
        try:
            revision = str(app.RevisionNumber)
        except Exception:
            revision = "inconnue"
        capabilities = {
            "open_documents": hasattr(app, "OpenDoc7"),
            "get_open_doc_spec": hasattr(app, "GetOpenDocSpec"),
            "run_script": hasattr(app, "RunScript"),
            "document_enumeration": hasattr(app, "GetFirstDocument"),
            "open_doc6": hasattr(app, "OpenDoc6"),
        }
        active = self._active_document(app)
        active_type = None
        active_title = None
        if active is not None:
            try:
                active_title = str(_member(active, "GetTitle"))
            except Exception:
                active_title = None
        if active is not None:
            try:
                active_type = int(_member(active, "GetType"))
            except Exception:
                active_type = None
            try:
                capabilities["mass_properties"] = hasattr(
                    active.Extension, "CreateMassProperty"
                ) or hasattr(active, "CreateMassProperty")
                capabilities["step_export"] = hasattr(active.Extension, "SaveAs2")
            except Exception:
                capabilities["mass_properties"] = None
                capabilities["step_export"] = None
        else:
            capabilities["mass_properties"] = None
            capabilities["step_export"] = None

        try:
            visible = bool(app.Visible)
        except Exception:
            visible = None

        return {
            "ok": True,
            "connected": True,
            "revision": revision,
            "visible": visible,
            "open_document_count": self._safe_document_count(),
            "active_document_type": active_type,
            "active_document_title": active_title,
            "active_document_error": self._active_document_error,
            "enumeration_error": self._enumeration_error,
            "capabilities": capabilities,
        }


def _variant_int32(initial: int) -> Any:
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore

        return win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, initial)
    except Exception:  # pragma: no cover - import lazy
        return initial


def _variant_bool(value: bool) -> Any:
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore

        return win32com.client.VARIANT(pythoncom.VT_BOOL, value)
    except Exception:  # pragma: no cover - import lazy
        return value


def _variant_dispatch(value: Any) -> Any:
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore

        return win32com.client.VARIANT(pythoncom.VT_DISPATCH, value)
    except Exception:  # pragma: no cover - import lazy
        return value
