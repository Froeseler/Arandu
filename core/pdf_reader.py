"""Extração local, página a página, de PDFs com camada textual."""
from io import BytesIO

MAX_PDF_PAGES = 2000
MAX_PAGE_STREAM = 8 * 1024 * 1024
MAX_EXTRACTED_BYTES = 8 * 1024 * 1024

def extract_pdf(raw: bytes):
    """Produz (página física, texto). Não realiza OCR nem executa ações do PDF."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError('Suporte a PDF não instalado. Execute: python -m pip install "pypdf>=6.21.4,<7"') from exc
    try:
        reader = PdfReader(BytesIO(raw), strict=False)
        if reader.is_encrypted:
            raise ValueError("PDF protegido por senha não é suportado.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError("PDF excede o limite de 2000 páginas.")
        total = 0
        for number, page in enumerate(reader.pages, 1):
            contents = page.get_contents()
            # Checagem após descompressão: não é um limite rígido de memória.
            if contents is not None and len(contents.get_data()) > MAX_PAGE_STREAM:
                raise ValueError("Conteúdo interno de página excede o limite de extração.")
            text = page.extract_text() or ""
            text = text.replace("\x00", "")
            total += len(text.encode("utf-8"))
            if total > MAX_EXTRACTED_BYTES:
                raise ValueError("Texto extraído do PDF excede o limite de 8 MiB.")
            yield number, text
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("PDF inválido ou falha de extração local.") from exc
