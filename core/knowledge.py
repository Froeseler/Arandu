"""Índice RAG lexical, local e separado por skill. Sem dependências externas."""
from dataclasses import dataclass
from contextlib import closing
from pathlib import Path
import os
import sqlite3
import tempfile
from .catalog import VALID_ID
from .routing import tokens

MAX_FILES = 200
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 32 * 1024 * 1024
MAX_CHUNKS = 20000
CHUNK_CHARS = 1300
SCHEMA_VERSION = 1
STOP = set("a o as os de da do das dos em e com por para que qual quais como um uma se no na nos nas ao aos sobre me explique fale analise informe significado".split())

@dataclass(frozen=True)
class Passage:
    source: str
    first_line: int
    last_line: int
    text: str

def _under(root: Path, path: Path) -> Path:
    # Proibir links simbólicos nos componentes abaixo da raiz do projeto.
    root = root.resolve()
    if not path.is_relative_to(root):
        raise ValueError("Caminho fora do projeto")
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Links simbólicos não são aceitos no armazenamento RAG.")
    if not path.resolve().is_relative_to(root):
        raise ValueError("Caminho fora do projeto")
    return path

def knowledge_paths(root: Path, skill: str):
    if not VALID_ID.fullmatch(skill):
        raise ValueError("Identificador de skill inválido")
    root = root.resolve()
    return (_under(root, root / "data" / "knowledge" / skill),
            _under(root, root / "data" / "index" / (skill + ".sqlite3")))

def chunk_text(source: str, text: str):
    """Agrupar linhas e dividir linhas muito longas sem perder sua referência."""
    buffer = []
    length = 0
    first = last = 0
    for number, line in enumerate(text.splitlines(), 1):
        for i in range(0, max(len(line), 1), CHUNK_CHARS):
            piece = line[i:i + CHUNK_CHARS]
            if buffer and length + len(piece) + 1 > CHUNK_CHARS:
                content = "\n".join(buffer)
                if content.strip():
                    yield Passage(source, first, last, content)
                buffer, length = [], 0
            if not buffer:
                first = number
            buffer.append(piece)
            length += len(piece) + 1
            last = number
    if buffer and "\n".join(buffer).strip():
        yield Passage(source, first, last, "\n".join(buffer))

def rebuild(root: Path, skill: str) -> dict:
    source_dir, index = knowledge_paths(root, skill)
    source_dir.mkdir(parents=True, exist_ok=True)
    index.parent.mkdir(parents=True, exist_ok=True)
    # Não explorar symlinks, arquivos ocultos, executáveis ou formatos binários.
    paths = []
    for directory, folders, files in os.walk(source_dir, followlinks=False):
        folders[:] = sorted(f for f in folders if not f.startswith(".") and not (Path(directory)/f).is_symlink())
        for name in sorted(files):
            path = Path(directory)/name
            if not name.startswith(".") and path.suffix.lower() in {".txt", ".md"} and not path.is_symlink() and path.is_file():
                paths.append(path)
                if len(paths) > MAX_FILES:
                    raise ValueError("Limite de 200 arquivos por skill excedido")
    fd, temporary = tempfile.mkstemp(prefix=".arandu-", suffix=".sqlite3", dir=index.parent)
    os.close(fd)
    count = total_bytes = 0
    try:
        with closing(sqlite3.connect(temporary)) as db, db:
            db.execute("PRAGMA user_version = 1")
            db.execute("CREATE VIRTUAL TABLE passages USING fts5(source UNINDEXED, first_line UNINDEXED, last_line UNINDEXED, body, tokenize='unicode61 remove_diacritics 2')")
            for path in paths:
                with _under(root.resolve(), path).open("rb") as stream:
                    raw = stream.read(MAX_FILE_BYTES + 1)
                total_bytes += len(raw)
                if len(raw) > MAX_FILE_BYTES or total_bytes > MAX_TOTAL_BYTES:
                    raise ValueError("Limite de tamanho do acervo excedido")
                try:
                    text = raw.decode("utf-8-sig")
                except UnicodeDecodeError as exc:
                    raise ValueError("Use arquivos .txt/.md em UTF-8.") from exc
                if "\x00" in text:
                    raise ValueError("Arquivo de texto contém dados binários.")
                for passage in chunk_text(path.relative_to(source_dir).as_posix(), text):
                    count += 1
                    if count > MAX_CHUNKS:
                        raise ValueError("Limite de fragmentos excedido")
                    db.execute("INSERT INTO passages VALUES (?, ?, ?, ?)",
                               (passage.source, passage.first_line, passage.last_line, passage.text))
        # A conexão precisa estar fechada antes da substituição no Windows.
        os.replace(temporary, index)
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível criar o índice SQLite/FTS5.") from exc
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"skill_id": skill, "files": len(paths), "passages": count}

def retrieve(root: Path, skill: str, query: str, limit: int = 4) -> list[Passage]:
    if not query.strip() or len(query) > 32768 or not 1 <= limit <= 6:
        raise ValueError("Consulta ou limite de trechos inválido")
    _, index = knowledge_paths(root, skill)
    if not index.is_file():
        raise ValueError("Índice ausente. Execute rag index para esta skill.")
    terms = sorted(set(t for t in tokens(query) if t not in STOP and len(t) >= 2))[:32]
    if not terms:
        return []
    # Termos normalizados e entre aspas, sem interpretar a consulta como sintaxe FTS.
    match = " OR ".join('"' + t + '"' for t in terms)
    db = None
    try:
        db = sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)
        db.execute("PRAGMA query_only = ON")
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Índice incompatível. Reexecute rag index.")
        rows = db.execute("SELECT source, first_line, last_line, body FROM passages WHERE passages MATCH ? ORDER BY bm25(passages), rowid LIMIT ?", (match, limit)).fetchall()
        return [Passage(str(a), int(b), int(c), str(d)) for a,b,c,d in rows]
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível consultar o índice local. Reexecute rag index.") from exc
    finally:
        if db is not None:
            db.close()
