"""Roteamento local determinístico, sem LLM adicional nem envio de consulta."""
from dataclasses import dataclass
import re
import unicodedata
from .catalog import Model, Skill

@dataclass(frozen=True)
class RoutePlan:
    model_id: str
    skill_id: str
    skill_reason: str
    model_reason: str
    destination: str = "local"
    p2p: str = "disabled"

def tokens(text: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                    if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", plain)

def choose_skill(prompt: str, skills: dict[str, Skill]) -> tuple[Skill, str]:
    words = " " + " ".join(tokens(prompt)) + " "
    scored = []
    for skill in skills.values():
        if skill.id == "general" or skill.permissions or skill.manual_only:
            continue
        score = sum(1 for key in set(skill.keywords)
                    if tokens(key) and " " + " ".join(tokens(key)) + " " in words)
        if score:
            scored.append((score, skill.id, skill))
    if scored:
        scored.sort(key=lambda item: (-item[0], item[1]))
        if len(scored) == 1 or scored[0][0] > scored[1][0]:
            return scored[0][2], "keyword_match"
    if "general" not in skills:
        raise ValueError("Skill geral não encontrada no catálogo.")
    return skills["general"], "general_fallback" if not scored else "ambiguous_fallback"

def choose_model(models: dict[str, Model], installed: set[str],
                 order: tuple[str, ...]) -> Model:
    for model_id in order:
        model = models.get(model_id)
        if (model and model.backend == "ollama" and model.kind == "llm"
                and model.name in installed):
            return model
    raise ValueError("Nenhum modelo de geração configurado está disponível localmente. "
                     "Instale Qwen/Llama ou use --model demo para testar. P2P desativado.")
