#!/usr/bin/env python3
"""Point d'entrée pratique : ``python agent/run.py ...``."""

from __future__ import annotations

import sys
from pathlib import Path

# Permet d'exécuter ce fichier depuis la racine du dépôt sans installation.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ollama_mech_agent.cli import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
