"""Cria a estrutura de diretórios e arquivos, sem sobrescrever arquivos."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIRECTORIES = (
    "core", "models/llama", "models/laya", "models/qwen", "models/bge-m3",
    "models/demo", "skills/interfaces", "skills/security",
    "skills/specialists/general", "skills/specialists/documents",
    "skills/knowledge", "skills/training", "skills/compute", "skills/tools",
    "native", "data", "shared", "config", "docs", "tests",
)
FILES = (
    "main.py", "pyproject.toml", "compose.yaml", "Dockerfile",
    "AGENTS.md", "README.md", ".gitignore", ".dockerignore",
    "core/__init__.py", "core/catalog.py", "core/orchestrator.py",
    "core/runtime.py", "core/security.py", "core/routing.py", "core/semantic.py", "tests/test_semantic.py", "core/knowledge.py", "core/pdf_reader.py", "core/terminology.py", "tests/test_terminology.py", "tests/test_pdf_reader.py", "core/rag.py", "tests/test_knowledge.py", "tests/test_index_refresh.py",
    "config/routing.toml", "tests/test_routing.py", "docs/ARCHITECTURE.md",
    "docs/SECURITY.md", "tests/test_core.py", "native/README.md",
    "models/demo/manifest.toml", "models/llama/manifest.toml",
    "models/laya/manifest.toml", "models/qwen/manifest.toml",
    "models/bge-m3/manifest.toml",
    "skills/specialists/general/manifest.toml", "skills/specialists/general/SKILL.md",
    "skills/specialists/documents/manifest.toml", "skills/specialists/documents/SKILL.md",
)
def main():
    for name in DIRECTORIES:
        folder = ROOT / name
        folder.mkdir(parents=True, exist_ok=True)
        if not any(folder.iterdir()):
            (folder / ".gitkeep").touch(exist_ok=True)
    for name in FILES:
        path = ROOT / name
        if not path.exists():
            if name == ".gitignore":
                path.write_text(".venv/\n__pycache__/\n.env\n.env.*\n*.gguf\n*.safetensors\n*.bin\n*.pt\n*.pth\n*.ckpt\n*.log\ndata/*\n!data/.gitkeep\nshared/*\n!shared/.gitkeep\n", encoding="utf-8")
            else:
                path.touch(exist_ok=False)
    print(f"Estrutura criada em {ROOT}. Arquivos existentes preservados.")

if __name__ == "__main__":
    main()
