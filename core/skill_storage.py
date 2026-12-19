"""Localização e migração conservadora de recursos pertencentes a uma skill."""
from pathlib import Path
import shutil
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

def paths(root, skill):
    root = root.resolve()
    local = folder(root, skill)
    old = under(root, root/"data"/"knowledge"/skill)
    old_index = under(root, root/"data"/"index"/(skill+".sqlite3"))
    # Compatibilidade: legado continua ativo até migração explícita.
    if local is None or (not under(root,local/"knowledge").exists() and old.exists()):
        return old, old_index
    return under(root, local/"knowledge"), under(root, local/"index"/"knowledge.sqlite3")

def resource_paths(root, skill):
    local = folder(root, skill)
    if local is None:
        raise ValueError("Skill sem manifesto local.")
    current, index = paths(root, skill)
    return {"skill":skill, "folder":str(local), "knowledge":str(current),
            "index":str(index), "memory":str(under(root.resolve(),local/"memory"/"memory.sqlite3")),
            "resources":str(under(root.resolve(),local/"resources")),
            "config":str(under(root.resolve(),local/"config")),
            "legacy_active":current != local/"knowledge"}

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
