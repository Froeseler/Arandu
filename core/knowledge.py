"""Índice RAG lexical, local e separado por skill. Sem dependências externas."""
from dataclasses import dataclass, asdict
from contextlib import closing, ExitStack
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
from skills.preprocessing import pipeline, chunking
from .terminology import extract_definitions, normalize, ACRONYM_RE

MAX_FILES = 2000
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_PDF_BYTES = 2 * 1024 * 1024 * 1024
CHUNK_CHARS = chunking.CHUNK_CHARS
SCHEMA_VERSION = 9
STOP = set("a o as os de da do das dos em e com por para que qual quais como um uma se no na nos nas ao aos sobre me explique fale analise informe significado".split())

@dataclass(frozen=True)
class Passage:
    source: str
    first_line: int
    last_line: int
    text: str
    page: int | None = None
    method: str = "text"
    section: str = ""

from .skill_storage import under as _under, paths as knowledge_paths

def chunk_text(source: str, text: str, page: int | None = None, method: str = "text"):
    """Fragmentar sem atravessar páginas, mantendo linhas do texto extraído."""
    for first, last, content in chunking.spans(text):
        yield Passage(source, first, last, content, page, method)

@dataclass(frozen=True)
class Document:
    source: str
    digest: str
    path: Path
    is_pdf: bool = False

def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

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
                    raise ValueError("Limite de 2000 arquivos por skill excedido")
    documents = []
    for path in sorted(paths, key=lambda p: p.relative_to(source_dir).as_posix()):
        is_pdf = path.suffix.lower() == ".pdf"
        path = _under(root.resolve(), path)
        if path.stat().st_size > (MAX_PDF_BYTES if is_pdf else MAX_FILE_BYTES):
            raise ValueError(f"Arquivo excede a proteção de tamanho: {path.name}")
        digest = file_digest(path)
        text = ""
        if not is_pdf:
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ValueError("Use arquivos .txt/.md em UTF-8.") from exc
            if "\x00" in text:
                raise ValueError("Arquivo de texto contém dados binários.")
        documents.append(Document(path.relative_to(source_dir).as_posix(), digest, path, is_pdf))
    manifest = json.dumps([SCHEMA_VERSION, asdict(ocr.settings(root, skill)), pipeline.fingerprint(root, skill), [(d.source, d.digest) for d in documents]], ensure_ascii=True, separators=(",", ":"))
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

def _write_snapshot(root: Path, skill: str, documents: list[Document], fingerprint: str, progress=None) -> dict:
    """Publicação atômica: reaproveita fragmentos/OCR de documentos inalterados."""
    config = ocr.settings(root, skill)
    preprocessing = pipeline.settings(root, skill)
    config_key = json.dumps([asdict(config), pipeline.fingerprint(root, skill)], sort_keys=True)
    _, index = knowledge_paths(root, skill)
    index.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".arandu-", suffix=".sqlite3", dir=index.parent)
    os.close(fd)
    count = definition_count = reused = 0
    pdf_summary = []
    executable = None
    old = None
    try:
        if _metadata(index):
            old = sqlite3.connect(index.resolve().as_uri()+"?mode=ro", uri=True)
            old.execute("PRAGMA query_only=ON")
        with closing(sqlite3.connect(temporary)) as db, db:
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            db.execute("CREATE VIRTUAL TABLE passages USING fts5(source UNINDEXED, first_line UNINDEXED, last_line UNINDEXED, page UNINDEXED, method UNINDEXED, body, section, tokenize='unicode61 remove_diacritics 2')")
            db.execute("CREATE TABLE index_meta(id INTEGER PRIMARY KEY CHECK(id=1), fingerprint TEXT NOT NULL, files INTEGER NOT NULL, passages INTEGER NOT NULL, pdf_summary TEXT NOT NULL, definitions INTEGER NOT NULL)")
            db.execute("CREATE TABLE terminology(acronym TEXT NOT NULL, expansion TEXT NOT NULL, normalized TEXT NOT NULL, source TEXT NOT NULL, page INTEGER, first_line INTEGER NOT NULL, last_line INTEGER NOT NULL, excerpt TEXT NOT NULL, method TEXT NOT NULL)")
            db.execute("CREATE INDEX terminology_acronym ON terminology(acronym, normalized)")
            db.execute("CREATE INDEX terminology_source ON terminology(source)")
            db.execute("CREATE TABLE documents(source TEXT PRIMARY KEY, digest TEXT, config TEXT, summary TEXT, first_row INTEGER, last_row INTEGER, definitions INTEGER)")
            for file_number, document in enumerate(documents, 1):
                if progress: progress({"file":document.source,"file_number":file_number,"files":len(documents),"page":0})
                first = count+1
                start_definitions = definition_count
                saved = old.execute("SELECT summary, first_row, last_row, definitions FROM documents WHERE source=? AND digest=? AND config=?", (document.source,document.digest,config_key)).fetchone() if old else None
                if saved:
                    summary, low, high, definitions = saved
                    db.executemany("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?, ?)", old.execute("SELECT source,first_line,last_line,page,method,body,section FROM passages WHERE rowid BETWEEN ? AND ? ORDER BY rowid",(low,high)))
                    db.executemany("INSERT INTO terminology VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", old.execute("SELECT * FROM terminology WHERE source=? ORDER BY rowid",(document.source,)))
                    count += max(0,high-low+1)
                    definition_count += definitions
                    summary = json.loads(summary)
                    reused += 1
                else:
                    pages = extract_pdf(document.path,image_hints=config.enabled) if document.is_pdf else [(None, document.path.read_text(encoding="utf-8-sig"))]
                    if document.is_pdf and preprocessing.engine == "docling":
                        pages = pipeline.layout_pages(root, document.path, pages)
                    summary = {"source": document.source, "pages": 0, "pages_without_text": []} if document.is_pdf else None
                    if summary is not None and preprocessing.engine == "docling":
                        summary["docling_pages"] = []
                    if summary is not None and config.enabled:
                        summary["ocr_pages"] = []
                    structure=chunking.Structure()
                    with ExitStack() as stack:
                        renderer=None
                        for record in pages:
                            page,text=record[:2]
                            mixed_scan=len(record)>=3 and record[2]
                            if progress and page is not None: progress({"file":document.source,"file_number":file_number,"files":len(documents),"page":page})
                            method = "text"
                            # Evita OCR em páginas textuais curtas legítimas (siglas, títulos).
                            unreadable = not text.strip() or text.count("�") > len(text)*.2
                            if document.is_pdf and (unreadable or mixed_scan) and config.enabled:
                                executable = executable or ocr.engine(config)
                                if renderer is None: renderer=stack.enter_context(ocr.open_document(document.path))
                                recognized=ocr.recognize(renderer,page,config,executable)
                                if unreadable or len(recognized.strip())>len(text.strip()):
                                    text=recognized
                                    method="ocr"
                                summary["ocr_pages"].append(page)
                            if len(record)==4 and method=="text" and not unreadable and not mixed_scan and record[3].strip():
                                text=record[3]
                                method="docling"
                                summary["docling_pages"].append(page)
                            if summary is not None:
                                summary["pages"] += 1
                                if not text.strip():
                                    summary["pages_without_text"].append(page)
                            for definition in extract_definitions(text):
                                definition_count += 1
                                db.execute("INSERT INTO terminology VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                           (definition.acronym, definition.expansion, normalize(definition.expansion), document.source, page, definition.first_line, definition.last_line, definition.excerpt, method))
                            for first_line,last_line,body,section in structure.spans(text):
                                passage=Passage(document.source,first_line,last_line,body,page,method,section)
                                count += 1
                                db.execute("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?, ?)",
                                           (passage.source, passage.first_line, passage.last_line, passage.page, passage.method, passage.text, passage.section))
                if file_digest(document.path) != document.digest:
                    raise ValueError("Documento alterado durante a indexação; tente novamente.")
                if summary is not None:
                    pdf_summary.append(summary)
                db.execute("INSERT INTO documents VALUES (?,?,?,?,?,?,?)", (document.source,document.digest,config_key,json.dumps(summary,ensure_ascii=False),first,count,definition_count-start_definitions))
            db.execute("INSERT INTO index_meta VALUES (1, ?, ?, ?, ?, ?)",
                       (fingerprint, len(documents), count, json.dumps(pdf_summary, ensure_ascii=False), definition_count))
        if old:
            old.close()
            old = None
        os.replace(temporary, index)
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível criar o índice SQLite/FTS5.") from exc
    finally:
        if old: old.close()
        Path(temporary).unlink(missing_ok=True)
    return {"skill_id": skill, "files": len(documents), "passages": count, "index_state": "rebuilt", "pdf_summary": pdf_summary, "definitions": definition_count, "reused_files": reused}

def rebuild(root: Path, skill: str, progress=None) -> dict:
    source_dir, index = knowledge_paths(root, skill)
    source_dir.mkdir(parents=True, exist_ok=True)
    _metadata(index)  # Não substituir índice de versão futura.
    return _write_snapshot(root, skill, *scan(root, skill), progress=progress)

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

def _one_edit(a,b):
    """Uma inserção, remoção ou substituição; não une termos ambíguos."""
    if a==b or abs(len(a)-len(b))>1: return False
    if len(a)>len(b): a,b=b,a
    if len(a)==len(b): return sum(x!=y for x,y in zip(a,b))==1
    i=0
    while i<len(a) and a[i]==b[i]: i+=1
    return a[i:]==b[i+1:]

def _correct_terms(db,query,terms):
    # Vocabulário FTS local; nenhuma alteração no índice persistente nem dicionário externo.
    db.execute("CREATE VIRTUAL TABLE temp.query_vocab USING fts5vocab(main,passages,'row')")
    protected={a.lower() for a in ACRONYM_RE.findall(query)}
    corrected=[]
    for term in terms:
        if len(term)<5 or len(term)>40 or not term.isalpha() or term in protected:
            corrected.append(term);continue
        if db.execute("SELECT 1 FROM query_vocab WHERE term=?",(term,)).fetchone():
            corrected.append(term);continue
        # Busca restrita ao prefixo para custo previsível e menos falsos positivos.
        candidates=db.execute("SELECT term FROM query_vocab WHERE term>=? AND term<? AND length(term) BETWEEN ? AND ? LIMIT 257",
                              (term[:2],term[:2]+chr(0x10ffff),len(term)-1,len(term)+1)).fetchall()
        matches=[r[0] for r in candidates if _one_edit(term,r[0])]
        corrected.append(matches[0] if len(candidates)<=256 and len(matches)==1 else term)
    return sorted(set(corrected))

def retrieve(root: Path, skill: str, query: str, limit: int = 4) -> list[Passage]:
    if not query.strip() or len(query) > 32768 or not 1 <= limit <= 6:
        raise ValueError("Consulta ou limite de trechos inválido")
    _, index = knowledge_paths(root, skill)
    ensure_index(root, skill)
    terms = sorted(set(t for t in tokens(query) if t not in STOP and len(t) >= 2))[:32]
    if not terms:
        return []
    db = None
    try:
        db = sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Índice incompatível. Reexecute rag index.")
        terms=_correct_terms(db,query,terms)
        db.execute("PRAGMA query_only = ON")
        quoted=['"'+t+'"' for t in terms]
        select="SELECT rowid,source,first_line,last_line,body,page,method,section FROM passages WHERE passages MATCH ? ORDER BY bm25(passages),rowid LIMIT ?"
        # Garante entrada de trechos com todos os termos antes da recuperação ampla.
        exact=db.execute(select,(" AND ".join(quoted),limit)).fetchall() if len(terms)>1 else []
        broad=db.execute(select,(" OR ".join(quoted),max(48,limit*8))).fetchall()
        pool={row[0]:row for row in exact+broad}
        words=set(terms)
        ranked=sorted(pool.values(),key=lambda row:-len(words.intersection(tokens(row[4]+" "+row[7]))))[:limit]
        return [Passage(str(a),int(b),int(c),str(d),int(e) if e is not None else None,str(f),str(g)) for _,a,b,c,d,e,f,g in ranked]
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível consultar o índice local. Reexecute rag index.") from exc
    finally:
        if db is not None:
            db.close()


def add_adjacent_context(root, skill, passages, maximum=6):
    """Complementa trechos recuperados com vizinhos imediatos do mesmo documento.
    Não muda o ranking principal e não atravessa lacunas de página.
    """
    result=list(passages)
    if not result or len(result)>=maximum:
        return result
    _,index=knowledge_paths(root,skill)
    with closing(sqlite3.connect(index.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        for hit in passages[:2]:
            bounds=db.execute("SELECT first_row,last_row FROM documents WHERE source=?",(hit.source,)).fetchone()
            if not bounds: continue
            match=db.execute("""SELECT rowid FROM passages WHERE rowid BETWEEN ? AND ? AND
                page IS ? AND first_line=? AND last_line=? AND body=? ORDER BY rowid LIMIT 1""",
                (*bounds,hit.page,hit.first_line,hit.last_line,hit.text)).fetchone()
            if not match: continue
            for rowid in (match[0]-1,match[0]+1):
                if not bounds[0]<=rowid<=bounds[1]: continue
                row=db.execute("SELECT source,first_line,last_line,body,page,method,section FROM passages WHERE rowid=?",(rowid,)).fetchone()
                if not row or row[0]!=hit.source: continue
                a,b,c,d,e,f,g=row
                page=int(e) if e is not None else None
                if str(g)!=hit.section: continue
                if (page is None)!=(hit.page is None) or (page is not None and abs(page-hit.page)>1): continue
                candidate=Passage(str(a),int(b),int(c),str(d),page,str(f),str(g))
                if candidate not in result:
                    result.append(candidate)
                if len(result)>=maximum: return result
    return result

def material_report(root, skill):
    """Diagnóstico do texto indexado: cobertura documental, lacunas e conflitos de siglas."""
    info=ensure_index(root,skill)
    _,index=knowledge_paths(root,skill)
    with closing(sqlite3.connect(index.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        files=[]
        for source,summary,first,last,definitions in db.execute(
            "SELECT source,summary,first_row,last_row,definitions FROM documents ORDER BY source"):
            pdf=json.loads(summary)
            files.append({"source":source,"fragments":max(0,last-first+1),"definitions":definitions,
                "pages":pdf["pages"] if pdf else None,
                "pages_without_text":pdf["pages_without_text"] if pdf else [],
                "ocr_pages":len(pdf.get("ocr_pages",[])) if pdf else 0})
        conflicts=db.execute("SELECT acronym FROM terminology GROUP BY acronym HAVING count(DISTINCT normalized)>1 ORDER BY acronym").fetchall()
    return {"files":files,"fragments":info["passages"],"definitions":info["definitions"],
            "conflict_count":len(conflicts),"conflicts":[r[0] for r in conflicts[:50]],
            "empty_files":sum(not f["fragments"] for f in files),
            "empty_pages":sum(len(f["pages_without_text"]) for f in files)}


def overview_passages(root: Path, skill: str, limit: int = 4) -> list[Passage]:
    """Amostra distribuída no índice para perguntas gerais de uma base escolhida."""
    if not 1<=limit<=6:
        raise ValueError("Limite de trechos inválido")
    ensure_index(root,skill)
    _,index=knowledge_paths(root,skill)
    with closing(sqlite3.connect(index.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        count=db.execute("SELECT passages FROM index_meta WHERE id=1").fetchone()[0]
        if not count:
            return []
        size=min(limit,count)
        ids=[1] if size==1 else [1+i*(count-1)//(size-1) for i in range(size)]
        rows=db.execute("SELECT source,first_line,last_line,body,page,method,section FROM passages WHERE rowid IN ("+
                        ",".join("?" for _ in ids)+") ORDER BY rowid",ids)
        return [Passage(str(a),int(b),int(c),str(d),int(e) if e is not None else None,str(f),str(g))
                for a,b,c,d,e,f,g in rows]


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
                         "last_line": e, "excerpt": f, "method": g, "section": section_at(db,b,c,d)} for a,b,c,d,e,f,g in rows
                    ],
                }
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível consultar o glossário local.") from exc
    return results


def section_at(db,source,page,line):
    row=db.execute("SELECT section FROM passages WHERE source=? AND page IS ? AND first_line<=? AND last_line>=? ORDER BY rowid LIMIT 1",(source,page,line,line)).fetchone()
    return row[0] if row else ""

def sections(root,skill,offset=0):
    if type(offset) is not int or offset<0: raise ValueError("Página de seções inválida.")
    ensure_index(root,skill)
    _,index=knowledge_paths(root,skill)
    with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
        rows=db.execute("""SELECT source,section,min(page),max(page),count(*),min(rowid)
            FROM passages GROUP BY source,section ORDER BY min(rowid) LIMIT 101 OFFSET ?""",(offset,)).fetchall()
        return {"sections":[dict(zip(("source","section","first_page","last_page","fragments","rowid"),row)) for row in rows[:100]],"next":offset+100 if len(rows)>100 else None}

def section_fragments(root,skill,source,section,offset=0):
    if type(offset) is not int or offset<0: raise ValueError("Página de fragmentos inválida.")
    ensure_index(root,skill)
    _,index=knowledge_paths(root,skill)
    with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
        fp=db.execute("SELECT fingerprint FROM index_meta WHERE id=1").fetchone()[0]
        rows=db.execute("""SELECT rowid,source,first_line,last_line,body,page,method,section FROM passages
            WHERE source=? AND section=? ORDER BY rowid LIMIT 21 OFFSET ?""",(source,section,offset)).fetchall()
        return {"fingerprint":fp,"fragments":[{"rowid":r[0],**asdict(Passage(*r[1:]))} for r in rows[:20]],"next":offset+20 if len(rows)>20 else None}

def passage_by_id(root,skill,rowid,fingerprint):
    if type(rowid) is not int or rowid<1: raise ValueError("Fragmento inválido.")
    ensure_index(root,skill)
    _,index=knowledge_paths(root,skill)
    with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
        if db.execute("SELECT fingerprint FROM index_meta WHERE id=1").fetchone()[0]!=fingerprint:
            raise ValueError("Material alterado; atualize a seleção.")
        row=db.execute("SELECT source,first_line,last_line,body,page,method,section FROM passages WHERE rowid=?",(rowid,)).fetchone()
        if not row: raise ValueError("Fragmento inexistente.")
        return Passage(*row)
