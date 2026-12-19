"""Localização e migração conservadora de recursos pertencentes a uma skill."""
from pathlib import Path
import shutil
import tempfile
import sqlite3
from contextlib import closing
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

def _legacy_locations(root, skill, local):
    # A movimentação dos arquivos rastreados não move os dados ignorados pelo Git.
    if skill in ("documents","general") and local == root/"skills"/skill:
        return [local,under(root,root/"skills"/"specialists"/skill)]
    return [local]

def _compact(root,local):
    return under(root,local/".compact").exists()

def _pick(root, candidates):
    for candidate in candidates:
        p=under(root,candidate)
        if p.exists():
            return p
    return None

def paths(root, skill):
    root = root.resolve()
    local = folder(root, skill)
    old = under(root, root/"data"/"knowledge"/skill)
    old_index = under(root, root/"data"/"index"/(skill+".sqlite3"))
    if local is None:
        return old,old_index
    canonical=under(root,local/"knowledge")
    state=under(root,local/"state"/"knowledge.sqlite3")
    if _compact(root,local):
        return canonical,state
    locations=_legacy_locations(root,skill,local)
    for location in locations:
        source=under(root,location/"knowledge")
        if source.exists():
            legacy_index=under(root,location/"index"/"knowledge.sqlite3")
            # Reutilizar o índice antigo somente na ausência de um índice novo.
            return source,state if state.exists() or not legacy_index.exists() else legacy_index
    if old.exists():
        return old,old_index
    return canonical,state

def memory_path(root,skill):
    root=root.resolve()
    local=folder(root,skill)
    if local is None:
        return None
    target=under(root,local/"state"/"memory.sqlite3")
    if target.exists() or _compact(root,local):
        return target
    return _pick(root,[p/"memory"/"memory.sqlite3" for p in _legacy_locations(root,skill,local)]) or target

def ocr_path(root,skill):
    root=root.resolve()
    local=folder(root,skill) if skill else None
    if local:
        target=under(root,local/"ocr.toml")
        if target.exists():
            return target
        if not _compact(root,local):
            legacy=_pick(root,[p/"config"/"ocr.toml" for p in _legacy_locations(root,skill,local)])
            if legacy:
                return legacy
    return under(root,root/"config"/"ocr.toml")

def resource_paths(root, skill):
    root=root.resolve()
    local = folder(root, skill)
    if local is None:
        raise ValueError("Skill sem manifesto local.")
    current, index = paths(root, skill)
    return {"skill":skill, "folder":str(local), "knowledge":str(current),
            "index":str(index), "memory":str(memory_path(root,skill)),
            "state":str(under(root,local/"state")),
            "resources":str(under(root,local/"resources")),
            "config":str(local), "ocr_config":str(ocr_path(root,skill)),
            "legacy_active": current != local/"knowledge" or index.parent != local/"state"
                or memory_path(root,skill).parent != local/"state"
                or ocr_path(root,skill) not in (local/"ocr.toml",root/"config"/"ocr.toml")}

def _copy_tree(source,target):
    for p in source.rglob("*"):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise ValueError("Migração não aceita links simbólicos ou arquivos especiais.")
    with tempfile.TemporaryDirectory(prefix=".migration-",dir=target.parent) as temporary:
        staged = Path(temporary)/target.name
        shutil.copytree(source,staged)
        if target.exists():
            raise ValueError("Destino criado durante a migração.")
        staged.rename(target)

def compact(root,skill):
    """Consolidar recursos sem excluir originais; índices serão recriados."""
    root=root.resolve()
    local=folder(root,skill)
    if local is None:
        raise ValueError("Skill inexistente.")
    if _compact(root,local):
        return {"skill":skill,"already_compact":True,"legacy_preserved":True}
    source,index=paths(root,skill)
    old_memory=memory_path(root,skill)
    ocr=ocr_path(root,skill)
    target=under(root,local/"knowledge")
    state=under(root,local/"state")
    new_memory=under(root,state/"memory.sqlite3")
    new_ocr=under(root,local/"ocr.toml")
    copied=[]
    if source!=target and source.exists() and not target.exists():
        _copy_tree(source,target)
        copied.append("knowledge")
    state.mkdir(exist_ok=True)
    if old_memory!=new_memory and old_memory.exists() and not new_memory.exists():
        # Backup SQLite consistente, sem mover nem copiar diretamente um banco em uso.
        with tempfile.TemporaryDirectory(prefix=".migration-",dir=state) as temp:
            staged=Path(temp)/"memory.sqlite3"
            try:
                with closing(sqlite3.connect(old_memory.as_uri()+"?mode=ro",uri=True)) as original, closing(sqlite3.connect(staged)) as backup:
                    original.backup(backup)
            except sqlite3.Error as exc:
                raise RuntimeError("Falha ao preservar a memória antiga.") from exc
            if new_memory.exists():
                raise ValueError("Memória de destino já existe.")
            staged.rename(new_memory)
        copied.append("memory")
    # Manter padrão global compartilhado se não havia configuração privada.
    if ocr!=new_ocr and ocr != root/"config"/"ocr.toml" and ocr.exists() and not new_ocr.exists():
        with new_ocr.open("xb") as out:
            out.write(ocr.read_bytes())
        copied.append("ocr")
    for location in _legacy_locations(root,skill,local)[1:]:
        previous=under(root,location/"resources")
        destination=under(root,local/"resources")
        if previous.is_dir() and not destination.exists():
            _copy_tree(previous,destination)
            copied.append("resources")
    if any(under(root,p/".disabled").exists() for p in _legacy_locations(root,skill,local)[1:]):
        under(root,local/".disabled").touch(exist_ok=True)
    under(root,local/".compact").touch(exist_ok=True)
    return {"skill":skill,"copied":copied,"legacy_preserved":True,
            "reindex_required":index.parent!=state,"folder":str(local)}

def migrate(root, skill):
    root = root.resolve()
    local = folder(root, skill)
    if local is None:
        raise ValueError("Skill inexistente.")
    source = under(root, root/"data"/"knowledge"/skill)
    target = under(root, local/"knowledge")
    if target.exists():
        raise ValueError("Destino já existe; não será sobrescrito. Compare as pastas manualmente.")
    if not source.is_dir():
        raise ValueError("Acervo legado inexistente.")
    for p in source.rglob("*"):
        if p.is_symlink() or not (p.is_file() or p.is_dir()):
            raise ValueError("Migração não aceita links simbólicos ou arquivos especiais.")
    with tempfile.TemporaryDirectory(prefix=".migration-",dir=local) as temporary:
        staged = Path(temporary)/"knowledge"
        shutil.copytree(source,staged)
        if target.exists():
            raise ValueError("Destino criado durante a migração.")
        staged.rename(target)
    # Índices são derivados; não copiar nem apagar. Recriação sob demanda.
    return {"skill":skill,"source":str(source),"destination":str(target),
            "legacy_preserved":True,"reindex_required":True}
