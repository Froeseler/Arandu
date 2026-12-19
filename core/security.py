"""Política mínima obrigatória, não substitui isolamento de processos."""
from .catalog import Skill, Model

def authorize(skill: Skill, model: Model) -> None:
    if skill.permissions:
        raise PermissionError("A v0.0.7 não permite skills com privilégios.")
    if model.kind != "llm" or model.backend not in {"demo", "ollama"}:
        raise ValueError("Modelo sem backend de geração implementado.")
    if model.backend == "ollama" and model.name.lower().endswith(("-cloud", ":cloud")):
        raise PermissionError("Modelos explicitamente identificados como nuvem estão bloqueados.")
