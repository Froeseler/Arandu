"""Fragmentação conservadora orientada por estrutura, sem reescrever o texto."""
import re

CHUNK_CHARS = 1300
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+\S")
SENTENCE = re.compile(r"(?<=[.!?;])\s+")

def spans(text):
    """Produz (primeira linha, última linha, conteúdo) dentro de uma página.
    Preserva títulos explícitos e parágrafos quando possível.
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

# Títulos explícitos, não tentar adivinhar o sumário nem renumerar o original.
MARKDOWN = re.compile(r"^\s{0,3}(#{1,6})\s+(\S.*)$")
CHAPTER = re.compile(r"^(?:CAP[IÍ]TULO|T[IÍ]TULO|PARTE|SE[ÇC][ÃA]O)\s+(?:[IVXLCDM]+|\d+)(?:\s*[-–—:.]?\s+.*)?$", re.I)
NUMBERED = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){0,4})[.)]?\s+([^\d\W].*)$", re.UNICODE)
ARTICLE = re.compile(r"^(Art(?:igo|\.)\s*\d{1,5}(?:[.º°o]|[–-][A-Z])*)(?=\s|$)",re.I)
SPECIAL = re.compile(r"^(?:INTRODU[ÇC][ÃA]O|CONCLUS[ÃA]O|REFER[ÊE]NCIAS(?: BIBLIOGR[ÁA]FICAS)?|SUM[ÁA]RIO|ANEXO(?:\s+[A-Z0-9]+)?|AP[ÊE]NDICE(?:\s+[A-Z0-9]+)?)$", re.I)

def heading(line, isolated=False):
    value=line.strip()
    if not value or len(value)>180 or re.search(r"\.{3,}\s*\d*\s*$",value):
        return None
    markdown=MARKDOWN.match(line)
    if markdown:
        title=markdown[2].strip().rstrip("#").strip()
        explicit=heading(title,isolated=True)
        return explicit or (len(markdown[1]),title)
    if CHAPTER.fullmatch(value):
        prefix=value.upper()
        return (3 if prefix.startswith(("SEÇÃO","SECAO")) else 2 if prefix.startswith(("CAPÍTULO","CAPITULO")) else 1),value
    article=ARTICLE.match(value)
    if article: return 4,article[1]
    if SPECIAL.fullmatch(value): return 1,value
    numbered=NUMBERED.fullmatch(value)
    if numbered:
        label=numbered[2]
        # Evitar transformar listas de passos em capítulos. Subníveis explícitos
        # e títulos em caixa alta são aceitos; texto corrido fica no bloco atual.
        if label.endswith((".", ";", "!", "?", ",")) or len(label.split())>18:
            return None
        if "." in numbered[1] or label.isupper() or (isolated and len(label.split())<=10 and label[0].isupper()):
            return numbered[1].count(".")+1,value
    return None

class Structure:
    """Mantém a hierarquia inferida entre páginas de um único documento."""
    def __init__(self):
        self.stack=[]
    def spans(self,text):
        lines=text.splitlines()
        start=0
        def emit(stop):
            section=" > ".join(title for _,title in self.stack)
            for first,last,body in spans("\n".join(lines[start:stop])):
                yield start+first,start+last,body,section
        for offset,line in enumerate(lines):
            isolated=(offset==0 or not lines[offset-1].strip()) and (offset+1==len(lines) or not lines[offset+1].strip())
            found=heading(line,isolated)
            if not found: continue
            yield from emit(offset)
            level,title=found
            self.stack=[(depth,name) for depth,name in self.stack if depth<level]
            self.stack.append((level,title))
            start=offset
        yield from emit(len(lines))
