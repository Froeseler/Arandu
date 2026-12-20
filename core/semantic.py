"""Roteamento por similaridade de cosseno, sem persistência de consultas."""
import math
from .catalog import Skill

MAX_SKILLS = 64

def cosine(a, b):
    if len(a) != len(b) or not a:
        raise ValueError("Dimensões de embeddings incompatíveis")
    if not all(type(x) in (int, float) and math.isfinite(x) for x in (*a, *b)):
        raise ValueError("Embedding inválido")
    na, nb = math.hypot(*a), math.hypot(*b)
    if not na or not nb:
        raise ValueError("Embedding de norma zero")
    return max(-1.0, min(1.0, math.fsum((x/na)*(y/nb) for x,y in zip(a,b))))

def semantic_skill(prompt: str, skills: dict[str, Skill], embed,
                   threshold: float, margin: float) -> tuple[Skill, str]:
    general = skills["interface"]
    # Incluir o general como concorrente real; não representar instruções privadas.
    candidates = sorted((s for s in skills.values() if not s.permissions and not s.manual_only and s.description),
                        key=lambda s: s.id)
    if general.permissions or general not in candidates or len(candidates) < 2 or len(candidates) > MAX_SKILLS:
        return general, "semantic_profiles_unavailable"
    profiles = [s.description for s in candidates]
    vectors = embed([prompt, *profiles])
    if not isinstance(vectors, list) or len(vectors) != len(candidates) + 1:
        raise ValueError("Quantidade de embeddings inválida")
    scores = sorted(((cosine(vectors[0], v), s.id, s)
                     for s, v in zip(candidates, vectors[1:])), key=lambda x: (-x[0], x[1]))
    top, _, skill = scores[0]
    if skill.id == "interface":
        return general, "semantic_interface"
    if top < threshold:
        return general, "semantic_low_similarity"
    if top - scores[1][0] < margin:
        return general, "semantic_ambiguous"
    return skill, "semantic_match"
