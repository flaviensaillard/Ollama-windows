#!/usr/bin/env python3
"""Point d'entrée de l'interface graphique : ``python gui.py``."""

from __future__ import annotations

import sys
from pathlib import Path

# Permet de l'exécuter depuis agent\ sans installation.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ollama_mech_agent.gui import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
