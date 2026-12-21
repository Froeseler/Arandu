"""Fragmentação conservadora orientada por estrutura, sem reescrever o texto."""
import re

CHUNK_CHARS = 1300
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+\S")
SENTENCE = re.compile(r"(?<=[.!?;])\s+")

def spans(text):
    """Produz (primeira linha, última linha, conteúdo) dentro de uma página.
    Preserva títulos explícitos, parágrafos e linhas de tabela quando possível.
    Linhas enormes são partidas com sobreposição; nada é resumido.
    """
    buffer = []
    length = 0
    first = last = 0
    for number, line in enumerate(text.splitlines(), 1):
        if buffer and (HEADING.match(line) or (not line.strip() and length >= CHUNK_CHARS//2)):
            content = "\n".join(buffer)
            if content.strip():
                yield first, last, content
            buffer, length = [], 0
        offset = 0
        while offset < max(len(line), 1):
            end = min(len(line), offset+CHUNK_CHARS)
            if end < len(line):
                lower = offset+CHUNK_CHARS//2
                # Preferir final de frase, depois espaço, sem remover conteúdo.
                candidates = list(SENTENCE.finditer(line, lower, end))
                boundary = candidates[-1].start() if candidates else line.rfind(" ", lower, end)
                if boundary > offset:
                    end = boundary
            piece = line[offset:end]
            offset = max(len(line),1) if end >= len(line) else max(offset+1,end-120)
            if buffer and length + len(piece) + 1 > CHUNK_CHARS:
                content = "\n".join(buffer)
                if content.strip():
                    yield first,last,content
                buffer,length = [],0
            if not buffer:
                first=number
            buffer.append(piece)
            length += len(piece)+1
            last=number
    if buffer and "\n".join(buffer).strip():
        yield first,last,"\n".join(buffer)
