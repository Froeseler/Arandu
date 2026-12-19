"""Memória local, explícita, removível e independente por skill."""
from contextlib import contextmanager, closing
import sqlite3
from .skill_storage import folder, under
from .routing import tokens

MAX_ENTRIES = 1000
MAX_TEXT = 1000
MAX_RECALL = 3
STOP = set("a o as os de da do das dos em e com por para que qual quais como um uma se no na nos nas ao aos sobre me explique fale analise informe significado quero gostaria".split())

def path_for(root, skill):
    local = folder(root, skill)
    return under(root.resolve(),local/"memory"/"memory.sqlite3") if local else None

@contextmanager
def _connect(path, write=False):
    try:
        if write:
            path.parent.mkdir(parents=True,exist_ok=True)
            db = sqlite3.connect(path)
        else:
            db = sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
        with closing(db), db:
            if write:
                db.execute("PRAGMA secure_delete=ON")
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))")
                db.execute("INSERT OR IGNORE INTO config VALUES(1,0)")
                db.execute("CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('note','preference')), created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
            yield db
    except sqlite3.Error as exc:
        raise RuntimeError("Falha no armazenamento local da memória da skill.") from exc

def _require(root, skill):
    path=path_for(root,skill)
    if path is None:
        raise ValueError("Skill não cadastrada para memória.")
    return path

def status(root,skill):
    path=path_for(root,skill)
    if path is None or not path.exists():
        return {"skill":skill,"enabled":False,"entries":0}
    with _connect(path) as db:
        row=db.execute("SELECT enabled FROM config WHERE id=1").fetchone()
        if row is None:
            raise RuntimeError("Configuração de memória ausente ou inválida.")
        enabled=bool(row[0])
        count=db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    return {"skill":skill,"enabled":enabled,"entries":count}

def set_enabled(root,skill,enabled):
    path=_require(root,skill)
    with _connect(path,True) as db:
        db.execute("UPDATE config SET enabled=? WHERE id=1",(int(enabled),))
    return status(root,skill)

def _check(text,kind):
    if not isinstance(text,str) or not text.strip() or len(text)>MAX_TEXT or "\x00" in text:
        raise ValueError("Memória deve ter entre 1 e 1000 caracteres.")
    if kind not in ("note","preference"):
        raise ValueError("Tipo de memória inválido.")

def add(root,skill,text,kind="note"):
    _check(text,kind)
    path=_require(root,skill)
    if not status(root,skill)["enabled"]:
        raise ValueError("Memória desativada. Execute memory enable primeiro.")
    with _connect(path,True) as db:
        if not db.execute("SELECT enabled FROM config WHERE id=1").fetchone()[0]:
            raise ValueError("Memória desativada. Execute memory enable primeiro.")
        existing=db.execute("SELECT id FROM entries WHERE text=? AND kind=?",(text,kind)).fetchone()
        if existing:
            return {"id":existing[0],"created":False}
        if db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]>=MAX_ENTRIES:
            raise ValueError("Limite de 1000 registros de memória atingido.")
        cur=db.execute("INSERT INTO entries(text,kind) VALUES (?,?)",(text,kind))
        return {"id":cur.lastrowid,"created":True}

def update(root,skill,entry_id,text,kind="note"):
    _check(text,kind)
    path=_require(root,skill)
    if not path.exists():
        raise ValueError("Memória não encontrada.")
    with _connect(path,True) as db:
        cur=db.execute("UPDATE entries SET text=?, kind=? WHERE id=?",(text,kind,entry_id))
        if not cur.rowcount:
            raise ValueError("Registro não encontrado.")
    return {"id":entry_id,"updated":True}

def entries(root,skill):
    path=_require(root,skill)
    if not path.exists():
        return []
    with _connect(path) as db:
        return [{"id":i,"text":t,"kind":k,"created":c} for i,t,k,c in db.execute("SELECT id,text,kind,created FROM entries ORDER BY id")]

def remove(root,skill,entry_id):
    path=_require(root,skill)
    if not path.exists():
        raise ValueError("Memória não encontrada.")
    with _connect(path,True) as db:
        cur=db.execute("DELETE FROM entries WHERE id=?",(entry_id,))
        if not cur.rowcount:
            raise ValueError("Registro não encontrado.")
    return {"id":entry_id,"removed":True}

def clear(root,skill):
    path=_require(root,skill)
    if not path.exists():
        return {"removed":0}
    with _connect(path,True) as db:
        count=db.execute("DELETE FROM entries").rowcount
    return {"removed":count}

def recall(root,skill,prompt):
    # Não cria estado no disco durante consultas nem usa memória desabilitada.
    if not status(root,skill)["enabled"]:
        return []
    words=set(tokens(prompt))-STOP
    ranked=[]
    for entry in entries(root,skill):
        score=len(words & (set(tokens(entry["text"]))-STOP))
        if score or entry["kind"]=="preference":
            ranked.append((score,entry["id"],entry))
    ranked.sort(key=lambda x:(-x[0],-x[1]))
    # Preferências sem termos em comum podem ser úteis, mas não são evidência factual.
    return [{"id":e["id"],"kind":e["kind"],"text":e["text"]} for _,_,e in ranked[:MAX_RECALL]]
