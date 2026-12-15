"""Interface de ligne de commande de l'agent."""

from __future__ import annotations

import argparse
import json
import textwrap
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import __version__
from .agent import AgentError, MechanicalAgent
from .client import OllamaClient, OllamaError
from .config import Config
from .tools import SIDE_EFFECTING_TOOLS, TOOL_SCHEMAS, ToolContext, execute_tool


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ollama-mech-agent",
        description=(
            "Agent local d'ingénierie mécanique : modèle Ollama + calculs "
            "+ outils SolidWorks."
        ),
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        help="Question unique. Sans valeur, ouvre une session interactive.",
    )
    parser.add_argument("--model", help="Nom du modèle Ollama (ex. qwen3.5:9b).")
    parser.add_argument("--host", help="URL du serveur Ollama (défaut : http://127.0.0.1:11434).")
    parser.add_argument("--temperature", type=float, help="Température de génération (0 à 2).")
    parser.add_argument("--num-ctx", type=int, help="Taille de contexte en tokens (défaut : 32768).")
    parser.add_argument("--max-steps", type=int, help="Nombre maximal d'appels d'outils par demande.")
    parser.add_argument("--timeout", type=float, help="Timeout d'une requête Ollama en secondes.")
    parser.add_argument("--workspace", help="Dossier de travail de l'agent (défaut : agent/work).")
    parser.add_argument("--dry-run", action="store_true", help="Affiche les appels d'outils sans exécuter ceux qui modifient l'état.")
    parser.add_argument("--yes", action="store_true", help="Valide automatiquement les scripts SolidWorks (à réserver aux essais contrôlés).")
    parser.add_argument("--list-models", action="store_true", help="Liste les modèles installés dans Ollama.")
    parser.add_argument("--version", action="store_true", help="Affiche la version de l'agent.")
    parser.add_argument("--no-banner", action="store_true", help="Supprime l'en-tête de session.")
    return parser


def _configure(args: argparse.Namespace) -> Config:
    config = Config()
    if args.host:
        config = Config(host=args.host)
    if args.model:
        config.model = args.model
    if args.temperature is not None:
        if not 0.0 <= args.temperature <= 2.0:
            raise ValueError("--temperature doit être comprise entre 0 et 2.")
        config.temperature = args.temperature
    if args.num_ctx is not None:
        if args.num_ctx < 512:
            raise ValueError("--num-ctx doit être au moins 512.")
        config.num_ctx = args.num_ctx
    if args.max_steps is not None:
        if args.max_steps < 1:
            raise ValueError("--max-steps doit être au moins 1.")
        config.max_steps = args.max_steps
    if args.timeout is not None:
        if args.timeout <= 0:
            raise ValueError("--timeout doit être supérieur à 0.")
        config.timeout = args.timeout
    if args.workspace:
        config.workspace = Path(args.workspace).expanduser().resolve()
    config.workspace.mkdir(parents=True, exist_ok=True)
    return config


def _print_banner(config: Config) -> None:
    print("=" * 72)
    print(f" Ollama MecAgent {__version__}")
    print(f" Modèle : {config.model}")
    print(f" API    : {config.host}")
    print(f" Outils : {len(TOOL_SCHEMAS)}")
    print("=" * 72)


def _print_models(client: OllamaClient) -> int:
    data = client.tags()
    models = data.get("models") or []
    if not models:
        print("Aucun modèle installé. Exemple : ollama pull qwen3.5:9b")
        return 0

    print(f"{'NOM':<42} {'TAILLE':>10}  MODIFIÉ")
    for model in models:
        name = model.get("name") or model.get("model") or "?"
        size = model.get("size", 0)
        try:
            size_text = f"{float(size) / 1e9:.1f} Go"
        except (TypeError, ValueError):
            size_text = str(size)
        modified = model.get("modified_at") or model.get("modified") or ""
        print(f"{name:<42} {size_text:>10}  {modified}")
    return 0


def _print_capabilities(client: OllamaClient, model: str) -> None:
    try:
        info = client.show(model)
    except OllamaError as exc:
        print(f"  {model}: détails indisponibles ({exc})")
        return
    capabilities = info.get("capabilities") or []
    tools = "outils" if "tools" in capabilities else "pas d'outils détecté"
    size = info.get("size")
    try:
        size_text = f"{float(size) / 1e9:.1f} Go" if size else ""
    except (TypeError, ValueError):
        size_text = ""
    print(f"  {model:<42} {tools:<22} {size_text}".rstrip())


def _make_executor(
    context: ToolContext,
    assume_yes: bool,
) -> Callable[[str, Dict[str, Any]], Dict[str, Any]]:
    def execute(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if context.dry_run and name in SIDE_EFFECTING_TOOLS:
            return execute_tool(name, arguments, context)

        if name == "sw_run_script":
            script = str(arguments.get("script") or "")
            description = str(arguments.get("description") or "")
            print("\n[script SolidWorks proposé]")
            if description:
                print(description)
            print(textwrap.indent(script[:6000], "  "))
            if assume_yes:
                print("[--yes] exécution automatique")
            else:
                answer = input("Exécuter ce script dans SolidWorks ? [o/N] ")
                if answer.strip().lower() not in {"o", "oui", "y", "yes"}:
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

    return execute


def _print_tool_call(name: str, arguments: Dict[str, Any]) -> None:
    print(f"\n[outil] {name}")
    if not arguments:
        return
    if name == "sw_run_script":
        print("  (le script est affiché avant la confirmation)")
        return
    text = json.dumps(arguments, ensure_ascii=False, indent=2)
    print(textwrap.indent(text[:1200], "  "))


def _print_tool_result(name: str, result: Dict[str, Any]) -> None:
    if not isinstance(result, dict):
        print(f"[résultat] {result}")
        return
    if not result.get("ok", False):
        print(f"[erreur] {name}: {result.get('error') or result}")
        return
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print("[result]")
    print(textwrap.indent(text[:1600], "  "))


def _run_once(
    agent: MechanicalAgent,
    prompt: str,
    config: Config,
    no_banner: bool,
    dry_run: bool,
) -> int:
    if not no_banner:
        _print_banner(config)
    if dry_run:
        print("Mode essai : les outils qui modifient l'état ne seront pas exécutés.")
    print("\n[demande]")
    print(prompt)
    try:
        answer = agent.run(prompt)
    except AgentError as exc:
        print(f"\n[erreur agent] {exc}")
        return 1
    except OllamaError as exc:
        print(f"\n[erreur Ollama] {exc}")
        return 1
    print("\n" + "=" * 72)
    print(answer)
    print("=" * 72)
    return 0


def _repl(agent: MechanicalAgent, config: Config, dry_run: bool) -> int:
    _print_banner(config)
    print("Tapez /help pour les commandes, /quit pour quitter.")
    if dry_run:
        print("Mode essai actif : les outils modifiants ne seront pas exécutés.")
    if config.keep_alive:
        print(f"Maintien du modèle en mémoire : {config.keep_alive}.")

    while True:
        try:
            line = input("\n> ").strip()
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print("\nInterrompu.")
            return 130

        if not line:
            continue
        if line.startswith("/"):
            command, _, argument = line.partition(" ")
            command = command.lower()
            argument = argument.strip()
            if command in {"/quit", "/exit"}:
                return 0
            if command == "/help":
                print(
                    "Commandes : /help, /quit, /clear, /model [nom], "
                    "/models, /tools."
                )
                continue
            if command == "/clear":
                agent.clear_history()
                print("Contexte réinitialisé.")
                continue
            if command == "/model":
                if argument:
                    config.model = argument
                    print(f"Modèle : {argument}")
                else:
                    print(f"Modèle actuel : {config.model}")
                continue
            if command == "/models":
                try:
                    data = agent.client.tags()
                    models = [
                        m.get("name") or m.get("model") or "?"
                        for m in (data.get("models") or [])
                    ]
                    if not models:
                        print("Aucun modèle installé.")
                        continue
                    print("Modèles installés :")
                    for name in models:
                        _print_capabilities(agent.client, name)
                except OllamaError as exc:
                    print(f"Impossible de lister les modèles : {exc}")
                continue
            if command == "/tools":
                for schema in TOOL_SCHEMAS:
                    function = schema["function"]
                    print(f"  {function['name']}: {function['description'][:160]}")
                continue
            print(f"Commande inconnue : {command}. Tapez /help.")
            continue

        try:
            answer = agent.run(line)
        except AgentError as exc:
            print(f"\n[erreur agent] {exc}")
        except OllamaError as exc:
            print(f"\n[erreur Ollama] {exc}")
        except KeyboardInterrupt:
            print("\nInterrompu.")
            return 130
        else:
            print("\n" + "=" * 72)
            print(answer)
            print("=" * 72)


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.version:
        print(f"ollama-mech-agent {__version__}")
        return 0

    try:
        config = _configure(args)
    except ValueError as exc:
        parser.error(str(exc))
        return 2  # pragma: no cover - parser.error lève SystemExit

    if args.list_models:
        client = OllamaClient(config.host, timeout=min(30.0, config.timeout))
        try:
            return _print_models(client)
        except OllamaError as exc:
            print(f"Impossible de joindre Ollama : {exc}")
            print("Vérifiez que le service tourne : ollama serve")
            return 1

    context = ToolContext(config.workspace, dry_run=args.dry_run)
    executor = _make_executor(context, args.yes)
    agent = MechanicalAgent(
        client=OllamaClient(config.host, timeout=config.timeout),
        config=config,
        tool_executor=executor,
        on_tool_call=_print_tool_call,
        on_tool_result=_print_tool_result,
    )

    if args.prompt:
        return _run_once(agent, args.prompt, config, args.no_banner, args.dry_run)

    try:
        return _repl(agent, config, args.dry_run)
    except OllamaError as exc:
        print(f"[erreur Ollama] {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
