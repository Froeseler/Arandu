"""Catálogos locais: leem dados TOML, nunca importam código de skills."""
from dataclasses import dataclass
from pathlib import Path
import re
import os
import tomllib

VALID_ID = re.compile(r"[a-z0-9][a-z0-9_-]*")

@dataclass(frozen=True)
class Model:
    id: str
    backend: str
    kind: str
    name: str

@dataclass(frozen=True)
class Skill:
    id: str
    title: str
    instructions: str
    permissions: tuple[str, ...]
    keywords: tuple[str, ...] = ()
    description: str = ""
    manual_only: bool = False

def _items(root: Path, *, skills=False):
    root = root.resolve()
    # Dentro de uma skill, recursos são dados, não pontos de instalação.
    manifests = []
    for directory, folders, files in os.walk(root, followlinks=False):
        folders[:] = sorted(f for f in folders if not f.startswith(".") and not (Path(directory)/f).is_symlink())
        if skills and Path(directory)==root/"specialists":
            # Após a compactação, não interpretar dados órfãos das duas skills internas como novas skills.
            folders[:] = [f for f in folders if not (f in ("documents","general")
                and (root/f/"manifest.toml").is_file()
                and not (Path(directory)/f/"manifest.toml").exists())]
        if "manifest.toml" in files:
            manifests.append(Path(directory)/"manifest.toml")
            if skills:
                folders.clear()
    for path in sorted(manifests):
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError("Manifesto fora do catálogo")
        with path.open("rb") as stream:
            item = tomllib.load(stream)
        if type(item.get("schema_version")) is not int or item["schema_version"] != 1:
            raise ValueError(f"Versão de manifesto inválida: {path.name}")
        identifier = item.get("id")
        if not isinstance(identifier, str) or not VALID_ID.fullmatch(identifier):
            raise ValueError("Identificador inválido")
        yield item, path.parent

def _string(item, field):
    value = item.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Campo inválido: {field}")
    return value

def load_models(root: Path):
    models = {}
    for item, _ in _items(root):
        model = Model(item["id"], _string(item, "backend"), _string(item, "kind"), _string(item, "name"))
        if model.id in models:
            raise ValueError(f"Modelo duplicado: {model.id}")
        models[model.id] = model
    return models

def load_skills(root: Path, *, include_disabled=False):
    skills = {}
    disabled = set()
    for item, folder in _items(root, skills=True):
        old_marker=root.resolve()/"specialists"/item["id"]/".disabled"
        if (folder/".disabled").exists() or (item["id"] in ("documents","general")
                and folder==root.resolve()/item["id"] and not (folder/".compact").exists() and old_marker.exists()):
            disabled.add(item["id"])
        permissions = item.get("permissions", [])
        if not isinstance(permissions, list) or not all(isinstance(p, str) for p in permissions):
            raise ValueError("Permissões inválidas")
        keywords = item.get("keywords", [])
        if not isinstance(keywords, list) or not all(isinstance(k, str) and k.strip() for k in keywords):
            raise ValueError("Palavras-chave inválidas")
        description = item.get("description", "")
        if not isinstance(description, str) or len(description) > 4096:
            raise ValueError("Descrição de skill inválida")
        manual_only=item.get("manual_only",False)
        if type(manual_only) is not bool or (item["id"]=="general" and manual_only):
            raise ValueError("Política de roteamento inválida")
        path = folder / "SKILL.md"
        if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
            raise ValueError("Instruções fora da skill")
        if path.stat().st_size > 65536:
            raise ValueError("Skill muito grande")
        skill = Skill(item["id"], _string(item, "title"), path.read_text(encoding="utf-8"), tuple(permissions), tuple(keywords), description.strip(), manual_only)
        if skill.id in skills:
            raise ValueError(f"Skill duplicada: {skill.id}")
        skills[skill.id] = skill
    if not include_disabled:
        skills = {key:value for key,value in skills.items() if key not in disabled}
    return skills
