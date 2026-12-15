"""Boucle agent : modèle local + outils + réponse finale."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .config import Config
from .prompts import SYSTEM_PROMPT
from .tools import TOOL_SCHEMAS, ToolContext, execute_tool


class AgentError(RuntimeError):
    """Erreur de contrôle de la boucle agent."""


ToolExecutor = Callable[[str, Dict[str, Any]], Dict[str, Any]]


@dataclass
class MechanicalAgent:
    """Agent mécanique spécialisé, adossé à Ollama."""

    client: Any
    config: Config
    tool_executor: Optional[ToolExecutor] = None
    system_prompt: str = SYSTEM_PROMPT
    max_steps: Optional[int] = None
    on_tool_call: Optional[Callable[[str, Dict[str, Any]], None]] = None
    on_tool_result: Optional[Callable[[str, Dict[str, Any]], None]] = None

    def __post_init__(self) -> None:
        self.max_steps = self.config.max_steps if self.max_steps is None else self.max_steps
        if self.max_steps < 1:
            raise ValueError("max_steps doit être au moins 1.")
        if self.tool_executor is None:
            self.tool_executor = self._default_executor
        self.messages: List[Dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt}
        ]

    def _default_executor(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        context = getattr(self, "_context", None)
        if context is None:
            raise AgentError(
                "Aucun contexte d'exécution fourni : utilisez une fonction "
                "tool_executor explicite."
            )
        return execute_tool(name, arguments, context)

    def clear_history(self) -> None:
        """Réinitialise le contexte de conversation (le prompt système reste)."""

        self.messages = [{"role": "system", "content": self.system_prompt}]

    def run(self, user_message: str) -> str:
        """Exécute la boucle jusqu'à une réponse finale.

        Le client doit renvoyer le dictionnaire standard d'Ollama :
        ``{"message": {"role": "assistant", "content": "...", "tool_calls": [...]}}``.
        """

        if not isinstance(user_message, str) or not user_message.strip():
            raise ValueError("Le message utilisateur ne peut pas être vide.")

        self.messages.append({"role": "user", "content": user_message})

        for _step in range(self.max_steps):
            response = self.client.chat(
                self.config.model,
                self.messages,
                tools=TOOL_SCHEMAS,
                options={
                    "temperature": self.config.temperature,
                    "num_ctx": self.config.num_ctx,
                },
                keep_alive=self.config.keep_alive,
            )

            if not isinstance(response, dict):
                raise AgentError("Réponse Ollama invalide : objet JSON attendu.")

            message = response.get("message")
            if not isinstance(message, dict):
                raise AgentError("Réponse Ollama invalide : clé 'message' absente.")

            message = dict(message)
            message.setdefault("role", "assistant")
            self.messages.append(message)

            tool_calls = message.get("tool_calls") or []
            if not isinstance(tool_calls, list):
                tool_calls = []

            if not tool_calls:
                content = str(message.get("content") or "").strip()
                if not content:
                    raise AgentError(
                        "Le modèle n'a renvoyé ni texte ni appel d'outil. "
                        "Réessayez avec une formulation plus simple."
                    )
                return content

            for call in tool_calls:
                if not isinstance(call, dict):
                    continue
                function = call.get("function")
                if not isinstance(function, dict):
                    function = {}
                name = function.get("name")
                raw_arguments = function.get("arguments", {})
                if not isinstance(name, str) or not name:
                    name = "inconnu"

                if isinstance(raw_arguments, str):
                    if not raw_arguments.strip():
                        arguments: Dict[str, Any] = {}
                    else:
                        try:
                            parsed = json.loads(raw_arguments)
                            arguments = parsed if isinstance(parsed, dict) else {}
                        except json.JSONDecodeError:
                            self.messages.append(
                                {
                                    "role": "tool",
                                    "tool_name": name,
                                    "content": json.dumps(
                                        {
                                            "ok": False,
                                            "error": (
                                                "Les arguments fournis par l'outil "
                                                "n'étaient pas un objet JSON valide."
                                            ),
                                        },
                                        ensure_ascii=False,
                                    ),
                                }
                            )
                            continue
                elif isinstance(raw_arguments, dict):
                    arguments = raw_arguments
                else:
                    arguments = {}

                if self.on_tool_call is not None:
                    try:
                        self.on_tool_call(name, arguments)
                    except Exception:
                        pass

                try:
                    result = self.tool_executor(name, arguments)
                except Exception as exc:  # noqa: BLE001 - l'agent continue
                    result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

                if not isinstance(result, dict):
                    result = {"ok": True, "result": result}

                if self.on_tool_result is not None:
                    try:
                        self.on_tool_result(name, result)
                    except Exception:
                        pass

                self.messages.append(
                    {
                        "role": "tool",
                        "tool_name": name,
                        "content": json.dumps(result, ensure_ascii=False, default=str),
                    }
                )

        return (
            f"Le processus s'est arrêté après {self.max_steps} étapes sans "
            "réponse finale. Augmentez --max-steps ou simplifiez la demande."
        )
