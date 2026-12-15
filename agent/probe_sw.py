#!/usr/bin/env python3
"""Diagnostic du pont COM avec SolidWorks.

À exécuter manuellement quand l'agent ne voit pas les documents :
    .\\.venv\\Scripts\\python.exe probe_sw.py

Le script n'ouvre ni ne modifie aucun document : il inspecte les méthodes
exposées par l'instance SolidWorks active et lit le document actif. Les
résultats servent à adapter le pont à une version donnée de SolidWorks.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ollama_mech_agent.solidworks import SolidWorksBridge  # noqa: E402

ATTRIBUTES = (
    "ActiveDoc",
    "GetFirstDocument",
    "GetOpenDocSpec",
    "OpenDoc6",
    "OpenDoc7",
    "RunScript",
    "RevisionNumber",
)


def main() -> int:
    bridge = SolidWorksBridge()
    try:
        app = bridge.connect()
    except Exception as exc:  # noqa: BLE001
        print(f"Connexion impossible : {type(exc).__name__}: {exc}")
        return 1

    print(f"Instance joignable, révision : {app.RevisionNumber}")
    print()
    for name in ATTRIBUTES:
        try:
            value = getattr(app, name)
        except Exception as exc:  # noqa: BLE001
            print(f"{name:<20} ABSENT  ({type(exc).__name__}: {exc})")
            continue
        print(f"{name:<20} présent  (type {type(value).__name__})")

    print()
    for label, call in (
        ("ActiveDoc", lambda: app.ActiveDoc),
        ("GetFirstDocument", lambda: app.GetFirstDocument()),
    ):
        try:
            document = call()
        except Exception as exc:  # noqa: BLE001
            print(f"{label:<20} EXC {type(exc).__name__}: {exc}")
            continue
        if document is None:
            print(f"{label:<20} None")
            continue
        try:
            title = document.GetTitle()
        except Exception as exc:  # noqa: BLE001
            title = f"<titre illisible : {type(exc).__name__}: {exc}>"
        try:
            doc_type = document.GetType()
        except Exception:  # noqa: BLE001
            doc_type = "?"
        print(f"{label:<20} {title!r} (type={doc_type})")

    print()
    try:
        active = app.ActiveDoc
    except Exception as exc:  # noqa: BLE001
        print(f"ActiveDoc          EXC {type(exc).__name__}: {exc}")
        active = None
    if active is not None:
        print("Document actif :")
        for attr in ("GetType", "CreateMassProperty"):
            try:
                value = getattr(active, attr)
            except Exception as exc:  # noqa: BLE001
                print(f"  {attr:<22} ABSENT ({type(exc).__name__}: {exc})")
            else:
                print(f"  {attr:<22} présent ({type(value).__name__})")
        try:
            print(f"  GetType()         {active.GetType()}")
        except Exception as exc:  # noqa: BLE001
            print(f"  GetType()         EXC {type(exc).__name__}: {exc}")
        try:
            print(f"  titre             {active.GetTitle()!r}")
        except Exception as exc:  # noqa: BLE001
            print(f"  titre             EXC {type(exc).__name__}: {exc}")
        try:
            extension = active.Extension
            print(f"  Extension         présent ({type(extension).__name__})")
            try:
                prop = extension.CreateMassProperty()
            except Exception as exc:  # noqa: BLE001
                print(f"  CreateMassProperty EXC {type(exc).__name__}: {exc}")
            else:
                print(f"  CreateMassProperty -> {prop!r}")
        except Exception as exc:  # noqa: BLE001
            print(f"  Extension         EXC {type(exc).__name__}: {exc}")

    print()
    print("Registre COM (objets énumérables) :")
    try:
        import pythoncom  # type: ignore

        context = pythoncom.CreateBindCtx(0)
        for moniker in pythoncom.GetRunningObjectTable():
            try:
                print(f"  {moniker.GetDisplayName(context, None)}")
            except Exception as exc:  # noqa: BLE001
                print(f"  (moniker illisible : {type(exc).__name__})")
    except Exception as exc:  # noqa: BLE001
        print(f"  inaccessible ({type(exc).__name__}: {exc})")

    print()
    print("Types de document : 1=pièce, 2=assemblage, 3=feuille de dessin.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
