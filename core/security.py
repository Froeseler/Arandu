"""Política mínima obrigatória, não substitui isolamento de processos."""
from .catalog import Skill, Model
from .remote import PROVIDERS

def authorize(skill: Skill, model: Model, *, allow_remote=False) -> None:
    if skill.permissions:
        raise PermissionError("A v0.0.8 não permite skills com privilégios.")
    if model.backend in PROVIDERS:
        if model.kind!="llm" or allow_remote is not True: raise PermissionError("API externa exige autorização explícita para esta consulta.")
        return
    if model.kind != "llm" or model.backend not in {"demo", "ollama"}:
        raise ValueError("Modelo sem backend de geração implementado.")
    if model.backend == "ollama" and model.name.lower().endswith(("-cloud", ":cloud")):
        raise PermissionError("Modelos explicitamente identificados como nuvem estão bloqueados.")
