"""Registre des outils disponibles pour l'agent.

Chaque outil reçoit un dictionnaire d'arguments et le contexte d'exécution.
Les handlers ne lèvent pas d'exception : ils renvoient un dictionnaire
``{"ok": ...}`` que l'agent peut transmettre tel quel au modèle.
"""

from __future__ import annotations

import datetime as _datetime
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .calculator import evaluate_expression, format_number
from .files import WorkspaceError, read_text, write_text
from .solidworks import (
    DOCUMENT_TYPE_NAMES,
    SolidWorksBridge,
    SolidWorksError,
    SolidWorksUnavailable,
)
from .units import convert


@dataclass
class ToolContext:
    """État partagé par les outils pendant une session."""

    workspace: Path
    dry_run: bool = False
    bridge: Any = None

    def __post_init__(self) -> None:
        self.workspace = Path(self.workspace).expanduser().resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)


SIDE_EFFECTING_TOOLS = {
    "sw_open_document",
    "sw_export_step",
    "sw_run_script",
    "write_file",
}


def _error(message: str) -> Dict[str, Any]:
    return {"ok": False, "error": message}


def _as_bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() not in {"false", "0", "no", "n", "non", "off"}
    return bool(value)


def _document_summary(document: Any) -> Dict[str, str]:
    try:
        doc_type = DOCUMENT_TYPE_NAMES.get(document.GetType(), "unknown")
    except Exception:
        doc_type = "unknown"
    return {
        "title": str(document.GetTitle()),
        "path": str(document.GetPathName() or ""),
        "type": doc_type,
    }


def _get_bridge(context: ToolContext) -> SolidWorksBridge:
    if context.bridge is None:
        context.bridge = SolidWorksBridge()
    return context.bridge


def _resolve_path(value: str, workspace: Path) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = workspace / path
    return path.resolve()


# ---------------------------------------------------------------------------
# Calculs
# ---------------------------------------------------------------------------


def _calculator(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    expression = arguments.get("expression")
    if not isinstance(expression, str) or not expression.strip():
        return _error("Le paramètre 'expression' est requis.")
    try:
        result = evaluate_expression(expression)
    except ValueError as exc:
        return _error(str(exc))
    return {
        "ok": True,
        "expression": expression,
        "result": result,
        "display": format_number(result),
    }


def _unit_convert(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    try:
        value = arguments.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Le paramètre 'value' doit être un nombre.")
        from_unit = arguments.get("from_unit")
        to_unit = arguments.get("to_unit")
        if not isinstance(from_unit, str) or not isinstance(to_unit, str):
            raise ValueError("Les paramètres 'from_unit' et 'to_unit' sont requis.")
        return convert(float(value), from_unit, to_unit)
    except ValueError as exc:
        return _error(str(exc))


# ---------------------------------------------------------------------------
# SolidWorks
# ---------------------------------------------------------------------------


def _sw_status(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    try:
        return _get_bridge(context).status()
    except SolidWorksUnavailable as exc:
        return {"ok": False, "connected": False, "error": str(exc)}
    except SolidWorksError as exc:
        return {"ok": False, "connected": False, "error": str(exc)}


def _sw_list_documents(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    try:
        documents = _get_bridge(context).list_documents()
        return {"ok": True, "documents": documents, "count": len(documents)}
    except SolidWorksUnavailable as exc:
        return {"ok": False, "connected": False, "error": str(exc)}
    except SolidWorksError as exc:
        return {"ok": False, "connected": False, "error": str(exc)}


def _sw_open_document(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    path_value = arguments.get("path")
    if not isinstance(path_value, str) or not path_value.strip():
        return _error("Le paramètre 'path' est requis.")
    path = _resolve_path(path_value, context.workspace)
    try:
        document = _get_bridge(context).open_document(path)
        return {
            "ok": True,
            "document": _document_summary(document),
            "read_only": True,
            "note": "Le document a été ouvert en lecture seule. "
            "L'agent ne peut pas le modifier via cet outil.",
        }
    except FileNotFoundError as exc:
        return _error(str(exc))
    except SolidWorksError as exc:
        return _error(str(exc))


def _sw_inspect_document(
    arguments: Dict[str, Any], context: ToolContext
) -> Dict[str, Any]:
    document = arguments.get("document")
    if document is not None and not isinstance(document, str):
        return _error("Le paramètre 'document' doit être une chaîne de caractères.")
    include_components = _as_bool(arguments.get("include_components"), default=True)
    include_inertia = _as_bool(arguments.get("include_inertia"), default=True)
    try:
        result = _get_bridge(context).inspect_document(
            document,
            include_components=include_components,
            include_inertia=include_inertia,
        )
        return result
    except SolidWorksUnavailable as exc:
        return {"ok": False, "connected": False, "error": str(exc)}
    except SolidWorksError as exc:
        return {"ok": False, "error": str(exc)}


def _sw_export_step(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    document = arguments.get("document")
    if document is not None and not isinstance(document, str):
        return _error("Le paramètre 'document' doit être une chaîne de caractères.")
    output_value = arguments.get("output_path")
    overwrite = _as_bool(arguments.get("overwrite"), default=False)

    if output_value is None:
        output_path = None
    elif isinstance(output_value, str) and output_value.strip():
        output_path = _resolve_path(output_value, context.workspace)
    else:
        return _error("Le paramètre 'output_path' doit être une chaîne de caractères.")

    try:
        result = _get_bridge(context).export_step(
            document,
            output_path,
            overwrite=overwrite,
            default_directory=context.workspace / "exports",
        )
        return result
    except FileExistsError as exc:
        return _error(str(exc))
    except SolidWorksError as exc:
        return _error(str(exc))


def _sw_run_script(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    script = arguments.get("script")
    description = arguments.get("description")
    if not isinstance(script, str) or not script.strip():
        return _error("Le paramètre 'script' est requis.")
    if len(script) > 20_000:
        return _error("Le script dépasse 20 000 caractères.")
    if not isinstance(description, str):
        description = ""

    if not _as_bool(arguments.get("confirm"), default=False):
        return {
            "ok": False,
            "status": "confirmation_required",
            "tool": "sw_run_script",
            "description": description,
            "script": script,
            "note": (
                "Le script n'a pas été exécuté. Il doit être présenté et "
                "approuvé explicitement par l'utilisateur avant exécution."
            ),
        }

    script_path = context.workspace / "scripts" / (
        "sw_" + _datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".vbs"
    )
    try:
        written = write_text(script_path, script, context.workspace, overwrite=True)
        result = _get_bridge(context).run_script(script_path)
        result["script_path"] = written["relative_path"]
        result["description"] = description
        result["warning"] = (
            "Le script a été envoyé à SolidWorks. Vérifiez visuellement le "
            "résultat et sauvegardez le document si nécessaire."
        )
        return result
    except (FileExistsError, WorkspaceError) as exc:
        return _error(str(exc))
    except SolidWorksError as exc:
        return _error(str(exc))


# ---------------------------------------------------------------------------
# Fichiers de l'espace de travail
# ---------------------------------------------------------------------------


def _read_file(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    path_value = arguments.get("path")
    if not isinstance(path_value, str) or not path_value.strip():
        return _error("Le paramètre 'path' est requis.")
    max_bytes = arguments.get("max_bytes", 200_000)
    try:
        return read_text(path_value, context.workspace, int(max_bytes))
    except (WorkspaceError, ValueError, FileNotFoundError, IsADirectoryError) as exc:
        return _error(str(exc))


def _write_file(arguments: Dict[str, Any], context: ToolContext) -> Dict[str, Any]:
    path_value = arguments.get("path")
    content = arguments.get("content")
    if not isinstance(path_value, str) or not path_value.strip():
        return _error("Le paramètre 'path' est requis.")
    if not isinstance(content, str):
        return _error("Le paramètre 'content' doit être une chaîne de caractères.")
    overwrite = bool(arguments.get("overwrite", False))
    try:
        return write_text(path_value, content, context.workspace, overwrite=overwrite)
    except (WorkspaceError, ValueError, FileExistsError) as exc:
        return _error(str(exc))


# ---------------------------------------------------------------------------
# Schémas exposés au modèle
# ---------------------------------------------------------------------------

TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "calculator",
            "description": (
                "Évalue une expression arithmétique. À utiliser pour tout "
                "calcul plutôt que pour une estimation mentale."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": (
                            "Expression mathématique, par exemple "
                            "'(300 + 40) / 2 ** 3'. Utilisez * pour "
                            "multiplier, / pour diviser et ** pour l'exposant."
                        ),
                    }
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "unit_convert",
            "description": (
                "Convertit une valeur entre unités d'ingénierie : longueur, "
                "surface, volume, masse, force, pression, couple, énergie, "
                "puissance, angle ou température."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "value": {"type": "number", "description": "Valeur à convertir."},
                    "from_unit": {
                        "type": "string",
                        "description": "Unité d'origine, par exemple 'mm' ou 'kgf.cm'.",
                    },
                    "to_unit": {
                        "type": "string",
                        "description": "Unité de destination, par exemple 'm' ou 'N.m'.",
                    },
                },
                "required": ["value", "from_unit", "to_unit"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sw_status",
            "description": (
                "Vérifie la connexion à SolidWorks et renvoie sa version, le "
                "nombre de documents ouverts et les capacités COM détectées. "
                "Si l'API d'énumération n'est pas exposée, le compte se limite "
                "au document actif (champ document_enumeration à false)."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sw_list_documents",
            "description": (
                "Liste les documents actuellement ouverts dans SolidWorks "
                "(titre, chemin, type)."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sw_open_document",
            "description": (
                "Ouvre une pièce (.sldprt) ou un assemblage (.sldasm) dans "
                "SolidWorks en lecture seule. Le document n'est pas modifié."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": (
                            "Chemin absolu ou chemin relatif à l'espace de "
                            "travail de l'agent."
                        ),
                    }
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sw_inspect_document",
            "description": (
                "Calcule les propriétés de masse d'une pièce ou d'un "
                "assemblage : masse, volume, surface, densité, centre de "
                "masse et moments principaux d'inertie. Par défaut, le "
                "document actif de SolidWorks est inspecté."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "document": {
                        "type": "string",
                        "description": (
                            "Titre ou nom de fichier du document. Si absent, "
                            "le document actif est utilisé."
                        ),
                    },
                    "include_components": {
                        "type": "boolean",
                        "description": "Pour un assemblage, liste les noms des composants.",
                        "default": True,
                    },
                    "include_inertia": {
                        "type": "boolean",
                        "description": "Calcule les moments principaux d'inertie.",
                        "default": True,
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sw_export_step",
            "description": (
                "Exporte une pièce ou un assemblage en STEP. Le document "
                "source n'est pas modifié ; le fichier est écrit dans le "
                "dossier indiqué (ou dans agent/work/exports)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "document": {
                        "type": "string",
                        "description": "Titre ou nom de fichier. Si absent, le document actif.",
                    },
                    "output_path": {
                        "type": "string",
                        "description": "Chemin du fichier STEP. Par défaut : exports/<nom>.step.",
                    },
                    "overwrite": {
                        "type": "boolean",
                        "description": "Autorise l'écrasement d'un fichier existant.",
                        "default": False,
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sw_run_script",
            "description": (
                "Prépare un script VBScript à exécuter dans SolidWorks. "
                "Sans confirmation explicite, l'outil ne fait que renvoyer le "
                "script à valider ; il n'exécute rien. Un script peut modifier "
                "des documents ou lancer des commandes : ne l'utilise que "
                "pour une opération justifiée et après présentation à l'utilisateur."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "script": {
                        "type": "string",
                        "description": "Contenu VBScript complet, avec Application.SldWorks.",
                    },
                    "description": {
                        "type": "string",
                        "description": "Résumé court de l'effet attendu du script.",
                    },
                    "confirm": {
                        "type": "boolean",
                        "description": "True uniquement après approbation explicite.",
                        "default": False,
                    },
                },
                "required": ["script"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": (
                "Lit un fichier texte de l'espace de travail de l'agent "
                "(agent/work). Les fichiers CAD sont binaires : ne les lis "
                "pas avec cet outil."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Chemin relatif ou absolu sous l'espace de travail.",
                    },
                    "max_bytes": {
                        "type": "integer",
                        "description": "Taille maximale à renvoyer (défaut : 200000).",
                        "default": 200000,
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": (
                "Écrit un fichier texte dans l'espace de travail de l'agent "
                "(agent/work). N'écrase pas un fichier existant sans "
                "overwrite=true."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Chemin relatif ou absolu sous l'espace de travail.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Contenu texte à écrire.",
                    },
                    "overwrite": {
                        "type": "boolean",
                        "description": "Autorise le remplacement du fichier existant.",
                        "default": False,
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
]

TOOL_HANDLERS: Dict[str, Callable[[Dict[str, Any], ToolContext], Dict[str, Any]]] = {
    "calculator": _calculator,
    "unit_convert": _unit_convert,
    "sw_status": _sw_status,
    "sw_list_documents": _sw_list_documents,
    "sw_open_document": _sw_open_document,
    "sw_inspect_document": _sw_inspect_document,
    "sw_export_step": _sw_export_step,
    "sw_run_script": _sw_run_script,
    "read_file": _read_file,
    "write_file": _write_file,
}


def execute_tool(
    name: str,
    arguments: Optional[Dict[str, Any]],
    context: ToolContext,
) -> Dict[str, Any]:
    """Exécute un outil nommé, en encapsulant les erreurs."""

    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return _error(f"Outil inconnu : {name!r}.")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return _error("Les arguments de l'outil doivent être un objet JSON.")

    if context.dry_run and name in SIDE_EFFECTING_TOOLS:
        return {
            "ok": False,
            "status": "not_executed",
            "tool": name,
            "arguments": arguments,
            "note": "Mode d'essai : cet outil modifie l'état et n'a pas été exécuté.",
        }

    try:
        return handler(arguments, context)
    except SolidWorksUnavailable as exc:
        return {"ok": False, "connected": False, "error": str(exc)}
    except SolidWorksError as exc:
        return {"ok": False, "error": str(exc)}
    except (WorkspaceError, FileNotFoundError, IsADirectoryError) as exc:
        return _error(str(exc))
    except Exception as exc:  # noqa: BLE001 - l'agent doit pouvoir continuer
        return _error(f"{type(exc).__name__}: {exc}")
