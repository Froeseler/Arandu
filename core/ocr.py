"""OCR local de páginas sem camada textual. Nenhuma chamada de rede."""
from dataclasses import dataclass
from contextlib import closing, nullcontext
from io import BytesIO
import math
import re
import shutil
import subprocess
import tomllib

MAX_PIXELS = 20_000_000

@dataclass(frozen=True)
class OCRSettings:
    enabled: bool = False
    language: str = "por+eng"
    dpi: int = 200

def settings(root, skill=None):
    from .skill_storage import ocr_path
    path = ocr_path(root,skill)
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

def open_document(source):
    import pypdfium2 as pdfium
    return pdfium.PdfDocument(str(source) if not isinstance(source, bytes) else source)

def recognize(raw, number, config, executable):
    try:
        import pypdfium2 as pdfium
        with (nullcontext(raw) if isinstance(raw,pdfium.PdfDocument) else open_document(raw)) as document:
            with closing(document[number - 1]) as page:
                width, height = page.get_size()
                scale = config.dpi / 72
                if not (math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0):
                    raise ValueError("Dimensões da página OCR inválidas.")
                # Ajuste adaptativo para páginas grandes mantendo o teto de pixels.
                scale = min(scale, math.sqrt(MAX_PIXELS/(width*height)) * .99)
                if math.ceil(width*scale)*math.ceil(height*scale) > MAX_PIXELS:
                    raise ValueError("Dimensões da página OCR excedem a proteção de pixels.")
                bitmap = page.render(scale=scale)
                try:
                    buffer = BytesIO()
                    bitmap.to_pil().save(buffer, format="PNG")
                finally:
                    bitmap.close()
        result = subprocess.run(
            [executable, "stdin", "stdout", "-l", config.language, "--dpi", str(max(1, round(scale*72))), "--psm", "3"],
            input=buffer.getvalue(), capture_output=True, timeout=60, check=True)
        return result.stdout.decode("utf-8").replace("\x00", "")
    except ImportError as exc:
        raise RuntimeError("Dependências OCR ausentes; execute uv sync --locked.") from exc
    except (subprocess.SubprocessError, OSError) as exc:
        raise RuntimeError(f"OCR falhou na página {number} (incluindo possível timeout).") from exc
