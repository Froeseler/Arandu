"""Gestão local de Super Skills, sem formatos portáteis ou importação de código."""
import json
import os
from pathlib import Path
import tempfile
import unicodedata
import tomllib
from .catalog import VALID_ID, load_skills
from .skill_storage import folder, under

BASE_SKILLS = {"interface", "training", "preprocessing"}
RESERVED = {"auto","installed","specialists","con","prn","aux","nul","conin$","conout$","clock$",*(f"com{i}" for i in "123456789¹²³"),*(f"lpt{i}" for i in "123456789¹²³")}

def validate_manifest(item):
    identifier=item.get("id")
    if not isinstance(identifier,str) or len(identifier)>80 or not VALID_ID.fullmatch(identifier) or identifier in RESERVED or identifier in BASE_SKILLS:
        raise ValueError("Identificador de Super Skill inválido ou reservado.")
    if not isinstance(item.get("title"),str) or not item["title"].strip() or len(item["title"])>160:
        raise ValueError("Título inválido.")
    description=item.get("description","")
    if not isinstance(description,str) or len(description)>4096:
        raise ValueError("Descrição inválida.")
    keys=item.get("keywords",[])
    if not isinstance(keys,list) or len(keys)>30 or any(not isinstance(k,str) or not k.strip() or len(k)>100 for k in keys):
        raise ValueError("Palavras-chave inválidas.")

def validate_document_name(name):
    if (not isinstance(name,str) or not name or len(name)>200 or unicodedata.normalize("NFC",name)!=name
        or name.startswith(".") or name.endswith((" ",".")) or name!=name.strip()
        or name.split(".")[0].casefold() in RESERVED or any(unicodedata.category(c) in ("Cc","Cf") or c in '<>:"|?*/\\' for c in name)
        or Path(name).suffix.lower() not in (".txt",".md",".pdf")):
        raise ValueError("Nome de documento inválido.")
    from .knowledge import MAX_PDF_BYTES, MAX_FILE_BYTES
    return MAX_PDF_BYTES if name.lower().endswith(".pdf") else MAX_FILE_BYTES

def create(root,skill,title,description="",*,instructions=None,keywords=None, ocr_enabled=True, documents=()):
    """Criar uma skill declarativa local, com ID único e diretório próprio."""
    if type(ocr_enabled) is not bool: raise ValueError("Configuração OCR inválida.")
    item={"schema_version":1,"id":skill,"title":title,"permissions":[],"description":description}
    if keywords is not None:
        item["keywords"]=keywords
    if instructions is None:
        instructions="Responda de acordo com os documentos autorizados desta skill. Indique incerteza quando faltar evidência.\n"
    if not isinstance(instructions,str) or not instructions.strip() or len(instructions.encode("utf-8"))>65536:
        raise ValueError("Instruções inválidas ou grandes demais.")
    manifest="\n".join(f"{k} = {json.dumps(v,ensure_ascii=False)}" for k,v in item.items())+"\n"
    payload={"manifest.toml":manifest.encode("utf-8"),"SKILL.md":instructions.encode("utf-8")}
    validate_manifest(item)
    if len(payload["manifest.toml"])>65536:
        raise ValueError("Manifesto grande demais.")
    root=root.resolve()
    if folder(root,skill) is not None:
        raise ValueError("ID de skill já existe.")
    parent=under(root,root/"skills")
    parent.mkdir(parents=True,exist_ok=True)
    target=under(root,parent/skill)
    if target.exists():
        raise ValueError("Destino já existe.")
    with tempfile.TemporaryDirectory(prefix=".create-",dir=parent) as temp:
        staged=Path(temp)/skill
        staged.mkdir()
        (staged/"knowledge").mkdir()
        for document in documents:
            # Somente arquivos locais já validados pelo upload de prévia.
            validate_document_name(document.name)
            if not document.is_file() or document.is_symlink():
                raise ValueError("Documento de prévia inválido.")
            os.link(document,staged/"knowledge"/document.name)
        for name,data in payload.items():
            (staged/name).write_bytes(data)
        (staged/"ocr.toml").write_text(f'enabled = {str(ocr_enabled).lower()}\nlanguage = "por+eng"\ndpi = 200\n',encoding="utf-8")
        (staged/".local.json").write_text('{"created_locally":true}',encoding="utf-8")
        if folder(root,skill) is not None or target.exists():
            raise ValueError("Destino criado durante a criação.")
        staged.rename(target)
    return {"skill":skill,"created":True,"path":str(target)}


def edit(root,skill,*,title,description,keywords,instructions):
    """Edita somente metadados e instruções da skill local; preserva identidade e recursos."""
    root=root.resolve()
    local=folder(root,skill)
    if local is None or skill in BASE_SKILLS or not under(root,local/".local.json").is_file():
        raise PermissionError("Somente especialistas criados localmente podem ser editados.")
    current=load_skills(root/"skills").get(skill)
    if current is None or current.permissions:
        raise PermissionError("Especialista não autorizado.")
    item_path=under(root,local/"manifest.toml")
    instructions_path=under(root,local/"SKILL.md")
    before=item_path.read_bytes()
    item=tomllib.loads(before.decode("utf-8"))
    item.update(title=title,description=description,keywords=keywords)
    validate_manifest(item)
    if not isinstance(instructions,str) or not instructions.strip() or len(instructions.encode("utf-8"))>65536 or "\x00" in instructions:
        raise ValueError("Instruções inválidas ou grandes demais.")
    # Não converte campos TOML desconhecidos (evita perda silenciosa).
    if any(type(v) not in (int,bool,str,list) or isinstance(v,list) and not all(isinstance(x,str) for x in v) for v in item.values()):
        raise ValueError("Manifesto contém campos não suportados pelo editor.")
    manifest=("\n".join(f"{k} = {json.dumps(v,ensure_ascii=False)}" for k,v in item.items())+"\n").encode("utf-8")
    if len(manifest)>65536: raise ValueError("Manifesto grande demais.")
    # Valida a serialização antes de publicar. Os dados são trocados por arquivos
    # temporários; se a segunda troca falhar, restaura o manifesto anterior.
    tomllib.loads(manifest.decode("utf-8"))
    with tempfile.TemporaryDirectory(prefix=".edit-",dir=local) as tmp:
        tmp=Path(tmp)
        (tmp/"manifest").write_bytes(manifest)
        (tmp/"instructions").write_bytes(instructions.encode("utf-8"))
        (tmp/"previous").write_bytes(before)
        os.replace(tmp/"manifest",item_path)
        try:
            os.replace(tmp/"instructions",instructions_path)
        except OSError:
            os.replace(tmp/"previous",item_path)
            raise
    return {"skill":skill,"edited":True}

def list_local(root):
    all_skills=load_skills(root/"skills",include_disabled=True)
    active=load_skills(root/"skills")
    return [{"skill":key,"title":s.title,"enabled":key in active,"base":key in BASE_SKILLS}
            for key,s in sorted(all_skills.items())]

def agent_catalog(root):
    """Descoberta explícita local, sem instruções, documentos, memória, caminhos ou credenciais."""
    return {"schema_version":1,"scope":"local",
            "skills":[{"id":s.id,"title":s.title,"description":s.description,"keywords":list(s.keywords),
                       "query":{"command":["uv","run","--locked","python","main.py","rag","ask","--skill",s.id,"--stdin"],
                                "input":"question_utf8","output":"json"}}
                      for s in load_skills(root/"skills").values()
                      if not s.permissions and not s.manual_only and s.id not in BASE_SKILLS]}

def set_active(root,skill,active):
    local=folder(root,skill)
    if local is None: raise ValueError("Super Skill inexistente.")
    if skill in BASE_SKILLS and not active:
        raise ValueError("Super Skills base não podem ser desativadas.")
    marker=under(root.resolve(),local/".disabled")
    if active: marker.unlink(missing_ok=True)
    else: marker.touch(exist_ok=True)
    return {"skill":skill,"enabled":active}

def uninstall(root,skill,*,confirmed=False):
    if not confirmed: raise ValueError("Confirme o arquivamento com --yes.")
    root=root.resolve()
    local=folder(root,skill)
    if skill in BASE_SKILLS or local is None: raise ValueError("Super Skill base ou inexistente.")
    archive=under(root,root/"data"/"retired_skills")
    archive.mkdir(parents=True,exist_ok=True)
    dest=Path(tempfile.mkdtemp(prefix=skill+"-",dir=archive))/skill
    local.rename(dest)
    return {"skill":skill,"archive":str(dest),"deleted":False}
