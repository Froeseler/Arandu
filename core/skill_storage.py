"""Localização e migração conservadora de recursos pertencentes a uma skill."""
from pathlib import Path
import tempfile
from .catalog import VALID_ID, _items

def under(root, path):
    root = root.resolve()
    if not path.is_relative_to(root):
        raise ValueError("Caminho fora do projeto")
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Links simbólicos não são aceitos no armazenamento de skills.")
    if not path.resolve().is_relative_to(root):
        raise ValueError("Caminho fora do projeto")
    return path

def folder(root, skill):
    if not VALID_ID.fullmatch(skill):
        raise ValueError("Identificador de skill inválido")
    root = root.resolve()
    catalog = under(root, root/"skills")
    found = [p for item,p in _items(catalog, skills=True) if item["id"] == skill]
    if len(found)>1:
        raise ValueError("Skill duplicada.")
    return under(root, found[0]) if found else None


def _local(root,skill):
    root=root.resolve()
    if not isinstance(skill,str) or not VALID_ID.fullmatch(skill):
        raise ValueError("Identificador inválido.")
    return under(root,root/"skills"/skill)

def paths(root,skill):
    local=_local(root,skill)
    return under(root.resolve(),local/"knowledge"),under(root.resolve(),local/"state"/"knowledge.sqlite3")

def memory_path(root,skill):
    local=folder(root,skill)
    return under(root.resolve(),local/"state"/"memory.sqlite3") if local else None

def ocr_path(root,skill):
    root=root.resolve()
    if skill:
        target=under(root,_local(root,skill)/"ocr.toml")
        if target.exists(): return target
    return under(root,root/"config"/"ocr.toml")

def resource_paths(root,skill):
    local=folder(root,skill)
    if local is None: raise ValueError("Super Skill inexistente.")
    knowledge,index=paths(root,skill)
    return {"skill":skill,"folder":str(local),"knowledge":str(knowledge),"index":str(index),
            "memory":str(memory_path(root,skill)),"state":str(under(root.resolve(),local/"state")),
            "resources":str(under(root.resolve(),local/"resources")),"ocr_config":str(ocr_path(root,skill))}

def _tree_safe(path):
    if path.is_symlink() or not path.is_dir(): raise ValueError("Diretório legado inválido.")
    for p in path.rglob("*"):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise ValueError("Migração não aceita links ou arquivos especiais.")

def migrate_layout(root,*,confirmed=False):
    """Mover categorias históricas para uma estrutura plana; preservar bases antigas em arquivo."""
    import tomllib
    root=root.resolve()
    if not confirmed: raise ValueError("Feche o Studio e confirme a migração com --yes após fazer backup.")
    if (root/"data"/"trainer.lock").exists() or (root/"skills"/"training"/"state"/"trainer.lock").exists(): raise ValueError("Encerre o treinamento antes de migrar.")
    base=under(root,root/"skills")
    old_names={"documents","general","studio"}
    move=[]
    archive=[]
    for group in ("installed","specialists"):
        source=under(root,base/group)
        if not source.exists(): continue
        _tree_safe(source)
        for child in sorted(source.iterdir()):
            if not child.is_dir() or child.name.startswith("."): continue
            if group=="specialists" and child.name in old_names: continue
            manifest=child/"manifest.toml"
            if not manifest.is_file(): continue
            item=tomllib.loads(manifest.read_text(encoding="utf-8"))
            sid=item.get("id")
            if not isinstance(sid,str) or not VALID_ID.fullmatch(sid) or sid!=child.name or sid in ("auto","interface","training","preprocessing","installed","specialists"):
                raise ValueError("Super Skill legada com ID inválido ou reservado: "+child.name)
            target=under(root,base/sid)
            if target.exists(): raise ValueError("Conflito de destino; nenhuma mudança iniciada: "+sid)
            move.append((child,target))
        archive.append(source)
    # Dados de antigas skills internas nunca são mesclados automaticamente.
    for name in sorted(old_names):
        source=under(root,base/name)
        if source.exists() and not (source/".local.json").is_file():
            _tree_safe(source);archive.append(source)
    destinations=[str(b).casefold() for _,b in move]
    if len(set(destinations))!=len(destinations): raise ValueError("Conflito entre categorias legadas.")
    if archive: under(root,root/"data"/"legacy_skills")
    moved=[]
    for source,target in move:
        source.rename(target); moved.append(target.name)
    backup=None
    if archive:
        dest=under(root,root/"data"/"legacy_skills")
        dest.mkdir(parents=True,exist_ok=True)
        backup=Path(tempfile.mkdtemp(prefix="layout-",dir=dest))
        for source in archive:
            source.rename(backup/source.name)
    return {"moved":moved,"archive":str(backup) if backup else None,"legacy_data_preserved":True}
