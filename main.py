"""Interface de linha de comando."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from core import __version__
from core.orchestrator import Orchestrator
from core.knowledge import rebuild, retrieve, knowledge_paths, index_status, pdf_diagnostics, lookup_terms
from core.rag import answer, sources_for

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
    rag = sub.add_parser("rag", help="Consultar uma biblioteca de conhecimento local")
    rag_sub = rag.add_subparsers(dest="rag_command", required=True)
    for action in ("index", "status", "search", "ask", "glossary"):
        command = rag_sub.add_parser(action)
        command.add_argument("--skill", default="documents")
        if action in ("search", "ask"):
            command.add_argument("prompt", nargs="?")
            command.add_argument("--stdin", action="store_true")
            command.add_argument("--limit", type=int, default=4)
        if action == "ask":
            command.add_argument("--model", default="auto")
        if action == "glossary":
            command.add_argument("acronyms", nargs="+", help="Uma a oito siglas")
    args = parser.parse_args(argv)
    try:
        root = Path(__file__).resolve().parent
        app = Orchestrator(root)
        if args.command == "catalog":
            for model in app.models.values():
                print(f"model {model.id}: {model.kind} / {model.backend}")
            for skill in app.skills.values():
                print(f"skill {skill.id}: {skill.title}")
        elif args.command == "rag":
            skill = app.skills.get(args.skill)
            if not skill or skill.permissions:
                raise PermissionError("Skill não encontrada ou não autorizada para RAG.")
            if args.rag_command == "index":
                result = rebuild(root, args.skill)
                result["directory"] = str(knowledge_paths(root, args.skill)[0])
            elif args.rag_command == "status":
                result = index_status(root, args.skill)
            elif args.rag_command == "glossary":
                result = lookup_terms(root, args.skill, [a.upper() for a in args.acronyms])
            else:
                if args.stdin == (args.prompt is not None):
                    raise ValueError("Informe uma pergunta ou use --stdin, não ambos.")
                prompt = sys.stdin.read(32769) if args.stdin else args.prompt
                if args.rag_command == "search":
                    result = sources_for(retrieve(root, args.skill, prompt, args.limit))
                else:
                    result = asdict(answer(app, prompt, args.model, args.skill, root, args.limit))
            if args.rag_command in ('search', 'ask', 'glossary'):
                diagnostics = pdf_diagnostics(root, args.skill)
                empty = sum(len(d['pages_without_text']) for d in diagnostics)
                if empty:
                    print(f'Arandu: {empty} página(s) PDF sem texto extraível. Consulte rag status; OCR não implementado.', file=sys.stderr)
            print(json.dumps(result, ensure_ascii=False, indent=2))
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
