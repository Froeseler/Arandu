"""Coordenação de geração local."""
from pathlib import Path
from .catalog import load_models, load_skills
from .runtime import Demo, Ollama
from .security import authorize

class Orchestrator:
    def __init__(self, root: Path, backends=None):
        self.models = load_models(root / "models")
        self.skills = load_skills(root / "skills")
        self.backends = {"demo": Demo(), "ollama": Ollama()} if backends is None else backends

    def ask(self, prompt: str, model_id: str, skill_id: str) -> str:
        if not prompt.strip() or len(prompt) > 32768:
            raise ValueError("Informe uma pergunta de até 32768 caracteres.")
        if model_id not in self.models or skill_id not in self.skills:
            raise ValueError("Modelo ou skill inexistente. Consulte o catálogo.")
        model, skill = self.models[model_id], self.skills[skill_id]
        authorize(skill, model)
        if model.backend not in self.backends:
            raise ValueError("Backend indisponível")
        return self.backends[model.backend].generate(model.name, skill.instructions, prompt)
