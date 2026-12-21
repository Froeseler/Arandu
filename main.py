"""Interface de linha de comando."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from core import __version__
from core.orchestrator import Orchestrator
from core.catalog import load_skills
from core.knowledge import rebuild, retrieve, knowledge_paths, index_status, pdf_diagnostics, lookup_terms
from core.rag import answer, sources_for
from core import hybrid, memory, skill_storage, skill_manager

def main(argv=None):
    parser = argparse.ArgumentParser(prog="arandu", description="Arandu: inteligência local e modular")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("catalog", help="Listar modelos e skills")
    studio=sub.add_parser("studio",help="Abrir o Studio visual local")
    studio.add_argument("--port",type=int,default=0,help="Porta local (0 = automática)")
    studio.add_argument("--no-browser",action="store_true")
    for name, help_text in (("ask", "Executar uma consulta local"),
                            ("plan", "Explicar o roteamento, sem inferência")):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("prompt", nargs="?")
        command.add_argument("--stdin", action="store_true", help="Ler consulta da entrada padrão")
        command.add_argument("--model", default="auto")
        command.add_argument("--skill", default="auto")
        if name == "ask":
            command.add_argument("--explain", action="store_true", help="Exibir metadados do plano em stderr")
    skills = sub.add_parser("skill", help="Recursos locais da skill")
    skills_sub = skills.add_subparsers(dest="skill_command", required=True)
    for action in ("resources","enable","disable","uninstall","create"):
        command = skills_sub.add_parser(action)
        command.add_argument("--skill", required=True)
        if action=="create":
            command.add_argument("--title",required=True)
            command.add_argument("--description",default="")
        if action=="uninstall":
            command.add_argument("--yes",action="store_true")
    skills_sub.add_parser("list")
    agent=sub.add_parser("agent",help="Descoberta de especialistas para agentes locais")
    agent.add_subparsers(dest="agent_command",required=True).add_parser("discover")
    skills_sub.add_parser("migrate-layout",help="Migrar pastas antigas sem apagar dados").add_argument("--yes",action="store_true")
    mem = sub.add_parser("memory", help="Gerenciar memória persistente por skill")
    mem_sub = mem.add_subparsers(dest="memory_command", required=True)
    for action in ("status","enable","disable","add","list","update","remove","clear"):
        command = mem_sub.add_parser(action)
        command.add_argument("--skill", required=True)
        if action in ("update","remove"):
            command.add_argument("id", type=int)
        if action in ("add","update"):
            command.add_argument("text", nargs="?")
            command.add_argument("--stdin", action="store_true")
            command.add_argument("--kind", choices=("note","preference"), default="note")
        if action=="clear":
            command.add_argument("--yes", action="store_true")
    prep = sub.add_parser("preprocess", help="Configurar o processamento de um especialista")
    prep.add_argument("--skill", required=True)
    prep.add_argument("--engine", choices=("native", "docling"))
    rag = sub.add_parser("rag", help="Consultar uma biblioteca de conhecimento local")
    rag_sub = rag.add_subparsers(dest="rag_command", required=True)
    for action in ("index", "status", "search", "ask", "glossary", "chat", "embed"):
        command = rag_sub.add_parser(action)
        command.add_argument("--skill", default="auto" if action == "chat" else "interface")
        if action in ("search", "ask"):
            command.add_argument("prompt", nargs="?")
            command.add_argument("--stdin", action="store_true")
            command.add_argument("--limit", type=int, default=4)
        if action in ("search", "ask", "chat"):
            command.add_argument("--retrieval", choices=("lexical", "hybrid"), default="lexical")
        if action in ("ask", "chat"):
            command.add_argument("--model", default="auto")
        if action == "ask":
            command.add_argument("--context", default="", help="Contexto anterior da conversa")
            command.add_argument("--allow-remote",action="store_true",help="Autoriza envio da pergunta e evidências a uma API externa selecionada")
        if action == "chat":
            command.add_argument("--limit", type=int, default=4)
            command.add_argument("--remember", action="store_true", help="Gravar perguntas na memória de uma skill explícita")
        if action == "glossary":
            command.add_argument("acronyms", nargs="+", help="Uma a oito siglas")
    args = parser.parse_args(argv)
    try:
        root = Path(__file__).resolve().parent
        if args.command=="studio":
            from skills.interface.server import run
            if not 0<=args.port<=65535: raise ValueError("Porta inválida.")
            return run(root,args.port,not args.no_browser)
        if args.command=="skill" and args.skill_command=="migrate-layout":
            print(json.dumps(skill_storage.migrate_layout(root,confirmed=args.yes),ensure_ascii=False,indent=2))
            return 0
        if args.command=="skill" and args.skill_command!="resources":
            action=args.skill_command
            if action=="list":
                result=skill_manager.list_local(root)
            elif action=="create":
                result=skill_manager.create(root,args.skill,args.title,args.description)
            elif action=="uninstall":
                result=skill_manager.uninstall(root,args.skill,confirmed=args.yes)
            else:
                result=skill_manager.set_active(root,args.skill,action=="enable")
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 0
        if args.command=="agent":
            print(json.dumps(skill_manager.agent_catalog(root),ensure_ascii=False,indent=2))
            return 0
        app = Orchestrator(root)
        if args.command == "preprocess":
            from skills.preprocessing import pipeline
            skill = app.skills.get(args.skill)
            if not skill or skill.permissions: raise PermissionError("Skill não autorizada.")
            config = pipeline.configure(root,args.skill,args.engine) if args.engine else pipeline.settings(root,args.skill)
            print(json.dumps(asdict(config),ensure_ascii=False,indent=2))
        elif args.command == "catalog":
            for model in app.models.values():
                print(f"model {model.id}: {model.kind} / {model.backend}")
            for skill in app.skills.values():
                print(f"skill {skill.id}: {skill.title}")
        elif args.command in ("memory","skill"):
            skill=app.skills.get(args.skill)
            if not skill or skill.permissions:
                raise PermissionError("Skill não encontrada ou não autorizada.")
            if args.command=="skill":
                result=skill_storage.resource_paths(root,args.skill)
            else:
                action=args.memory_command
                if action in ("enable","disable"):
                    result=memory.set_enabled(root,args.skill,action=="enable")
                elif action=="status":
                    result=memory.status(root,args.skill)
                elif action=="list":
                    result=memory.entries(root,args.skill)
                elif action in ("add","update"):
                    if args.stdin == (args.text is not None):
                        raise ValueError("Informe o texto ou --stdin, não ambos.")
                    value=sys.stdin.read(memory.MAX_TEXT+1) if args.stdin else args.text
                    result=memory.add(root,args.skill,value,args.kind) if action=="add" else memory.update(root,args.skill,args.id,value,args.kind)
                elif action=="remove":
                    result=memory.remove(root,args.skill,args.id)
                else:
                    if not args.yes:
                        raise ValueError("Para apagar todos os registros desta skill, use --yes.")
                    result=memory.clear(root,args.skill)
            print(json.dumps(result,ensure_ascii=False,indent=2))
        elif args.command == "rag":
            skill = app.skills.get(args.skill)
            if not (args.skill == "auto" and args.rag_command in ("ask", "chat")) and (not skill or skill.permissions):
                raise PermissionError("Skill não encontrada ou não autorizada para RAG.")
            if args.rag_command == "chat":
                if args.remember and (args.skill == "auto" or not memory.status(root,args.skill)["enabled"]):
                    raise ValueError("--remember exige uma skill explícita com memória ativada.")
                history = []
                print("Chat RAG local. Digite sair ou /reset.")
                while True:
                    try:
                        prompt = input("Você: ").strip()
                    except (EOFError, KeyboardInterrupt):
                        break
                    if prompt.casefold() in ("sair", "/exit"):
                        break
                    if prompt == "/reset":
                        history.clear()
                        print("Histórico apagado.")
                        continue
                    if not prompt:
                        continue
                    try:
                        response = answer(app, prompt, args.model, args.skill, root, args.limit, "\n".join(history)[-8192:], args.retrieval)
                        print(json.dumps(asdict(response), ensure_ascii=False, indent=2))
                        history = (history + [prompt[-2048:]])[-4:]
                        if args.remember:
                            if len(prompt)<=memory.MAX_TEXT:
                                memory.add(root,args.skill,prompt)
                            else:
                                print("Arandu: pergunta longa demais para memória; não foi salva.",file=sys.stderr)
                    except (ValueError, OSError, RuntimeError, PermissionError) as exc:
                        print(f"Arandu: {exc}", file=sys.stderr)
                return 0
            if args.rag_command == "embed":
                result = hybrid.build(app, root, args.skill)
            elif args.rag_command == "index":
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
                    if args.retrieval == "hybrid":
                        passages, metadata = hybrid.search(app, root, args.skill, prompt, args.limit)
                        result = {"sources": sources_for(passages), "retrieval": metadata}
                    else:
                        result = sources_for(retrieve(root, args.skill, prompt, args.limit))
                else:
                    result = asdict(answer(app, prompt, args.model, args.skill, root, args.limit, args.context, args.retrieval,allow_remote=args.allow_remote))
            if args.rag_command in ('search', 'ask', 'glossary'):
                selected = result.get("routing", {}).get("selected") if isinstance(result, dict) and args.skill == "auto" else args.skill
                diagnostics = pdf_diagnostics(root, selected) if selected else []
                empty = sum(len(d['pages_without_text']) for d in diagnostics)
                if empty:
                    print(f'Arandu: {empty} página(s) PDF sem texto extraível. Consulte rag status e config/ocr.toml.', file=sys.stderr)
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
