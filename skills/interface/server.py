"""Studio local, operações explícitas, sem execução de scripts de skills."""
import base64
import binascii
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import io
from urllib.parse import unquote
import os
from pathlib import Path
import secrets
import tempfile
import threading
import webbrowser

from core import __version__, knowledge, memory, rag, skill_manager, ocr
from skills.training import trainer, dataset, qa
from skills.preprocessing import pipeline, references
from core.remote import PROVIDERS, status as remote_status
from . import profile
from core.catalog import load_skills, load_models
from core.orchestrator import Orchestrator
from core.skill_storage import folder, paths, under

MAX_BODY = 45 * 1024 * 1024
ASSETS = {"i18n.js": ("i18n.js","text/javascript; charset=utf-8"),"": ("index.html","text/html; charset=utf-8"),
          "studio.css": ("studio.css","text/css; charset=utf-8"),
          "studio.js": ("studio.js","text/javascript; charset=utf-8")}

# Ferramentas internas: somente arquivos distribuídos, nunca caminhos de recursos descobertos.
TOOL_ASSETS = {
    "tools/typing/": ("tools/typing/index.html", "text/html; charset=utf-8"),
    "tools/typing/index.html": ("tools/typing/index.html", "text/html; charset=utf-8"),
    "tools/typing/style.css": ("tools/typing/style.css", "text/css; charset=utf-8"),
    "tools/typing/app.js": ("tools/typing/app.js", "text/javascript; charset=utf-8"),
}

def _text(value, limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or "\x00" in value:
        raise ValueError("Campo obrigatório ausente ou inválido.")
    return value.strip()

def _skill(root, sid):
    sid=_text(sid,80)
    skill=load_skills(root/"skills").get(sid)
    if skill is None or skill.permissions:
        raise PermissionError("Skill não encontrada, desativada ou não autorizada.")
    return skill

def _documents(root,sid):
    source,_=paths(root,sid)
    result=[]
    for directory,dirs,files in os.walk(source,followlinks=False):
        dirs[:]=sorted(d for d in dirs if not d.startswith(".") and not (Path(directory)/d).is_symlink())
        for name in sorted(files):
            p=Path(directory)/name
            if not name.startswith(".") and p.suffix.lower() in (".txt",".md",".pdf") and not p.is_symlink() and p.is_file():
                result.append({"name":p.relative_to(source).as_posix(),"bytes":p.stat().st_size})
                if len(result)>knowledge.MAX_FILES:
                    raise ValueError("Limite de documentos da skill excedido.")
    return result

def _receive_document(root,source,filename,stream,size,existing):
    filename=_text(filename,200)
    limit=skill_manager.validate_document_name(filename)
    if not 0<size<=limit:
        raise ValueError("Arquivo vazio ou excede a proteção de tamanho.")
    if len(existing)>=knowledge.MAX_FILES:
        raise ValueError("Limite de documentos do acervo excedido.")
    if any(x.casefold()==filename.casefold() for x in existing):
        raise ValueError("Arquivo com esse nome já existe.")
    source.mkdir(parents=True,exist_ok=True)
    target=under(root.resolve(),source/filename)
    fd,tmp=tempfile.mkstemp(prefix=".upload-",dir=source)
    temporary=Path(tmp)
    try:
        with os.fdopen(fd,"wb") as out:
            remaining=size
            while remaining:
                block=stream.read(min(1024*1024,remaining))
                if not block: raise ValueError("Envio incompleto.")
                out.write(block)
                remaining-=len(block)
        if filename.lower().endswith(".pdf"):
            with temporary.open("rb") as inp:
                if not inp.read(1024).startswith(b"%PDF-"):
                    raise ValueError("Arquivo não parece ser PDF.")
        elif "\x00" in temporary.read_text(encoding="utf-8-sig"):
            raise ValueError("Texto binário não permitido.")
        os.link(temporary,target)
    finally:
        temporary.unlink(missing_ok=True)
    return {"name":filename,"bytes":size}

def _upload_stream(root,sid,filename,stream,size):
    _skill(root,sid)
    source,_=paths(root,sid)
    return _receive_document(root,source,filename,stream,size,[x["name"] for x in _documents(root,sid)])

def _upload(root,sid,data):
    # Compatibilidade para clientes antigos; o Studio usa upload binário por fluxo.
    try:
        raw=base64.b64decode(data.get("content",""),validate=True)
    except (ValueError,TypeError,binascii.Error) as exc:
        raise ValueError("Arquivo codificado inválido.") from exc
    return _upload_stream(root,sid,data.get("name"),io.BytesIO(raw),len(raw))

def export_context(root,sid):
    """JSONL privado de fragmentos referenciados, sem inventar pares de treinamento."""
    import sqlite3
    from contextlib import closing
    info=knowledge.ensure_index(root,sid)
    _,index=paths(root,sid)
    target=under(root.resolve(),index.parent/"context.jsonl")
    fd,tmp=tempfile.mkstemp(prefix=".context-",dir=index.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out, closing(sqlite3.connect(index.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            bibliography={}
            for source,page,method,first,last,body,section in db.execute("SELECT source,page,method,first_line,last_line,body,section FROM passages ORDER BY rowid"):
                if source not in bibliography:
                    enriched=references.enrich(root,sid,[{"source":source}])[0]
                    bibliography[source]={k:v for k,v in enriched.items() if k!="source"}
                out.write(json.dumps({"specialist":sid,"source":source,"page":page,"method":method,"first_line":first,"last_line":last,"section":section,"text":body,**bibliography[source]},ensure_ascii=False)+"\n")
        os.replace(tmp,target)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return {"path":str(target),"passages":info["passages"]}

def detail(root,sid):
    skill=_skill(root,sid)
    local=folder(root,sid)
    editable=under(root.resolve(),local/".local.json").is_file()
    return {"skill":asdict(skill),"editable":editable,"documents":_documents(root,sid),
            "index":knowledge.index_status(root,sid),"ocr":asdict(ocr.settings(root,sid)),"memory":memory.status(root,sid),
            "examples":dataset._examples(root,sid),"preprocessing":asdict(pipeline.settings(root,sid))}

def dispatch(root,data,*,documents=()):
    if not isinstance(data,dict):
        raise ValueError("Requisição inválida.")
    action=data.get("action")
    if action=="catalog":
        skills=[{"id":s.id,"title":s.title,"description":s.description,"manual_only":s.manual_only} for s in load_skills(root/"skills").values() if not s.permissions]
        models=[{"id":m.id,"name":m.name,"backend":m.backend} for m in load_models(root/"models").values()
                if m.kind=="llm" and m.backend in ("demo","ollama") and not m.name.lower().endswith(("-cloud",":cloud"))]
        for model in load_models(root/"models").values():
            if model.backend in PROVIDERS and model.kind=="llm":
                models.append({"id":model.id,"name":model.name,"backend":model.backend,**remote_status(model.backend),"remote":True})
        return {"version":__version__,"skills":skills,"models":models}
    if action=="trainer_hardware": return trainer.hardware(root)
    if action=="design":
        app=Orchestrator(root)
        title=_text(data.get("title"),160)
        description=_text(data.get("description"),4096)
        prompt=json.dumps({"objetivo":"Sugira somente o texto de instruções para SKILL.md; não execute nenhuma alteração.", "nome":title,"descricao":description},ensure_ascii=False)
        return {"suggestion":app.ask(prompt,_text(data.get("model"),80),"training")}
    if action=="create":
        keys=data.get("keywords",[])
        if not isinstance(keys,list) or len(keys)>30:
            raise ValueError("Informe até 30 palavras-chave.")
        return skill_manager.create(root,_text(data.get("id"),80),_text(data.get("title"),160),
              _text(data.get("description"),4096),instructions=_text(data.get("instructions"),16000),
              keywords=[_text(k,100) for k in keys], ocr_enabled=data.get("ocr",True), documents=documents)
    if action=="chat":
        app=Orchestrator(root)
        sid=_text(data.get("skill","auto"),80)
        if sid!="auto" and _skill(root,sid).manual_only: raise ValueError("Escolha um especialista de conhecimento.")
        context=data.get("context","")
        if not isinstance(context,str) or len(context)>8192: raise ValueError("Histórico inválido.")
        return asdict(rag.answer(app,_text(data.get("prompt"),32768),_text(data.get("model"),80),sid,root,context=context,retrieval=data.get("retrieval","lexical"),allow_remote=data.get("allow_remote") is True))
    sid=_text(data.get("skill"),80)
    _skill(root,sid)
    if action=="detail": return detail(root,sid)
    if action=="trainer_status": return trainer.manager(root).info(sid)
    if action=="trainer_start":
        if data.get("confirm") is not True: raise ValueError("Confirme o treinamento local.")
        return trainer.manager(root).start(sid,data)
    if action=="trainer_cancel": return trainer.manager(root).cancel(sid)
    if action=="edit":
        if data.get("id",sid)!=sid: raise ValueError("O identificador não pode ser alterado.")
        keys=data.get("keywords",[])
        if not isinstance(keys,list) or len(keys)>30: raise ValueError("Informe até 30 palavras-chave.")
        skill_manager.edit(root,sid,title=_text(data.get("title"),160),description=_text(data.get("description"),4096),
                           keywords=[_text(k,100) for k in keys],instructions=_text(data.get("instructions"),16000))
        return detail(root,sid)
    if action=="instructions":
        local=folder(root,sid)
        if not under(root.resolve(),local/".local.json").is_file():
            raise PermissionError("Somente skills criadas localmente podem ser editadas pelo Studio.")
        value=_text(data.get("instructions"),16000)
        raw=value.encode("utf-8")
        if len(raw)>65536: raise ValueError("Instruções grandes demais.")
        target=under(root.resolve(),local/"SKILL.md")
        fd,temp=tempfile.mkstemp(prefix=".instructions-",dir=local)
        try:
            with os.fdopen(fd,"wb") as stream: stream.write(raw)
            os.replace(temp,target)
        finally: Path(temp).unlink(missing_ok=True)
        return detail(root,sid)
    if action=="upload": return _upload(root,sid,data)
    if action=="index": return knowledge.rebuild(root,sid)
    if action=="context_export": return export_context(root,sid)
    if action=="material_report": return knowledge.material_report(root,sid)
    if action=="sections": return knowledge.sections(root,sid,data.get("offset",0))
    if action=="section_fragments": return knowledge.section_fragments(root,sid,_text(data.get("source"),4096),data.get("section",""),data.get("offset",0))
    if action=="reference_get": return references.read(root,sid,_text(data.get("source"),4096))
    if action=="reference_save": return references.save(root,sid,_text(data.get("source"),4096),data)
    if action=="qa_generate": return qa.generate(Orchestrator(root),root,sid,data)
    if action=="qa_accept": qa.accept(root,sid,data); return detail(root,sid)
    if action=="preprocessing_settings":
        pipeline.configure(root,sid,data.get("engine"))
        return detail(root,sid)
    if action=="ocr_settings":
        if type(data.get("enabled")) is not bool: raise ValueError("Estado OCR inválido.")
        language=data.get("language","por+eng")
        if language not in ("por+eng","por","eng"): raise ValueError("Idioma OCR inválido.")
        local=folder(root,sid)
        target=under(root.resolve(),local/"ocr.toml")
        fd,tmp=tempfile.mkstemp(prefix=".ocr-",dir=local)
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as out:
                out.write(f'enabled = {str(data["enabled"]).lower()}\nlanguage = "{language}"\ndpi = 200\n')
            os.replace(tmp,target)
        finally: Path(tmp).unlink(missing_ok=True)
        return detail(root,sid)
    if action=="memory":
        if type(data.get("enabled")) is not bool: raise ValueError("Estado de memória inválido.")
        return memory.set_enabled(root,sid,data["enabled"])
    if action=="example_proposals": return {"proposals":dataset.proposals(root,sid)}
    if action=="example_accept": dataset.accept_proposal(root,sid,data); return detail(root,sid)
    if action=="example_add": dataset._change_example(root,sid,data); return detail(root,sid)
    if action=="example_remove": dataset._change_example(root,sid,data,True); return detail(root,sid)
    if action=="dataset_export": return dataset._export_dataset(root,sid)
    if action=="test":
        app=Orchestrator(root)
        prompt=_text(data.get("prompt"),32768)
        model=_text(data.get("model"),80)
        if data.get("mode")=="rag":
            # Skill explicitly selected. No other knowledge base is queried.
            return asdict(rag.answer(app,prompt,model,sid,root))
        if data.get("mode")=="instructions":
            return {"answer":app.ask(prompt,model,sid),"status":"generated","sources":[]}
        raise ValueError("Modo de teste inválido.")
    raise ValueError("Operação desconhecida.")

def make_server(root,port=0):
    root=root.resolve()
    assets=under(root,root/"skills"/"interface")
    token=secrets.token_urlsafe(32)
    lock=threading.Lock()
    progress_lock=threading.Lock()
    progress={}
    drafts={}
    staging=None
    def begin_draft():
        nonlocal staging
        if len(drafts)>=8:
            raise ValueError("Muitas prévias abertas. Cancele uma ou reinicie o Studio.")
        if staging is None:
            parent=under(root,root/"data")
            parent.mkdir(parents=True,exist_ok=True)
            staging=tempfile.TemporaryDirectory(prefix=".preview-",dir=parent)
        draft=secrets.token_urlsafe(24)
        directory=Path(staging.name)/draft
        directory.mkdir()
        drafts[draft]=directory
        return {"draft":draft}
    def draft_path(draft):
        if not isinstance(draft,str) or draft not in drafts:
            raise ValueError("Prévia inexistente ou expirada.")
        return drafts[draft]
    def draft_documents(draft):
        return sorted((p for p in draft_path(draft).iterdir() if not p.name.startswith(".")),key=lambda p:p.name.casefold())
    def discard_draft(draft):
        import shutil
        directory=draft_path(draft)
        shutil.rmtree(directory)
        del drafts[draft]
        return {"discarded":True}
    class Handler(BaseHTTPRequestHandler):
        protocol_version="HTTP/1.0"
        def setup(self):
            super().setup()
            self.connection.settimeout(30)
        def log_message(self,*args):
            pass # Sem logs de conteúdo, URLs ou consultas.
        def _send(self,status,body,mime,*,tool=False):
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            connect = "'none'" if tool else "'self'"
            self.send_header("Content-Security-Policy",f"default-src 'none'; script-src 'self'; style-src 'self'; connect-src {connect}; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            try: self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError): pass
        def _json(self,status,obj):
            self._send(status,json.dumps(obj,ensure_ascii=False).encode("utf-8"),"application/json; charset=utf-8")
        def _host_ok(self):
            return self.headers.get_all("Host")==[f"127.0.0.1:{self.server.server_port}"]
        def do_GET(self):
            if not self._host_ok():
                return self._json(403,{"error":"Host inválido."})
            key=self.path.removeprefix("/")
            tool = key in TOOL_ASSETS
            if key not in ASSETS and not tool:
                return self._json(404,{"error":"Não encontrado."})
            name,mime=(TOOL_ASSETS if tool else ASSETS)[key]
            try:
                raw=under(root,assets/name).read_bytes()
            except (ValueError,OSError):
                return self._json(404,{"error":"Não encontrado."})
            if key=="": raw=raw.replace(b"__STUDIO_TOKEN__",token.encode("ascii"))
            self._send(200,raw,mime,tool=tool)
        def do_POST(self):
            origin=f"http://127.0.0.1:{self.server.server_port}"
            if (not self._host_ok() or self.headers.get_all("Origin")!=[origin]
                or not secrets.compare_digest(self.headers.get("X-Arandu-Token","").encode("utf-8"),token.encode("ascii"))):
                return self._json(403,{"error":"Acesso local não autorizado."})
            if self.headers.get("Transfer-Encoding"):
                return self._json(400,{"error":"Requisição inválida."})
            try:
                lengths=self.headers.get_all("Content-Length")
                if not lengths or len(lengths)!=1: raise ValueError("Tamanho inválido.")
                n=int(lengths[0])
                if self.path in ("/upload","/preview-upload") and self.headers.get("Content-Type")=="application/octet-stream":
                    sid=self.headers.get("X-Arandu-Skill","")
                    name=unquote(self.headers.get("X-Arandu-Name",""),errors="strict")
                    with lock:
                        if self.path=="/preview-upload":
                            directory=draft_path(self.headers.get("X-Arandu-Draft",""))
                            result=_receive_document(root,directory,name,self.rfile,n,[p.name for p in directory.iterdir()])
                        else:
                            result=_upload_stream(root,sid,name,self.rfile,n)
                elif self.path=="/api" and self.headers.get("Content-Type")=="application/json":
                    if not 0<n<=MAX_BODY: raise ValueError("Tamanho inválido.")
                    raw=self.rfile.read(n)
                    if len(raw)!=n: raise ValueError("Corpo incompleto.")
                    data=json.loads(raw)
                    if not isinstance(data,dict): raise ValueError("Requisição inválida.")
                    if data.get("action")=="index_progress":
                        with progress_lock: result=dict(progress)
                    else:
                        with lock:
                            if data.get("action")=="index":
                                sid=_text(data.get("skill"),80)
                                _skill(root,sid)
                                def update(value):
                                    with progress_lock: progress.update(value,skill=sid)
                                try:
                                    result=knowledge.rebuild(root,sid,progress=update)
                                finally:
                                    with progress_lock: progress.clear()
                            elif data.get("action")=="draft_begin":
                                result=begin_draft()
                            elif data.get("action")=="draft_discard":
                                result=discard_draft(data.get("draft"))
                            elif data.get("action")=="draft_analyze":
                                result=profile.suggest(root,draft_documents(data.get("draft")),_text(data.get("model"),80),ocr_enabled=data.get("ocr",True))
                            elif data.get("action")=="create" and data.get("draft") is not None:
                                draft=data["draft"]
                                result=dispatch(root,data,documents=draft_documents(draft))
                                discard_draft(draft)
                            else:
                                result=dispatch(root,data)
                else:
                    raise ValueError("Requisição inválida.")
                self._json(200,result)
            except (ValueError,PermissionError,RuntimeError,OSError,TypeError) as exc:
                self._json(400,{"error":str(exc) or "Operação inválida."})
            except Exception:
                self._json(500,{"error":"Falha interna no Studio."})
    class StudioServer(ThreadingHTTPServer):
        def server_close(self):
            super().server_close()
            with lock:
                if staging is not None: staging.cleanup()
    return StudioServer(("127.0.0.1",port),Handler)

def run(root,port=0,open_browser=True):
    with make_server(root,port) as server:
        url=f"http://127.0.0.1:{server.server_port}/"
        print(f"Arandu Studio: {url}\nCtrl+C para encerrar.",flush=True)
        if open_browser: webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        finally: trainer.manager(root).close()
    return 0
