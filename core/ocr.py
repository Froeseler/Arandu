"""OCR local de páginas sem camada textual. Nenhuma chamada de rede."""
from dataclasses import dataclass
from contextlib import closing
from io import BytesIO
import math
import re
import shutil
import subprocess
import tomllib

MAX_OCR_PAGES = 100
MAX_PIXELS = 20_000_000

@dataclass(frozen=True)
class OCRSettings:
    enabled: bool = False
    language: str = "por+eng"
    dpi: int = 200

def settings(root, skill=None):
    from .skill_storage import folder, under
    local = folder(root, skill) if skill else None
    specific = under(root.resolve(), local/"config"/"ocr.toml") if local else None
    path = specific if specific and specific.exists() else root / "config" / "ocr.toml"
    if not path.exists():
        return OCRSettings()
    with path.open("rb") as stream:
        data = tomllib.load(stream)
    enabled, language, dpi = data.get("enabled", False), data.get("language", "por+eng"), data.get("dpi", 200)
    if (type(enabled) is not bool or not isinstance(language, str)
            or not re.fullmatch(r"[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*", language)
            or type(dpi) is not int or not 100 <= dpi <= 300):
        raise ValueError("Configuração OCR inválida: idioma e DPI entre 100 e 300.")
    return OCRSettings(enabled, language, dpi)

def engine(config):
    path = shutil.which("tesseract")
    if not path:
        raise RuntimeError("OCR ativado: instale Tesseract e adicione-o ao PATH.")
    try:
        result = subprocess.run([path, "--list-langs"], capture_output=True, text=True, timeout=10, check=True)
    except (subprocess.SubprocessError, OSError) as exc:
        raise RuntimeError("Não foi possível verificar os idiomas do Tesseract.") from exc
    missing = set(config.language.split("+")) - set(result.stdout.splitlines())
    if missing:
        raise RuntimeError("Instale os idiomas OCR: " + ", ".join(sorted(missing)))
    return path

def recognize(raw, number, config, executable):
    try:
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(raw) as document:
            with closing(document[number - 1]) as page:
                width, height = page.get_size()
                scale = config.dpi / 72
                if not (0 < width and 0 < height and math.ceil(width*scale)*math.ceil(height*scale) <= MAX_PIXELS):
                    raise ValueError("Página OCR excede o limite de 20 milhões de pixels.")
                bitmap = page.render(scale=scale)
                try:
                    buffer = BytesIO()
                    bitmap.to_pil().save(buffer, format="PNG")
                finally:
                    bitmap.close()
        result = subprocess.run(
            [executable, "stdin", "stdout", "-l", config.language, "--dpi", str(config.dpi), "--psm", "3"],
            input=buffer.getvalue(), capture_output=True, timeout=60, check=True)
        return result.stdout.decode("utf-8").replace("\x00", "")
    except ImportError as exc:
        raise RuntimeError("Dependências OCR ausentes; execute uv sync --locked.") from exc
    except (subprocess.SubprocessError, OSError) as exc:
        raise RuntimeError(f"OCR falhou na página {number} (incluindo possível timeout).") from exc
