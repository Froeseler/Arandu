"""Índice RAG lexical, local e separado por skill. Sem dependências externas."""
from dataclasses import dataclass, asdict
from contextlib import closing
from pathlib import Path
import os
import hashlib
import json
import sqlite3
import tempfile
from .catalog import VALID_ID
from .routing import tokens
from .pdf_reader import extract_pdf
from . import ocr
from .terminology import extract_definitions, normalize, ACRONYM_RE

MAX_FILES = 200
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_PDF_BYTES = 32 * 1024 * 1024
MAX_TOTAL_EXTRACTED = 32 * 1024 * 1024
MAX_TOTAL_PDF_PAGES = 10000
MAX_CHUNKS = 20000
CHUNK_CHARS = 1300
SCHEMA_VERSION = 5
MAX_DEFINITIONS = 20000
STOP = set("a o as os de da do das dos em e com por para que qual quais como um uma se no na nos nas ao aos sobre me explique fale analise informe significado".split())

@dataclass(frozen=True)
class Passage:
    source: str
    first_line: int
    last_line: int
    text: str
    page: int | None = None
    method: str = "text"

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

def chunk_text(source: str, text: str, page: int | None = None, method: str = "text"):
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
                    yield Passage(source, first, last, content, page, method)
                buffer, length = [], 0
            if not buffer:
                first = number
            buffer.append(piece)
            length += len(piece) + 1
            last = number
    if buffer and "\n".join(buffer).strip():
        yield Passage(source, first, last, "\n".join(buffer), page, method)

@dataclass(frozen=True)
class Document:
    source: str
    text: str
    digest: str
    pdf_bytes: bytes | None = None

def scan(root: Path, skill: str) -> tuple[list[Document], str]:
    """Snapshot limitado do acervo: hash do conteúdo e do caminho relativo."""
    source_dir, _ = knowledge_paths(root, skill)
    paths = []
    def walk_error(exc):
        raise exc
    walker = os.walk(source_dir, followlinks=False, onerror=walk_error) if source_dir.exists() else ()
    for directory, folders, files in walker:
        folders[:] = sorted(f for f in folders if not f.startswith(".") and not (Path(directory)/f).is_symlink())
        for name in sorted(files):
            path = Path(directory)/name
            if not name.startswith(".") and path.suffix.lower() in {".txt", ".md", ".pdf"} and not path.is_symlink() and path.is_file():
                paths.append(path)
                if len(paths) > MAX_FILES:
                    raise ValueError("Limite de 200 arquivos por skill excedido")
    documents = []
    total_bytes = 0
    for path in sorted(paths, key=lambda p: p.relative_to(source_dir).as_posix()):
        is_pdf = path.suffix.lower() == ".pdf"
        limit = MAX_PDF_BYTES if is_pdf else MAX_FILE_BYTES
        with _under(root.resolve(), path).open("rb") as stream:
            raw = stream.read(limit + 1)
        total_bytes += len(raw)
        if len(raw) > limit or total_bytes > MAX_TOTAL_BYTES:
            raise ValueError("Limite de tamanho do acervo excedido")
        if is_pdf:
            documents.append(Document(path.relative_to(source_dir).as_posix(), "", hashlib.sha256(raw).hexdigest(), raw))
            continue
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Use arquivos .txt/.md em UTF-8.") from exc
        if "\x00" in text:
            raise ValueError("Arquivo de texto contém dados binários.")
        documents.append(Document(path.relative_to(source_dir).as_posix(), text,
                                  hashlib.sha256(raw).hexdigest()))
    manifest = json.dumps([asdict(ocr.settings(root)), [(d.source, d.digest) for d in documents]], ensure_ascii=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(manifest.encode()).hexdigest()
    return documents, fingerprint

def _metadata(index: Path) -> dict | None:
    if not index.is_file():
        return None
    try:
        with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only = ON")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ValueError("Índice de versão mais recente; atualize o Arandu antes de consultar.")
            if version != SCHEMA_VERSION:
                return None
            row = db.execute("SELECT fingerprint, files, passages, pdf_summary, definitions FROM index_meta WHERE id=1").fetchone()
            if row is None:
                return None
            return {"fingerprint": row[0], "files": row[1], "passages": row[2], "pdf_summary": json.loads(row[3]), "definitions": row[4]}
    except (sqlite3.Error, TypeError, json.JSONDecodeError):
        return None

def _write_snapshot(root: Path, skill: str, documents: list[Document], fingerprint: str) -> dict:
    config = ocr.settings(root)
    _, index = knowledge_paths(root, skill)
    index.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".arandu-", suffix=".sqlite3", dir=index.parent)
    os.close(fd)
    count = 0
    extracted = 0
    pdf_summary = []
    total_pages = 0
    definition_count = 0
    executable = None
    ocr_count = 0
    try:
        with closing(sqlite3.connect(temporary)) as db, db:
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            db.execute("CREATE VIRTUAL TABLE passages USING fts5(source UNINDEXED, first_line UNINDEXED, last_line UNINDEXED, page UNINDEXED, method UNINDEXED, body, tokenize='unicode61 remove_diacritics 2')")
            db.execute("CREATE TABLE index_meta(id INTEGER PRIMARY KEY CHECK(id=1), fingerprint TEXT NOT NULL, files INTEGER NOT NULL, passages INTEGER NOT NULL, pdf_summary TEXT NOT NULL, definitions INTEGER NOT NULL)")
            db.execute("CREATE TABLE terminology(acronym TEXT NOT NULL, expansion TEXT NOT NULL, normalized TEXT NOT NULL, source TEXT NOT NULL, page INTEGER, first_line INTEGER NOT NULL, last_line INTEGER NOT NULL, excerpt TEXT NOT NULL, method TEXT NOT NULL)")
            db.execute("CREATE INDEX terminology_acronym ON terminology(acronym, normalized)")
            for document in documents:
                is_pdf = document.pdf_bytes is not None
                pages = extract_pdf(document.pdf_bytes) if is_pdf else [(None, document.text)]
                summary = {"source": document.source, "pages": 0, "pages_without_text": []}
                if config.enabled:
                    summary["ocr_pages"] = []
                for page, text in pages:
                    method = "text"
                    if is_pdf and not text.strip() and config.enabled:
                        ocr_count += 1
                        if ocr_count > ocr.MAX_OCR_PAGES:
                            raise ValueError("Limite de 100 páginas OCR por acervo excedido; divida em bases menores.")
                        executable = executable or ocr.engine(config)
                        text = ocr.recognize(document.pdf_bytes, page, config, executable)
                        method = "ocr"
                        summary["ocr_pages"].append(page)
                    extracted += len(text.encode("utf-8"))
                    if extracted > MAX_TOTAL_EXTRACTED:
                        raise ValueError("Limite total de texto extraído excedido.")
                    if is_pdf:
                        total_pages += 1
                        if total_pages > MAX_TOTAL_PDF_PAGES:
                            raise ValueError("Limite total de páginas PDF excedido.")
                        summary["pages"] += 1
                        if not text.strip():
                            summary["pages_without_text"].append(page)
                    for definition in extract_definitions(text):
                        definition_count += 1
                        if definition_count > MAX_DEFINITIONS:
                            raise ValueError("Limite de definições de siglas excedido.")
                        db.execute("INSERT INTO terminology VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                   (definition.acronym, definition.expansion, normalize(definition.expansion), document.source, page, definition.first_line, definition.last_line, definition.excerpt, method))
                    for passage in chunk_text(document.source, text, page, method):
                        count += 1
                        if count > MAX_CHUNKS:
                            raise ValueError("Limite de fragmentos excedido")
                        db.execute("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?)",
                                   (passage.source, passage.first_line, passage.last_line, passage.page, passage.method, passage.text))
                if is_pdf:
                    pdf_summary.append(summary)
            db.execute("INSERT INTO index_meta VALUES (1, ?, ?, ?, ?, ?)",
                       (fingerprint, len(documents), count, json.dumps(pdf_summary, ensure_ascii=False), definition_count))
        os.replace(temporary, index)
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível criar o índice SQLite/FTS5.") from exc
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"skill_id": skill, "files": len(documents), "passages": count, "index_state": "rebuilt", "pdf_summary": pdf_summary, "definitions": definition_count}

def rebuild(root: Path, skill: str) -> dict:
    source_dir, index = knowledge_paths(root, skill)
    source_dir.mkdir(parents=True, exist_ok=True)
    _metadata(index)  # Não substituir índice de versão futura.
    return _write_snapshot(root, skill, *scan(root, skill))

def ensure_index(root: Path, skill: str) -> dict:
    """Cria/atualiza somente o índice solicitado; não usa versões antigas em caso de falha."""
    source_dir, index = knowledge_paths(root, skill)
    source_dir.mkdir(parents=True, exist_ok=True)
    documents, fingerprint = scan(root, skill)
    previous = _metadata(index)
    if previous is not None and previous["fingerprint"] == fingerprint:
        return {"skill_id": skill, "files": previous["files"], "passages": previous["passages"], "index_state": "current", "pdf_summary": previous["pdf_summary"], "definitions": previous["definitions"]}
    # Os textos do snapshot são os mesmos que geraram o hash.
    return _write_snapshot(root, skill, documents, fingerprint)

def index_status(root: Path, skill: str) -> dict:
    source_dir, index = knowledge_paths(root, skill)
    documents, fingerprint = scan(root, skill)
    previous = _metadata(index)
    if previous is None:
        state = "missing" if not index.exists() else "needs_rebuild"
    else:
        state = "current" if previous["fingerprint"] == fingerprint else "outdated"
    return {"skill_id": skill, "files": len(documents), "index_state": state,
            "passages": previous["passages"] if state == "current" else None,
            "directory": str(source_dir), "pdf_summary": previous["pdf_summary"] if state == "current" else None,
            "definitions": previous["definitions"] if state == "current" else None}

def pdf_diagnostics(root: Path, skill: str) -> list[dict]:
    """Diagnóstico do índice já construído, sem nova leitura do acervo."""
    _, index = knowledge_paths(root, skill)
    metadata = _metadata(index)
    return metadata["pdf_summary"] if metadata else []

def retrieve(root: Path, skill: str, query: str, limit: int = 4) -> list[Passage]:
    if not query.strip() or len(query) > 32768 or not 1 <= limit <= 6:
        raise ValueError("Consulta ou limite de trechos inválido")
    _, index = knowledge_paths(root, skill)
    ensure_index(root, skill)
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
        rows = db.execute("SELECT source, first_line, last_line, body, page, method FROM passages WHERE passages MATCH ? ORDER BY bm25(passages), rowid LIMIT ?", (match, limit)).fetchall()
        return [Passage(str(a), int(b), int(c), str(d), int(e) if e is not None else None, str(f)) for a,b,c,d,e,f in rows]
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível consultar o índice local. Reexecute rag index.") from exc
    finally:
        if db is not None:
            db.close()


def lookup_terms(root: Path, skill: str, acronyms: list[str], *, refresh: bool = True) -> dict:
    """Consultar definições explícitas e conflitos de uma única biblioteca."""
    if len(acronyms) > 8 or any(not ACRONYM_RE.fullmatch(a) for a in acronyms):
        raise ValueError("Informe até oito siglas maiúsculas de 2 a 12 caracteres.")
    if not acronyms:
        return {}
    _, index = knowledge_paths(root, skill)
    if refresh:
        ensure_index(root, skill)
    results = {}
    try:
        with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only = ON")
            for acronym in dict.fromkeys(acronyms):
                count = db.execute("SELECT COUNT(DISTINCT normalized) FROM terminology WHERE acronym=?", (acronym,)).fetchone()[0]
                # Seleciona uma ocorrência por significado, com ordenação estável.
                rows = db.execute("""SELECT expansion, source, page, first_line, last_line, excerpt, method
                    FROM terminology WHERE rowid IN (
                      SELECT MIN(rowid) FROM terminology WHERE acronym=? GROUP BY normalized
                    ) ORDER BY normalized LIMIT 8""", (acronym,)).fetchall()
                results[acronym] = {
                    "status": "unknown" if not count else "defined" if count == 1 else "conflict",
                    "distinct_meanings": count, "truncated": count > len(rows),
                    "definitions": [
                        {"expansion": a, "source": b, "page": c, "first_line": d,
                         "last_line": e, "excerpt": f, "method": g} for a,b,c,d,e,f,g in rows
                    ],
                }
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível consultar o glossário local.") from exc
    return results
