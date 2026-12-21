"""Busca híbrida local: índice vetorial separado, ligado ao snapshot textual."""
from contextlib import closing
import heapq
import math
import os
import sqlite3
import struct
import tempfile

from .knowledge import Passage, _under, knowledge_paths, ensure_index, retrieve
from .contextual import terms, coverage

BATCH = 16
MAX_DIM = 4096
THRESHOLD = 0.50  # Heurística experimental, não probabilidade.
MARGIN = 0.05
RRF_K = 20
VERSION = 2

def _allowed(app, skill):
    if skill not in app.skills or app.skills[skill].permissions:
        raise PermissionError("Skill não autorizada para busca híbrida.")

def _path(root, skill):
    _, index = knowledge_paths(root, skill)
    return _under(root.resolve(), index.with_suffix(".vectors.sqlite3"))

def _snapshot(root, skill):
    ensure_index(root, skill)
    _, index = knowledge_paths(root, skill)
    with closing(sqlite3.connect(index.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        fingerprint, count = db.execute("SELECT fingerprint,passages FROM index_meta WHERE id=1").fetchone()
    return index, count, fingerprint

def _engine(app):
    model = app.models.get(app.embedding_id)
    backend = app.backends.get("ollama")
    if (model is None or model.kind != "embedding" or model.backend != "ollama"
            or model.name.lower().endswith(("-cloud", ":cloud")) or backend is None):
        raise RuntimeError("Modelo de embeddings local indisponível.")
    digest = backend.model_digest(model.name)
    if not isinstance(digest, str) or not digest or len(digest) > 256:
        raise RuntimeError("Digest do modelo local inválido.")
    return backend, model.name, digest

def _unit(vector):
    if (not isinstance(vector, list) or not 1 <= len(vector) <= MAX_DIM
            or any(type(x) not in (int,float) or not math.isfinite(x) for x in vector)):
        raise ValueError("Embedding inválido.")
    norm = math.hypot(*vector)
    if not math.isfinite(norm) or not norm:
        raise ValueError("Embedding de norma inválida.")
    return tuple(x/norm for x in vector)

def _embed(backend, model, texts, keep_alive="0s"):
    vectors = backend.embed(model, texts, keep_alive=keep_alive)
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise ValueError("Número de embeddings inválido.")
    return [_unit(v) for v in vectors]

def build(app, root, skill):
    _allowed(app, skill)
    index, count, fingerprint = _snapshot(root, skill)
    if not count:
        raise ValueError("Não há fragmentos para indexar.")
    backend, model, digest = _engine(app)
    path = _path(root, skill)
    fd, temp = tempfile.mkstemp(prefix=".arandu-vectors-", dir=path.parent)
    os.close(fd)
    dim = 0
    try:
        with closing(sqlite3.connect(temp)) as db, db:
            db.execute("CREATE TABLE meta(version INTEGER, fingerprint TEXT, model TEXT, digest TEXT, dim INTEGER, count INTEGER)")
            db.execute("CREATE TABLE vectors(position INTEGER PRIMARY KEY, vector BLOB NOT NULL)")
            with closing(sqlite3.connect(index.resolve().as_uri()+"?mode=ro",uri=True)) as source:
                cursor=source.execute("SELECT rowid,section || char(10) || body FROM passages ORDER BY rowid")
                seen=0
                while batch:=cursor.fetchmany(BATCH):
                    vectors=_embed(backend,model,[row[1] for row in batch],"2m" if seen+len(batch)<count else "0s")
                    for (rowid,_),vector in zip(batch,vectors):
                        dim=dim or len(vector)
                        if len(vector)!=dim or rowid!=seen+1:
                            raise ValueError("Dimensão ou posição inconsistente de embeddings.")
                        db.execute("INSERT INTO vectors VALUES (?,?)",(seen,struct.pack(f"<{dim}f",*vector)))
                        seen+=1
                if seen!=count: raise ValueError("Acervo mudou durante a indexação.")
            db.execute("INSERT INTO meta VALUES (?,?,?,?,?,?)", (VERSION, fingerprint, model, digest, dim, count))
        if _snapshot(root, skill)[2] != fingerprint or _engine(app)[2] != digest:
            raise RuntimeError("Acervo ou modelo mudou durante a indexação; execute rag embed novamente.")
        os.replace(temp, path)
    except sqlite3.Error as exc:
        raise RuntimeError("Não foi possível construir o índice vetorial local.") from exc
    finally:
        from pathlib import Path
        Path(temp).unlink(missing_ok=True)
    return {"skill_id": skill, "model": model, "vectors": count, "dimensions": dim, "state": "current"}

def _semantic(app, root, skill, prompt, context, limit):
    _allowed(app, skill)
    index, count, fingerprint = _snapshot(root, skill)
    path = _path(root, skill)
    if not path.is_file():
        return [], "missing_index"
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        meta = db.execute("SELECT version, fingerprint, model, digest, dim, count FROM meta").fetchone()
        if not meta or meta[0] != VERSION or meta[1] != fingerprint or meta[5] != count:
            return [], "stale_index"
        _, _, saved_model, saved_digest, dim, count = meta
        if not 1 <= dim <= MAX_DIM or not 0 < count:
            return [], "invalid_index"
        backend, model, digest = _engine(app)
        if (model, digest) != (saved_model, saved_digest):
            return [], "stale_model"
        queries = _embed(backend, model, [prompt, context] if context.strip() else [prompt])
        if any(len(q) != dim for q in queries):
            return [], "dimension_mismatch"
        top = []
        seen = 0
        for position, blob in db.execute("SELECT position, vector FROM vectors ORDER BY position"):
            if position != seen or position >= count or len(blob) != 4*dim:
                return [], "invalid_index"
            seen += 1
            vec = struct.unpack(f"<{dim}f", blob)
            if any(not math.isfinite(x) for x in vec):
                return [], "invalid_index"
            current = math.fsum(a*b for a,b in zip(queries[0],vec))
            if current < THRESHOLD:
                continue
            score = current if len(queries) == 1 else .8*current + .2*math.fsum(a*b for a,b in zip(queries[1],vec))
            item = (score, -position)
            if len(top) < limit:
                heapq.heappush(top, item)
            elif item > top[0]:
                heapq.heapreplace(top, item)
        if seen != count:
            return [], "invalid_index"
    if _engine(app)[2] != digest:
        return [], "stale_model"
    with closing(sqlite3.connect(index.resolve().as_uri()+"?mode=ro",uri=True)) as source:
        if source.execute("SELECT fingerprint FROM index_meta WHERE id=1").fetchone()[0]!=fingerprint:
            return [], "stale_index"
        hits=[]
        for score,position in sorted(top,reverse=True):
            row=source.execute("SELECT source,first_line,last_line,body,page,method,section FROM passages WHERE rowid=?",(-position+1,)).fetchone()
            if row is None: return [], "stale_index"
            hits.append((Passage(*row),score))
    return hits, "current"

def semantic_hits(app, root, skill, prompt, context="", limit=6):
    _allowed(app, skill)
    try:
        return _semantic(app, root, skill, prompt, context, limit)
    except (RuntimeError, ValueError, OSError, sqlite3.Error, TypeError, OverflowError):
        return [], "semantic_unavailable"

def search(app, root, skill, prompt, limit=4, context=""):
    _allowed(app, skill)
    if not prompt.strip() or len(prompt)>32768 or len(context)>8192 or not 1<=limit<=6:
        raise ValueError("Consulta ou limite inválido.")
    lexical = retrieve(root, skill, prompt, 6)
    current, prior = terms(prompt), terms(context)-terms(prompt)
    if prior:
        related = retrieve(root, skill, context, 6)
        pool = dict.fromkeys(lexical + [p for p in related if not current or current & terms(p.text)])
        lexical = sorted(pool, key=lambda p: -coverage(current, prior, p.text))[:6]
    semantic, state = semantic_hits(app, root, skill, prompt, context)
    scores = {}
    for ranking in (lexical, [p for p,_ in semantic]):
        for rank,p in enumerate(ranking,1):
            scores[p] = scores.get(p,0) + 1/(RRF_K+rank)
    # Empates preservam a ordem lexical (inserção estável).
    ranked = sorted(scores, key=lambda p: -scores[p])[:limit]
    return ranked, {"requested": "hybrid", "used": "hybrid" if state=="current" else "lexical",
                    "semantic_state": state, "lexical_hits": len(lexical), "semantic_hits": len(semantic)}

def route_fallback(app, root, prompt, context, route):
    """Só tenta desempate semântico quando a seleção lexical não foi conclusiva."""
    candidates = []
    checks = {}
    eligible = route["candidates"]
    scope = {c["skill_id"] for c in eligible} if eligible else set(app.skills)
    for skill_id in sorted(scope):
        if app.skills[skill_id].permissions or app.skills[skill_id].manual_only or not knowledge_paths(root, skill_id)[0].is_dir():
            continue
        hits, state = semantic_hits(app, root, skill_id, prompt, context, 1)
        checks[skill_id] = state
        if hits:
            candidates.append({"skill_id": skill_id, "score": hits[0][1]})
    candidates.sort(key=lambda c: (-c["score"],c["skill_id"]))
    # Não escolher sem comparar todas as bases elegíveis.
    winner = (candidates and all(s=="current" for s in checks.values())
              and (len(candidates)==1 or candidates[0]["score"]-candidates[1]["score"]>=MARGIN))
    if winner:
        return {"selected":candidates[0]["skill_id"],"candidates":candidates,"method":"semantic_context",
                "reason":"best_semantic_evidence","lexical_route":route,"semantic_checks":checks}
    return {**route,"semantic_checks":checks,"semantic_candidates":candidates}
