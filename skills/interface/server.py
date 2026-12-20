"""Studio local, operações explícitas, sem execução de scripts de skills."""
import base64
import binascii
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import webbrowser

from core import __version__, knowledge, memory, rag, skill_manager
from skills.training import trainer, dataset
from core.catalog import load_skills, load_models
from core.orchestrator import Orchestrator
from core.skill_storage import folder, paths, under

MAX_BODY = 45 * 1024 * 1024
ASSETS = {"": ("index.html","text/html; charset=utf-8"),
          "studio.css": ("studio.css","text/css; charset=utf-8"),
          "studio.js": ("studio.js","text/javascript; charset=utf-8")}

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

def _upload(root,sid,data):
    _skill(root,sid)
    filename=_text(data.get("name"),200)
    if "/" in filename or "\\" in filename:
        raise ValueError("Envie somente um nome de arquivo, não um caminho.")
    name="knowledge/"+filename
    limit=skill_manager.validate_document_name(filename)
    try:
        raw=base64.b64decode(data.get("content",""),validate=True)
    except (ValueError,TypeError,binascii.Error) as exc:
        raise ValueError("Arquivo codificado inválido.") from exc
    if not raw or len(raw)>limit:
        raise ValueError("Arquivo vazio ou excede o tamanho permitido.")
    if filename.lower().endswith(".pdf"):
        if not raw.startswith(b"%PDF-"):
            raise ValueError("Arquivo não parece ser PDF.")
    elif "\x00" in raw.decode("utf-8-sig"):
        raise ValueError("Texto binário não permitido.")
    existing=_documents(root,sid)
    if len(existing)>=knowledge.MAX_FILES or sum(x["bytes"] for x in existing)+len(raw)>knowledge.MAX_TOTAL_BYTES:
        raise ValueError("Limite de acervo excedido.")
    if any(x["name"].casefold()==filename.casefold() for x in existing):
        raise ValueError("Arquivo com esse nome já existe.")
    source,_=paths(root,sid)
    source.mkdir(parents=True,exist_ok=True)
    target=under(root.resolve(),source/filename)
    with target.open("xb") as out:
        try:
            out.write(raw)
        except BaseException:
            out.close()
            target.unlink(missing_ok=True)
            raise
    return {"name":filename,"bytes":len(raw)}

def detail(root,sid):
    skill=_skill(root,sid)
    local=folder(root,sid)
    editable=under(root.resolve(),local/".local.json").is_file()
    return {"skill":asdict(skill),"editable":editable,"documents":_documents(root,sid),
            "index":knowledge.index_status(root,sid),"memory":memory.status(root,sid),
            "examples":dataset._examples(root,sid)}

def dispatch(root,data):
    if not isinstance(data,dict):
        raise ValueError("Requisição inválida.")
    action=data.get("action")
    if action=="catalog":
        skills=[{"id":s.id,"title":s.title,"description":s.description} for s in load_skills(root/"skills").values() if not s.permissions]
        models=[{"id":m.id,"name":m.name,"backend":m.backend} for m in load_models(root/"models").values()
                if m.kind=="llm" and m.backend in ("demo","ollama") and not m.name.lower().endswith(("-cloud",":cloud"))]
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
              keywords=[_text(k,100) for k in keys])
    sid=_text(data.get("skill"),80)
    _skill(root,sid)
    if action=="detail": return detail(root,sid)
    if action=="trainer_status": return trainer.manager(root).info(sid)
    if action=="trainer_start":
        if data.get("confirm") is not True: raise ValueError("Confirme o treinamento local.")
        return trainer.manager(root).start(sid,data)
    if action=="trainer_cancel": return trainer.manager(root).cancel(sid)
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
    if action=="memory":
        if type(data.get("enabled")) is not bool: raise ValueError("Estado de memória inválido.")
        return memory.set_enabled(root,sid,data["enabled"])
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
    class Handler(BaseHTTPRequestHandler):
        protocol_version="HTTP/1.0"
        def setup(self):
            super().setup()
            self.connection.settimeout(30)
        def log_message(self,*args):
            pass # Sem logs de conteúdo, URLs ou consultas.
        def _send(self,status,body,mime):
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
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
            if key not in ASSETS:
                return self._json(404,{"error":"Não encontrado."})
            name,mime=ASSETS[key]
            raw=under(root,assets/name).read_bytes()
            if key=="": raw=raw.replace(b"__STUDIO_TOKEN__",token.encode("ascii"))
            self._send(200,raw,mime)
        def do_POST(self):
            origin=f"http://127.0.0.1:{self.server.server_port}"
            if (not self._host_ok() or self.headers.get_all("Origin")!=[origin]
                or not secrets.compare_digest(self.headers.get("X-Arandu-Token","").encode("utf-8"),token.encode("ascii"))):
                return self._json(403,{"error":"Acesso local não autorizado."})
            if self.path!="/api" or self.headers.get("Content-Type")!="application/json" or self.headers.get("Transfer-Encoding"):
                return self._json(400,{"error":"Requisição inválida."})
            try:
                lengths=self.headers.get_all("Content-Length")
                if not lengths or len(lengths)!=1: raise ValueError("Tamanho inválido.")
                n=int(lengths[0])
                if not 0<n<=MAX_BODY: raise ValueError("Tamanho inválido.")
                raw=self.rfile.read(n)
                if len(raw)!=n: raise ValueError("Corpo incompleto.")
                data=json.loads(raw)
                with lock:
                    result=dispatch(root,data)
                self._json(200,result)
            except (ValueError,PermissionError,RuntimeError,OSError,TypeError) as exc:
                self._json(400,{"error":str(exc) or "Operação inválida."})
            except Exception:
                self._json(500,{"error":"Falha interna no Studio."})
    return ThreadingHTTPServer(("127.0.0.1",port),Handler)

def run(root,port=0,open_browser=True):
    with make_server(root,port) as server:
        url=f"http://127.0.0.1:{server.server_port}/"
        print(f"Arandu Studio: {url}\nCtrl+C para encerrar.",flush=True)
        if open_browser: webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        finally: trainer.manager(root).close()
    return 0
