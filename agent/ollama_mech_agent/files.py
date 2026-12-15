"""Lecture et écriture de fichiers confinés à un espace de travail."""

from __future__ import annotations

from pathlib import Path

MAX_READ_BYTES = 200_000
MAX_WRITE_BYTES = 200_000


class WorkspaceError(ValueError):
    """Levée lorsqu'un chemin sort de l'espace de travail autorisé."""


def resolve_in_workspace(path: str | Path, workspace: Path) -> Path:
    """Résout ``path`` et vérifie qu'il reste sous ``workspace``."""

    root = workspace.expanduser().resolve()
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise WorkspaceError(
            "Le chemin se situe en dehors de l'espace de travail autorisé."
        ) from exc
    return resolved


def read_text(path: str | Path, workspace: Path, max_bytes: int = MAX_READ_BYTES) -> dict:
    """Lit un fichier texte sous ``workspace``.

    Retourne ``{"ok": True, "path": ..., "content": ..., "truncated": bool}``.
    """

    if max_bytes < 1 or max_bytes > 1_000_000:
        raise ValueError("max_bytes doit être compris entre 1 et 1 000 000.")

    resolved = resolve_in_workspace(path, workspace)
    if not resolved.exists():
        raise FileNotFoundError(f"Fichier introuvable : {resolved}")
    if not resolved.is_file():
        raise IsADirectoryError(f"Le chemin pointe vers un répertoire : {resolved}")

    data = resolved.read_bytes()
    truncated = len(data) > max_bytes
    if truncated:
        data = data[:max_bytes]

    if b"\x00" in data:
        raise ValueError("Le fichier semble binaire ; seuls les fichiers texte sont lus.")

    content = data.decode("utf-8-sig", errors="replace")
    return {
        "ok": True,
        "path": str(resolved),
        "relative_path": str(resolved.relative_to(workspace.resolve())),
        "bytes": len(data),
        "truncated": truncated,
        "content": content,
    }


def write_text(
    path: str | Path,
    content: str,
    workspace: Path,
    overwrite: bool = False,
) -> dict:
    """Écrit un fichier texte sous ``workspace``.

    Si le fichier existe déjà, ``overwrite`` doit être ``True``.
    """

    if len(content.encode("utf-8")) > MAX_WRITE_BYTES:
        raise ValueError(
            f"Contenu trop volumineux (maximum : {MAX_WRITE_BYTES} octets)."
        )

    resolved = resolve_in_workspace(path, workspace)
    if resolved.exists() and not overwrite:
        raise FileExistsError(
            f"Le fichier existe déjà : {resolved}. Utilisez overwrite=true "
            "pour le remplacer."
        )
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(content, encoding="utf-8")
    return {
        "ok": True,
        "path": str(resolved),
        "relative_path": str(resolved.relative_to(workspace.resolve())),
        "bytes": len(content.encode("utf-8")),
    }
