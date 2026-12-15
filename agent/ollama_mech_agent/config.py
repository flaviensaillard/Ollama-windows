"""Configuration de l'agent, pilotée par les variables d'environnement."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


DEFAULT_MODEL = "qwen3.5:9b"
DEFAULT_HOST = "http://127.0.0.1:11434"


def _normalize_host(host: str) -> str:
    host = (host or DEFAULT_HOST).strip()
    if not host.startswith(("http://", "https://")):
        host = "http://" + host
    # OLLAMA_HOST sert aussi à configurer le bind du serveur ; une valeur
    # 0.0.0.0 n'est pas utilisable comme URL client.
    if "://0.0.0.0" in host:
        host = host.replace("://0.0.0.0", "://127.0.0.1")
    elif "://[::]" in host:
        host = host.replace("://[::]", "://127.0.0.1")
    return host.rstrip("/")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class Config:
    """Paramètres runtime de l'agent."""

    host: str = field(default_factory=lambda: _normalize_host(os.environ.get("OLLAMA_HOST", DEFAULT_HOST)))
    model: str = field(default_factory=lambda: os.environ.get("MECH_AGENT_MODEL", DEFAULT_MODEL))
    temperature: float = field(default_factory=lambda: _env_float("MECH_AGENT_TEMPERATURE", 0.2))
    num_ctx: int = field(default_factory=lambda: _env_int("MECH_AGENT_NUM_CTX", 32768))
    max_steps: int = field(default_factory=lambda: _env_int("MECH_AGENT_MAX_STEPS", 12))
    timeout: float = field(default_factory=lambda: _env_float("MECH_AGENT_TIMEOUT", 600.0))
    keep_alive: Optional[str] = field(
        default_factory=lambda: os.environ.get("MECH_AGENT_KEEP_ALIVE") or None
    )
    workspace: Path = field(
        default_factory=lambda: Path(
            os.environ.get(
                "MECH_AGENT_WORKSPACE",
                str(Path(__file__).resolve().parents[1] / "work"),
            )
        )
    )

    def __post_init__(self) -> None:
        self.host = _normalize_host(self.host)
        self.workspace = Path(self.workspace).expanduser().resolve()
        if self.temperature < 0 or self.temperature > 2:
            raise ValueError("temperature doit être comprise entre 0 et 2.")
        if self.num_ctx < 512:
            raise ValueError("num_ctx doit être au moins 512.")
        if self.max_steps < 1:
            raise ValueError("max_steps doit être au moins 1.")
