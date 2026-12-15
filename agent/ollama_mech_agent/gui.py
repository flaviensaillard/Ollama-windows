"""Interface graphique Tkinter de MecaAssistant.

L'agent travaille exactement comme en CLI, mais l'échange est présenté dans une
fenêtre : journal de conversation, saisie, statut. Le travail lourd (appels au
modèle et appels COM à SolidWorks) tourne dans un thread ; ce thread ne touche
jamais aux widgets : il publie des événements dans une file d'attente que la
fenêtre vide régulièrement via ``after``. La confirmation d'un script VBScript
passe par le même mécanisme — le thread attend une réponse, l'utilisateur
répond dans la fenêtre, sans bloquer l'interface.
"""

from __future__ import annotations

import itertools
import json
import queue
import sys
import threading
import textwrap
from typing import Any, Dict, List, Optional, Tuple

try:  # tkinter fait partie de la stdlib, mais n'est pas toujours installé
    import tkinter as tk
    from tkinter import ttk
except ImportError:  # pragma: no cover - dépend de l'installation Python
    tk = None  # type: ignore[assignment]
    ttk = None  # type: ignore[assignment]

from . import __version__
from .agent import AgentError, MechanicalAgent
from .client import OllamaClient, OllamaError
from .config import Config
from .tools import ToolContext, execute_tool

MAX_ARGUMENT_CHARS = 600
MAX_RESULT_CHARS = 1400
MAX_SCRIPT_PREVIEW = 4000
POLL_INTERVAL_MS = 100


def format_tool_call(name: str, arguments: Dict[str, Any]) -> List[str]:
    """Retourne les lignes à afficher pour un appel d'outil."""
    lines = [f"[outil] {name}"]
    if not arguments:
        return lines
    if name == "sw_run_script":
        return lines + ["  (le script est affiché avant la confirmation)"]
    text = json.dumps(arguments, ensure_ascii=False, indent=2, default=str)
    if len(text) > MAX_ARGUMENT_CHARS:
        text = text[:MAX_ARGUMENT_CHARS] + "\n… (arguments tronqués)"
    indented = textwrap.indent(text, "  ").splitlines()
    return lines + indented[:14]


def format_tool_result(result: Any) -> List[str]:
    """Retourne les lignes à afficher pour le résultat d'un outil."""
    if not isinstance(result, dict):
        return [f"[résultat] {result}"]
    if not result.get("ok", False):
        detail = result.get("error") or result.get("status") or result
        return [f"[erreur] {detail}"]
    text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + "\n… (résultat tronqué)"
    return ["[résultat]"] + textwrap.indent(text, "  ").splitlines()


class ConfirmationBroker:
    """Demande l'accord de l'utilisateur depuis un thread de travail.

    ``request`` est appelé dans le thread qui exécute l'agent : il dépose la
    demande puis attend. La fenêtre, dans le thread principal, appelle
    ``resolve`` après l'affichage d'une boîte de dialogue.
    """

    def __init__(self) -> None:
        self._pending: Dict[int, Tuple[threading.Event, bool]] = {}
        self._requests: "queue.Queue[Tuple[int, str, str]]" = queue.Queue()
        self._counter = itertools.count(1)

    def request(self, script: str, description: str) -> bool:
        key = next(self._counter)
        event = threading.Event()
        self._pending[key] = (event, False)
        self._requests.put((key, script, description))
        event.wait()
        return self._pending.pop(key, (None, False))[1]

    def resolve(self, key: int, approved: bool) -> None:
        pending = self._pending.get(key)
        if pending is None:
            return
        event, _ = pending
        self._pending[key] = (event, approved)
        event.set()

    def cancel_all(self) -> None:
        for key in list(self._pending):
            self.resolve(key, False)


class MecaAssistantWindow:
    """Fenêtre de conversation : journal, saisie, statut."""

    def __init__(self, root: Any, config: Config) -> None:
        self.root = root
        self.config = config
        self.events: "queue.Queue[Any]" = queue.Queue()
        self.broker = ConfirmationBroker()
        self._agent: Optional[MechanicalAgent] = None
        self._busy = False
        self._dry_run = False
        self._build_ui()
        self._update_header()
        self.root.after(POLL_INTERVAL_MS, self._pump)
        self.root.after(600, self._refresh_models)

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        self.root.title(f"MecaAssistant {__version__} — Ollama local")
        self.root.geometry("900x620")
        self.root.minsize(720, 480)

        header = tk.Frame(self.root)
        header.pack(fill="x", padx=10, pady=(10, 0))
        self.header_var = tk.StringVar(value="")
        tk.Label(header, textvariable=self.header_var, anchor="w").pack(fill="x")
        self.status_var = tk.StringVar(value="Prêt.")
        tk.Label(header, textvariable=self.status_var, anchor="w", fg="#555").pack(fill="x")

        body = tk.Frame(self.root)
        body.pack(fill="both", expand=True, padx=10, pady=8)

        self.log = tk.Text(body, wrap="word", state="disabled", height=16)
        scrollbar = tk.Scrollbar(body, command=self.log.yview)
        self.log.configure(yscrollcommand=scrollbar.set)
        self.log.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        for tag, colour, style in (
            ("user", "#1f4e9c", ""),
            ("assistant", "#111111", ""),
            ("tool", "#8a4b00", ""),
            ("result", "#333333", ""),
            ("error", "#b00020", "bold"),
            ("system", "#666666", "italic"),
        ):
            self.log.tag_configure(tag, foreground=colour, font=("", 10, style) if style else ("", 10))

        footer = tk.Frame(self.root)
        footer.pack(fill="x", padx=10, pady=(0, 10))

        self.dry_run_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            footer,
            text="Mode lecture seule (ne pas exécuter les outils modifiants)",
            variable=self.dry_run_var,
            command=self._toggle_dry_run,
        ).pack(side="left")

        tk.Label(footer, text="Modèle :").pack(side="left", padx=(12, 4))
        self.model_var = tk.StringVar(value=self.config.model)
        self.model_box = ttk.Combobox(footer, textvariable=self.model_var, width=22, state="readonly")
        self.model_box.pack(side="left")
        self.model_box.bind("<<ComboboxSelected>>", self._on_model_change)

        tk.Label(footer, text="Contexte :").pack(side="left", padx=(12, 4))
        self.ctx_var = tk.StringVar(value=str(self.config.num_ctx))
        self.ctx_box = tk.Spinbox(
            footer,
            from_=512,
            to=262144,
            increment=512,
            width=9,
            textvariable=self.ctx_var,
        )
        self.ctx_box.pack(side="left")
        self.ctx_box.bind("<FocusOut>", self._on_context_change)
        self.ctx_box.bind("<Return>", self._on_context_change)

        self.input = tk.Entry(self.root, font=("", 11))
        self.input.pack(fill="x", padx=10)
        self.input.bind("<Return>", lambda _event: self._submit())

        actions = tk.Frame(self.root)
        actions.pack(fill="x", padx=10, pady=(0, 10))
        self.send_button = tk.Button(actions, text="Envoyer", command=self._submit)
        self.send_button.pack(side="right")
        self.new_button = tk.Button(actions, text="Nouvelle conversation", command=self._new_conversation)
        self.new_button.pack(side="left")

    def _update_header(self) -> None:
        self.header_var.set(
            f"Modèle : {self.config.model}   ·   contexte : {self.config.num_ctx:,} tokens"
            f"   ·   {len(self._tool_names())} outils"
        )

    def _tool_names(self) -> List[str]:
        from .tools import TOOL_SCHEMAS

        return [schema["function"]["name"] for schema in TOOL_SCHEMAS]

    # -------------------------------------------------------------- rendu

    def _append(self, text: str, tag: str = "assistant") -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n", tag)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _append_lines(self, lines: List[str], tag: str) -> None:
        for line in lines:
            self._append(line, tag)

    # --------------------------------------------------------------- events

    def _pump(self) -> None:
        """Vide la file d'événements ; programmé de façon périodique."""
        try:
            while True:
                event = self.events.get_nowait()
                self._handle(event)
        except queue.Empty:
            pass
        self.root.after(POLL_INTERVAL_MS, self._pump)

    def _handle(self, event: Any) -> None:
        kind = event[0]
        if kind == "tool_call":
            _, name, arguments = event
            self._append_lines(format_tool_call(name, arguments), "tool")
            self.status_var.set(f"Appel de l'outil {name}…")
        elif kind == "tool_result":
            _, name, result = event
            self._append_lines(format_tool_result(result), "result")
            if isinstance(result, dict) and result.get("ok") is False:
                self.status_var.set(f"{name} : échec (voir ci-dessus)")
            else:
                self.status_var.set(f"{name} : terminé")
        elif kind == "confirm":
            _, key, script, description = event
            approved = self._ask_confirmation(script, description)
            self.broker.resolve(key, approved)
        elif kind == "answer":
            self._append(str(event[1]), "assistant")
            self._busy = False
            self.send_button.configure(state="normal")
            self.status_var.set("Prêt.")
        elif kind == "error":
            self._append(str(event[1]), "error")
            self._busy = False
            self.send_button.configure(state="normal")
            self.status_var.set("Erreur — voir le message ci-dessus.")

    # --------------------------------------------------------- interaction

    def _submit(self) -> None:
        text = self.input.get().strip()
        if not text or self._busy:
            return
        self.input.delete(0, "end")
        self._append(text, "user")
        self._busy = True
        self.send_button.configure(state="disabled")
        self.status_var.set("Traitement en cours…")
        threading.Thread(target=self._worker, args=(text,), daemon=True).start()

    def _worker(self, text: str) -> None:
        try:
            if self._agent is None:
                self._agent = self._make_agent()
            answer = self._agent.run(text)
            self.events.put(("answer", answer))
        except OllamaError as exc:
            self.events.put(("error", f"Ollama : {exc}"))
        except AgentError as exc:
            self.events.put(("error", f"Agent : {exc}"))
        except Exception as exc:  # noqa: BLE001 - l'interface doit rester vivante
            self.events.put(("error", f"{type(exc).__name__}: {exc}"))

    def _make_agent(self) -> MechanicalAgent:
        context = ToolContext(workspace=self.config.workspace, dry_run=self._dry_run)

        def executor(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
            if name == "sw_run_script":
                script = str(arguments.get("script") or "")
                description = str(arguments.get("description") or "")
                if not self.broker.request(script, description):
                    return {
                        "ok": False,
                        "cancelled": True,
                        "note": (
                            "L'utilisateur a refusé l'exécution du script. "
                            "N'insiste pas ; propose une autre approche."
                        ),
                    }
                arguments = {**arguments, "confirm": True}
            return execute_tool(name, arguments, context)

        return MechanicalAgent(
            client=OllamaClient(self.config.host, timeout=self.config.timeout),
            config=self.config,
            tool_executor=executor,
            on_tool_call=lambda name, args: self.events.put(("tool_call", name, args)),
            on_tool_result=lambda name, result: self.events.put(
                ("tool_result", name, result)
            ),
        )

    def _ask_confirmation(self, script: str, description: str) -> bool:
        dialog = tk.Toplevel(self.root)
        dialog.title("Script SolidWorks à exécuter")
        dialog.transient(self.root)
        dialog.resizable(False, False)

        frame = tk.Frame(dialog, padx=12, pady=12)
        frame.pack(fill="both", expand=True)

        if description:
            tk.Label(frame, text=description, wraplength=560, justify="left").pack(anchor="w")

        preview = script
        if len(preview) > MAX_SCRIPT_PREVIEW:
            preview = preview[:MAX_SCRIPT_PREVIEW] + "\n… (script tronqué)"
        text = tk.Text(frame, height=12, wrap="none")
        scrollbar = tk.Scrollbar(frame, command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        text.insert("1.0", preview)
        text.configure(state="disabled")

        buttons = tk.Frame(frame)
        buttons.pack(fill="x", pady=(10, 0))

        def approve() -> None:
            dialog.result = True
            dialog.destroy()

        def cancel() -> None:
            dialog.result = False
            dialog.destroy()

        dialog.result = False
        tk.Button(buttons, text="Exécuter", command=approve).pack(side="right", padx=(6, 0))
        tk.Button(buttons, text="Annuler", command=cancel).pack(side="right")
        dialog.bind("<Escape>", lambda _event: cancel())
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        self.root.wait_window(dialog)
        return bool(getattr(dialog, "result", False))

    def _toggle_dry_run(self) -> None:
        self._dry_run = bool(self.dry_run_var.get())
        self.status_var.set(
            "Mode lecture seule : les outils modifiants ne seront pas exécutés."
            if self._dry_run
            else "Prêt."
        )

    def _on_model_change(self, _event: Any = None) -> None:
        self.config.model = self.model_var.get().strip()
        self._update_header()

    def _on_context_change(self, _event: Any = None) -> None:
        try:
            value = int(self.ctx_var.get())
        except ValueError:
            value = self.config.num_ctx
        value = max(512, min(262144, value))
        self.config.num_ctx = value
        self.ctx_var.set(str(value))
        self._update_header()

    def _new_conversation(self) -> None:
        if self._busy:
            return
        if self._agent is not None:
            self._agent.clear_history()
        for tag in ("user", "assistant", "tool", "result", "error", "system"):
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            self.log.configure(state="disabled")
        self.status_var.set("Nouvelle conversation.")

    def _refresh_models(self) -> None:
        try:
            data = OllamaClient(self.config.host, timeout=5.0).tags()
        except OllamaError:
            self.status_var.set("Ollama injoignable : vérifiez qu'il est démarré.")
            return
        names = [
            item.get("name") or item.get("model")
            for item in (data.get("models") or [])
            if item.get("name") or item.get("model")
        ]
        if names:
            self.model_box["values"] = names
            if self.config.model not in names and names:
                self.config.model = names[0]
                self.model_var.set(names[0])
                self._update_header()
        else:
            self.status_var.set("Aucun modèle installé dans Ollama.")

    def _on_close(self) -> None:
        self.broker.cancel_all()
        self.root.destroy()


def main() -> int:
    if tk is None:
        print(
            "Tkinter n'est pas disponible dans cette installation de Python. "
            "Réinstallez Python avec cette option cochée, ou utilisez la CLI : "
            "python run.py",
            file=sys.stderr,
        )
        return 1
    config = Config()
    root = tk.Tk()
    window = MecaAssistantWindow(root, config)
    root.protocol("WM_DELETE_WINDOW", window._on_close)
    root.mainloop()
    return 0
