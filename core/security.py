"""Política mínima obrigatória, não substitui isolamento de processos."""
from .catalog import Skill, Model

def authorize(skill: Skill, model: Model) -> None:
    if skill.permissions:
        raise PermissionError("A v0.0.1 não permite skills com privilégios.")
    if model.kind != "llm" or model.backend not in {"demo", "ollama"}:
        raise ValueError("Modelo sem backend de geração implementado.")
