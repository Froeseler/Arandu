"""Interface inicial de linha de comando."""
import argparse
from pathlib import Path
import sys
from core import __version__
from core.orchestrator import Orchestrator

def main(argv=None):
    parser = argparse.ArgumentParser(prog="arandu", description="Arandu: inteligência local e modular")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("catalog", help="Listar modelos e skills")
    ask = sub.add_parser("ask", help="Executar uma consulta local")
    ask.add_argument("prompt")
    ask.add_argument("--model", default="demo")
    ask.add_argument("--skill", default="general")
    args = parser.parse_args(argv)
    try:
        app = Orchestrator(Path(__file__).resolve().parent)
        if args.command == "catalog":
            for model in app.models.values():
                print(f"model {model.id}: {model.kind} / {model.backend}")
            for skill in app.skills.values():
                print(f"skill {skill.id}: {skill.title}")
        else:
            print(app.ask(args.prompt, args.model, args.skill))
        return 0
    except (ValueError, OSError, RuntimeError, PermissionError) as exc:
        print(f"Arandu: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
