"""Extração conservadora de definições explícitas, sem inferir significado."""
from dataclasses import dataclass
import re
import unicodedata

ACRONYM = r"[A-Z][A-Z0-9]{1,11}"
ACRONYM_RE = re.compile(rf"(?<!\w){ACRONYM}(?!\w)")
CONNECTORS = {"de", "da", "do", "das", "dos", "e", "em", "a", "o", "as", "os", "para", "por"}
EXPLICIT = re.compile(rf"(?<!\w)({ACRONYM})(?!\w)\s+(?i:significa|corresponde a|é a sigla de|quer dizer)\s+([^.;!?\n]{{2,200}})")
LABEL = re.compile(rf"(?<!\w)({ACRONYM})(?!\w)\s*(?:[:–—]|\s-\s|\()\s*([^.;!?\n)]+)")
PAREN = re.compile(rf"\(({ACRONYM})\)")
WORD = re.compile(r"[^\W\d_]+(?:[-'][^\W\d_]+)*")
DIRECT = re.compile(r"^\s*(?:(?:qual\s+(?:é\s+)?o\s+)?significado\s+(?:de|da\s+sigla)\s+|o\s+que\s+significa\s+|qual\s+(?:é\s+)?a\s+expansão\s+de\s+|o\s+que\s+é\s+a\s+sigla\s+)([A-Za-z][A-Za-z0-9]{1,11})\s*[?.!]?\s*$", re.IGNORECASE)

@dataclass(frozen=True)
class Definition:
    acronym: str
    expansion: str
    excerpt: str
    first_line: int
    last_line: int

def normalize(text: str) -> str:
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                             if not unicodedata.combining(c)).split())

def acronym_query(prompt: str) -> str | None:
    match = DIRECT.fullmatch(prompt)
    return match[1].upper() if match and (match[1].isupper() or "sigla" in prompt.casefold()) else None

def requested_acronyms(prompt: str) -> list[str]:
    return list(dict.fromkeys(ACRONYM_RE.findall(prompt)))[:8]

def _matches(acronym: str, phrase: str) -> bool:
    """Acrônimo deve alinhar-se a letras próximas; última letra pode ser interna."""
    letters = normalize(acronym)
    words = WORD.findall(phrase)
    if not words or len(words) > 14:
        return False
    normal = [normalize(w) for w in words]
    # As letras iniciais dos termos úteis devem corresponder ao começo da sigla.
    # Admite termo composto (cardiopulmonar -> CP), mas não palavras extras.
    essential = [w for w in normal if w not in CONNECTORS]
    if not essential or len(essential) > len(letters):
        return False
    cursor = 0
    for i, word in enumerate(essential):
        if cursor >= len(letters) or word[0] != letters[cursor]:
            return False
        cursor += 1
        for ch in word[1:]:
            if cursor >= len(letters):
                break
            if i + 1 < len(essential) and letters[cursor] == essential[i+1][0]:
                break
            if ch == letters[cursor]:
                cursor += 1
    return cursor == len(letters)

def extract_definitions(text: str):
    """Reconhece uma definição por padrão explícito em uma linha extraída."""
    for number, line in enumerate(text.splitlines(), 1):
        # Limitar janelas locais; não unir parágrafos/páginas distintas.
        if len(line) > 8192:
            continue
        seen = set()
        # Docling/Markdown: tabela simples sigla | significado, sem inferir entre colunas extras.
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|") and "\\|" not in stripped:
            cells = [cell.strip() for cell in stripped[1:-1].split("|")]
            if len(cells)==2 and re.fullmatch(ACRONYM,cells[0]) and 1<len(cells[1])<=200 and _matches(cells[0],cells[1]):
                key=(cells[0],normalize(cells[1]))
                seen.add(key)
                yield Definition(cells[0],cells[1],line.strip(),number,number)
        for regex, check in ((EXPLICIT, False), (LABEL, True)):
            for m in regex.finditer(line):
                acronym, expansion = m[1], m[2].strip()
                expansion = expansion.rstrip(" ,:–—-")
                if not expansion or len(expansion) > 200 or not WORD.search(expansion):
                    continue
                if check and not _matches(acronym, expansion):
                    continue
                key = (acronym, normalize(expansion))
                if key not in seen:
                    seen.add(key)
                    excerpt = line[m.start():m.end()+1] if m.end() < len(line) and line[m.end()] == ")" else m[0]
                    yield Definition(acronym, expansion, excerpt.strip(), number, number)
        for m in PAREN.finditer(line):
            acronym = m[1]
            before = line[max(0, m.start()-240):m.start()]
            before = re.split(r"[.;!:?]", before)[-1]
            words = list(WORD.finditer(before))
            for i in range(max(0, len(words)-14), len(words)):
                if normalize(words[i][0]) in CONNECTORS:
                    continue
                expansion = before[words[i].start():].strip()
                if len(expansion) <= 200 and _matches(acronym, expansion):
                    key = (acronym, normalize(expansion))
                    if key not in seen:
                        seen.add(key)
                        start = m.start() - len(before) + words[i].start()
                        yield Definition(acronym, expansion, line[start:m.end()].strip(), number, number)
                    break
