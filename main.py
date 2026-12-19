"""Interface de linha de comando."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from core import __version__
from core.orchestrator import Orchestrator

def main(argv=None):
    parser = argparse.ArgumentParser(prog="arandu", description="Arandu: inteligência local e modular")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("catalog", help="Listar modelos e skills")
    for name, help_text in (("ask", "Executar uma consulta local"),
                            ("plan", "Explicar o roteamento, sem inferência")):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("prompt", nargs="?")
        command.add_argument("--stdin", action="store_true", help="Ler consulta da entrada padrão")
        command.add_argument("--model", default="auto")
        command.add_argument("--skill", default="auto")
        if name == "ask":
            command.add_argument("--explain", action="store_true", help="Exibir metadados do plano em stderr")
    args = parser.parse_args(argv)
    try:
        app = Orchestrator(Path(__file__).resolve().parent)
        if args.command == "catalog":
            for model in app.models.values():
                print(f"model {model.id}: {model.kind} / {model.backend}")
            for skill in app.skills.values():
                print(f"skill {skill.id}: {skill.title}")
        else:
            if args.stdin == (args.prompt is not None):
                raise ValueError("Informe uma pergunta ou use --stdin, não ambos.")
            prompt = sys.stdin.read(32769) if args.stdin else args.prompt
            plan = app.plan(prompt, args.model, args.skill)
            metadata = json.dumps(asdict(plan), ensure_ascii=False, indent=2)
            if args.command == "plan":
                print(metadata)
            else:
                if args.explain:
                    print(metadata, file=sys.stderr)
                print(app.execute(prompt, plan))
        return 0
    except (ValueError, OSError, RuntimeError, PermissionError) as exc:
        print(f"Arandu: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
