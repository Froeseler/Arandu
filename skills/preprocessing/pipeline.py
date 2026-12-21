"""Configuração por especialista e interface do conversor estrutural local."""
from dataclasses import dataclass, asdict
from itertools import islice
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib

from core.skill_storage import under

BATCH_PAGES = 16
MAX_PAGE_BYTES = 8 * 1024 * 1024
REVISION = 1

@dataclass(frozen=True)
class Settings:
    engine: str = "native"

def _path(root, skill):
    root = root.resolve()
    from core.catalog import VALID_ID
    if not VALID_ID.fullmatch(skill):
        raise ValueError("Identificador inválido.")
    return under(root, root/"skills"/skill/"preprocessing.toml")

def settings(root, skill):
    path = _path(root, skill)
    if not path.exists():
        return Settings()
    with path.open("rb") as stream:
        data = tomllib.load(stream)
    engine = data.get("engine", "native")
    if engine not in ("native", "docling"):
        raise ValueError("Motor de pré-processamento inválido.")
    return Settings(engine)

def fingerprint(root, skill):
    return {"revision": REVISION, **asdict(settings(root, skill))}

def configure(root, skill, engine):
    if engine not in ("native", "docling"):
        raise ValueError("Motor de pré-processamento inválido.")
    path = _path(root, skill)
    fd, temp = tempfile.mkstemp(prefix=".preprocessing-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(f'engine = "{engine}"\n')
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)
    return settings(root, skill)

def _environment(root):
    base = root.resolve()/"skills"/"preprocessing"
    # Ambiente e modelos instalados explicitamente pelo operador; sem caminhos vindos do documento.
    python = base/".venv"/("Scripts/python.exe" if os.name == "nt" else "bin/python")
    artifacts = base/"models"
    if not python.is_file() or not artifacts.is_dir() or not any(artifacts.iterdir()):
        raise RuntimeError("Docling não preparado. Instale o ambiente e os modelos locais conforme README ou selecione o modo leve.")
    return python, artifacts

def _convert(root, source, start, end):
    python, artifacts = _environment(root)
    worker = Path(__file__).with_name("worker.py").resolve()
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               HF_DATASETS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
               DO_NOT_TRACK="1", PYTHONUTF8="1")
    with tempfile.TemporaryDirectory(prefix="arandu-layout-") as tmp:
        output = Path(tmp)/"pages.json"
        try:
            subprocess.run([str(python), "-I", str(worker), str(source), str(artifacts),
                            str(start), str(end), str(output)], env=env, cwd=tmp,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=900, check=True)
            if output.stat().st_size > (end-start+1)*MAX_PAGE_BYTES*6 + 4096:
                raise ValueError("Saída estrutural excedeu a proteção por lote.")
            data = json.loads(output.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or set(data) != {str(i) for i in range(start,end+1)}:
                raise ValueError("Referências físicas inválidas na saída Docling.")
            if any(not isinstance(v,str) or "\x00" in v or len(v.encode("utf-8"))>MAX_PAGE_BYTES for v in data.values()):
                raise ValueError("Texto estrutural inválido ou excessivo.")
            return data
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Docling falhou nas páginas {start}–{end}. Verifique ambiente/modelos locais ou use o modo leve.") from exc

def layout_pages(root, source, pages):
    """Lotes limitados; preserva a página original e mantém o texto nativo para OCR/fallback."""
    iterator = iter(pages)
    while batch := list(islice(iterator, BATCH_PAGES)):
        structured = _convert(root, source, batch[0][0], batch[-1][0])
        for record in batch:
            page, native = record[:2]
            mixed = len(record)==3 and record[2]
            text = structured[str(page)]
            # Não suprima texto nativo caso o conversor não encontre elementos.
            yield page, native, mixed, text
