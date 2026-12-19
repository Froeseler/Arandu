"""Pacotes locais declarativos. Nenhuma instalação de código ou dependência."""
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import tomllib
import unicodedata
import zipfile
import zlib

from .catalog import VALID_ID, load_skills
from . import identity
from .skill_storage import folder, under, paths, _legacy_locations

FORMAT = 1
MAX_PACKAGE = 140 * 1024 * 1024
MAX_TOTAL = 128 * 1024 * 1024
MAX_FILES = 204
MAX_TEXT = 2 * 1024 * 1024
MAX_PDF = 32 * 1024 * 1024
MAX_META = 128 * 1024
FIXED = {"manifest.toml", "SKILL.md", "config/ocr.example.toml"}
VERSION = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
RESERVED = {"con","prn","aux","nul","conin$","conout$","clock$",*(f"com{i}" for i in "¹²³"),*(f"lpt{i}" for i in "¹²³"),*(f"com{i}" for i in range(1,10)),*(f"lpt{i}" for i in range(1,10))}
MANIFEST_FIELDS = {"schema_version","id","title","permissions","keywords","description","manual_only"}

def _sha(data):
    return hashlib.sha256(data).hexdigest()

def _name(name):
    if not isinstance(name,str) or len(name)>240 or "\\" in name or unicodedata.normalize("NFC",name)!=name:
        raise ValueError("Nome de arquivo inválido no pacote.")
    parts=name.split("/")
    if any(not p or p.startswith(".") or p.endswith((" ",".")) or p!=p.strip() or
           p.split(".")[0].casefold() in RESERVED or any(unicodedata.category(c) in ("Cc","Cf") or c in '<>:"|?*' for c in p)
           for p in parts):
        raise ValueError("Caminho inseguro no pacote.")
    if name in FIXED or name=="package.json":
        return
    if len(parts)>=2 and parts[0]=="knowledge" and PurePosixPath(name).suffix.lower() in (".txt",".md",".pdf"):
        return
    raise ValueError("Arquivo não permitido no pacote: "+name)

def _limit(name):
    if name=="package.json": return MAX_META
    if name in FIXED: return 65536
    return MAX_PDF if name.lower().endswith(".pdf") else MAX_TEXT

def _manifest(payload):
    if not {"manifest.toml","SKILL.md"}<=payload.keys():
        raise ValueError("Pacote sem manifesto ou instruções.")
    item=tomllib.loads(payload["manifest.toml"].decode("utf-8"))
    if (set(item)-MANIFEST_FIELDS or type(item.get("schema_version")) is not int or item["schema_version"]!=1
            or not isinstance(item.get("id"),str) or not VALID_ID.fullmatch(item["id"])
            or len(item["id"])>80 or item["id"].casefold() in RESERVED or item["id"] in ("auto",)
            or not isinstance(item.get("title"),str) or not item["title"].strip()
            or item.get("permissions",[])!=[]
            or type(item.get("manual_only",False)) is not bool or (item["id"]=="general" and item.get("manual_only",False))):
        raise ValueError("Manifesto incompatível ou com permissões não autorizadas.")
    keys=item.get("keywords",[])
    if not isinstance(keys,list) or any(not isinstance(k,str) or not k.strip() for k in keys):
        raise ValueError("Palavras-chave inválidas.")
    description=item.get("description","")
    if not isinstance(description,str) or len(description)>4096:
        raise ValueError("Descrição inválida.")
    if not payload["SKILL.md"].decode("utf-8").strip():
        raise ValueError("SKILL.md vazio.")
    for name,data in payload.items():
        if name.startswith("knowledge/") and name.lower().endswith((".txt",".md")):
            if "\x00" in data.decode("utf-8-sig"):
                raise ValueError("Documento de texto inválido.")
    return item

def _metadata(payload,version):
    if not isinstance(version,str) or not VERSION.fullmatch(version):
        raise ValueError("Versão deve ter formato MAJOR.MINOR.PATCH.")
    item=_manifest(payload)
    return {"format":FORMAT,"skill_id":item["id"],"version":version,
            "files":[{"path":p,"size":len(d),"sha256":_sha(d)} for p,d in sorted(payload.items())]}

def _check_names(names):
    if len(names)>MAX_FILES or len(set(n.casefold() for n in names))!=len(names):
        raise ValueError("Arquivos duplicados ou limite excedido.")
    for name in names: _name(name)
    # Impede colisões arquivo/diretório e colisões de caixa em diretórios no Windows.
    all_paths={}
    for name in names:
        parts=name.split("/")
        for i in range(1,len(parts)+1):
            p="/".join(parts[:i])
            key=p.casefold()
            value=(p,i==len(parts))
            if key in all_paths and all_paths[key]!=value:
                raise ValueError("Caminhos conflitantes no pacote.")
            all_paths[key]=value

def _unique_pairs(pairs):
    obj={}
    for key,value in pairs:
        if key in obj:
            raise ValueError("Metadados JSON contêm chaves duplicadas.")
        obj[key]=value
    return obj

def _read(path,expected=None):
    try:
        with Path(path).open("rb") as stream:
            raw=stream.read(MAX_PACKAGE+1)
        if len(raw)>MAX_PACKAGE:
            raise ValueError("Pacote excede limite de tamanho.")
        digest=_sha(raw)
        if expected is not None and (not re.fullmatch(r"[0-9a-fA-F]{64}",expected) or expected.lower()!=digest):
            raise ValueError("SHA-256 do pacote não corresponde.")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos=archive.infolist()
            _check_names([i.filename for i in infos])
            if sum(i.file_size for i in infos)>MAX_TOTAL+MAX_META:
                raise ValueError("Conteúdo descompactado excede limite.")
            contents={}
            for info in infos:
                name=info.filename
                mode=stat.S_IFMT(info.external_attr>>16)
                if (info.is_dir() or info.orig_filename!=name or mode not in (0,stat.S_IFREG)
                        or info.flag_bits&1 or info.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)
                        or not 0<=info.file_size<=_limit(name)):
                    raise ValueError("Entrada ZIP inválida: "+name)
                with archive.open(info) as handle:
                    data=handle.read(_limit(name)+1)
                if len(data)!=info.file_size:
                    raise ValueError("Tamanho de arquivo não corresponde.")
                contents[name]=data
        if "package.json" not in contents:
            raise ValueError("Pacote sem metadados.")
        meta=json.loads(contents.pop("package.json"),object_pairs_hook=_unique_pairs)
        if not isinstance(meta,dict) or type(meta.get("format")) is not int or meta["format"] not in (FORMAT,2):
            raise ValueError("Formato de pacote incompatível.")
        computed=_metadata(contents,meta.get("version"))
        if meta["format"]==2:
            computed={**computed,"format":2}
            actual={k:v for k,v in meta.items() if k not in ("signer","signature")}
        else:
            actual=meta
        # Comparação serializada distingue bool/int/float no inventário.
        if json.dumps(computed,sort_keys=True)!=json.dumps(actual,sort_keys=True):
            raise ValueError("Inventário ou SHA-256 de arquivo inválido.")
        if meta["format"]==2:
            identity.verify(meta)
        return contents,meta,digest
    except (zipfile.BadZipFile,NotImplementedError,UnicodeError,TypeError,KeyError,zlib.error) as exc:
        raise ValueError("Pacote inválido.") from exc

def inspect(path,expected=None,*,root=None):
    payload,meta,digest=_read(path,expected)
    item=_manifest(payload)
    return {**meta,"sha256":digest,"title":item["title"],"permissions":[],
            **identity.package_status(root,meta),"instructions":payload["SKILL.md"].decode("utf-8"),
            "includes_knowledge":any(p.startswith("knowledge/") for p in payload)}

def export(root,skill,destination,version="0.1.0",include_knowledge=False,*,sign_password=None):
    local=folder(root,skill)
    if local is None:
        raise ValueError("Skill inexistente.")
    actual=load_skills(root/"skills",include_disabled=True)[skill]
    if actual.permissions:
        raise PermissionError("Skill com privilégios não pode ser exportada.")
    dest=Path(destination).resolve()
    if dest.suffix.lower()!=".arandu":
        raise ValueError("Use extensão .arandu.")
    if dest.exists():
        raise ValueError("O pacote de destino já existe.")
    # Só arquivos explicitamente permitidos; memória, índices, config ativa e adapters nunca entram.
    sources={name:under(root.resolve(),local/name) for name in FIXED if (local/name).exists()}
    example=under(root.resolve(),local/"ocr.example.toml")
    if example.exists():
        sources["config/ocr.example.toml"]=example
    if include_knowledge:
        source,_=paths(root,skill)
        if source.is_dir():
            for p in source.rglob("*"):
                rel=p.relative_to(source)
                if any(part.startswith(".") for part in rel.parts): continue
                if p.is_symlink(): raise ValueError("Acervo contém link simbólico.")
                if p.is_file() and p.suffix.lower() in (".txt",".md",".pdf"):
                    sources["knowledge/"+rel.as_posix()]=under(root.resolve(),p)
    _check_names([*sources,"package.json"])
    payload={}
    total=0
    for name,p in sources.items():
        with p.open("rb") as file:
            data=file.read(_limit(name)+1)
        total+=len(data)
        if len(data)>_limit(name) or total>MAX_TOTAL:
            raise ValueError("Limite de tamanho do pacote excedido.")
        payload[name]=data
    meta=_metadata(payload,version)
    if sign_password is not None:
        meta=identity.sign(root,meta,sign_password)
    if not dest.parent.is_dir():
        raise ValueError("Diretório de destino não existe.")
    fd,temp=tempfile.mkstemp(prefix=".arandu-export-",dir=dest.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temp,"w",compression=zipfile.ZIP_DEFLATED) as archive:
            for name,data in sorted(payload.items()): archive.writestr(name,data)
            archive.writestr("package.json",json.dumps(meta,ensure_ascii=False,sort_keys=True))
        _read(temp)
        # Criar sem sobrescrever, inclusive se o destino surgiu durante a exportação.
        with dest.open("xb") as out:
            try:
                with open(temp,"rb") as source:
                    import shutil
                    shutil.copyfileobj(source,out)
            except BaseException:
                out.close()
                dest.unlink(missing_ok=True)
                raise
        return {"path":str(dest),"version":version,"sha256":_sha(dest.read_bytes()),
                "files":len(payload),"includes_knowledge":include_knowledge,
                "signed":meta["format"]==2,**({"signer_fingerprint":meta["signer"]["fingerprint"]} if meta["format"]==2 else {})}
    finally:
        Path(temp).unlink(missing_ok=True)

def create(root,skill,title,description="",*,instructions=None,keywords=None):
    """Criar uma skill declarativa local, com ID único e diretório próprio."""
    item={"schema_version":1,"id":skill,"title":title,"permissions":[],"description":description}
    if keywords is not None:
        item["keywords"]=keywords
    if instructions is None:
        instructions="Responda de acordo com os documentos autorizados desta skill. Indique incerteza quando faltar evidência.\n"
    if not isinstance(instructions,str) or not instructions.strip() or len(instructions.encode("utf-8"))>65536:
        raise ValueError("Instruções inválidas ou grandes demais.")
    manifest="\n".join(f"{k} = {json.dumps(v,ensure_ascii=False)}" for k,v in item.items())+"\n"
    payload={"manifest.toml":manifest.encode("utf-8"),"SKILL.md":instructions.encode("utf-8")}
    _manifest(payload)
    if len(payload["manifest.toml"])>65536:
        raise ValueError("Manifesto grande demais.")
    root=root.resolve()
    if folder(root,skill) is not None:
        raise ValueError("ID de skill já existe.")
    parent=under(root,root/"skills"/"installed")
    parent.mkdir(parents=True,exist_ok=True)
    target=under(root,parent/skill)
    if target.exists():
        raise ValueError("Destino já existe.")
    with tempfile.TemporaryDirectory(prefix=".create-",dir=parent) as temp:
        staged=Path(temp)/skill
        staged.mkdir()
        (staged/"knowledge").mkdir()
        for name,data in payload.items():
            (staged/name).write_bytes(data)
        (staged/".local.json").write_text('{"created_locally":true}',encoding="utf-8")
        if folder(root,skill) is not None or target.exists():
            raise ValueError("Destino criado durante a instalação.")
        staged.rename(target)
    return {"skill":skill,"created":True,"path":str(target)}

def install(root,path,*,trusted=False,expected=None,require_signed=False):
    if not trusted:
        raise PermissionError("Inspecione o pacote e confirme com --trust antes de instalar.")
    payload,meta,digest=_read(path,expected)
    verification=identity.package_status(root,meta)
    if verification["signature_status"]=="unsigned":
        if require_signed:
            raise PermissionError("Pacote sem assinatura; esta instalação exige assinatura confiável.")
    elif not verification["trusted_signer"]:
        raise PermissionError("Assinante desconhecido ou revogado; instalação recusada.")
    skill=meta["skill_id"]
    root=root.resolve()
    if folder(root,skill) is not None:
        raise ValueError("ID de skill já existe; instalação não sobrescreve dados.")
    parent=under(root,root/"skills"/"installed")
    parent.mkdir(parents=True,exist_ok=True)
    target=under(root,parent/skill)
    if target.exists():
        raise ValueError("Destino já existe.")
    with tempfile.TemporaryDirectory(prefix=".install-",dir=parent) as temp:
        staged=Path(temp)/skill
        staged.mkdir()
        # Não herdar acervo legado com o mesmo ID.
        (staged/"knowledge").mkdir()
        for name,data in payload.items():
            dest=staged/("ocr.example.toml" if name=="config/ocr.example.toml" else name)
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(data)
        (staged/".package.json").write_text(json.dumps({**meta,"sha256":digest},ensure_ascii=False),encoding="utf-8")
        load_skills(staged)
        if folder(root,skill) is not None or target.exists():
            raise ValueError("Destino criado durante a instalação.")
        staged.rename(target)
    return {"skill":skill,"version":meta["version"],"installed":True,"path":str(target),"sha256":digest,**verification}

def list_local(root):
    skills=load_skills(root/"skills",include_disabled=True)
    active=load_skills(root/"skills")
    return [{"skill":key,"title":s.title,"enabled":key in active,
             "installed":folder(root,key).parent==root.resolve()/"skills"/"installed"}
            for key,s in sorted(skills.items())]

def set_active(root,skill,active):
    local=folder(root,skill)
    if local is None:
        raise ValueError("Skill inexistente.")
    if skill=="general" and not active:
        raise ValueError("A skill general é necessária ao fallback do orquestrador.")
    marker=under(root.resolve(),local/".disabled")
    if active:
        marker.unlink(missing_ok=True)
        for legacy in _legacy_locations(root.resolve(),skill,local)[1:]:
            under(root.resolve(),legacy/".disabled").unlink(missing_ok=True)
    else:
        marker.touch(exist_ok=True)
    return {"skill":skill,"enabled":active}

def uninstall(root,skill,*,confirmed=False):
    if not confirmed:
        raise ValueError("Confirme desinstalação com --yes; os recursos serão arquivados.")
    root=root.resolve()
    local=folder(root,skill)
    if (skill=="general" or local is None or local.parent!=root/"skills"/"installed"
            or not (under(root,local/".package.json").is_file() or under(root,local/".local.json").is_file())):
        raise ValueError("Somente skills locais criadas ou instaladas pelo gerenciador podem ser desinstaladas.")
    archive=under(root,root/"data"/"retired_skills")
    archive.mkdir(parents=True,exist_ok=True)
    dest=Path(tempfile.mkdtemp(prefix=skill+"-",dir=archive))/skill
    local.rename(dest)
    return {"skill":skill,"installed":False,"archive":str(dest),"deleted":False}
