"""Extração local página a página, sem carregar o arquivo PDF inteiro em RAM."""
from io import BytesIO
from pathlib import Path

MAX_PAGE_STREAM = 8 * 1024 * 1024
MAX_PAGE_TEXT = 8 * 1024 * 1024

def has_image(page):
    """Detecta imagem direta sem decodificar o bitmap."""
    resources=page.get("/Resources")
    if not resources: return False
    objects=resources.get_object().get("/XObject")
    if not objects: return False
    return any(obj.get_object().get("/Subtype")=="/Image" for obj in objects.get_object().values())

def extract_pdf(source, *, image_hints=False):
    """Produz (página física, texto) de um caminho ou bytes (compatibilidade)."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError("Suporte a PDF não instalado. Execute: uv sync --locked") from exc
    try:
        stream = BytesIO(source) if isinstance(source, bytes) else Path(source).open("rb")
        with stream:
            reader = PdfReader(stream, strict=False)
            if reader.is_encrypted:
                raise ValueError("PDF protegido por senha não é suportado.")
            for number, page in enumerate(reader.pages, 1):
                contents = page.get_contents()
                # Checagem após descompressão; não é um sandbox de memória.
                if contents is not None and len(contents.get_data()) > MAX_PAGE_STREAM:
                    raise ValueError(f"Página {number}: conteúdo interno excede a proteção por página.")
                text = (page.extract_text() or "").replace("\x00", "")
                if len(text.encode("utf-8")) > MAX_PAGE_TEXT:
                    raise ValueError(f"Página {number}: texto excede a proteção por página.")
                if image_hints:
                    yield number, text, len(text.strip())<200 and has_image(page)
                else:
                    yield number, text
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("PDF inválido ou falha de extração local.") from exc
