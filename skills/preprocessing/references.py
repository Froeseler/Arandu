"""Metadados bibliográficos confirmados pelo operador, vinculados ao hash do documento."""
import sqlite3
from contextlib import closing
from core.knowledge import ensure_index, knowledge_paths
from core.skill_storage import under

FIELDS={"author":500,"title":500,"year":4,"edition":60,"place":120,"publisher":200,"citation_author":200}

def _path(root,skill):
    return under(root.resolve(),knowledge_paths(root,skill)[1].parent/"references.sqlite3")

def _digest(root,skill,source):
    ensure_index(root,skill)
    _,index=knowledge_paths(root,skill)
    with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
        row=db.execute("SELECT digest FROM documents WHERE source=?",(source,)).fetchone()
        if not row: raise ValueError("Documento não localizado.")
        return row[0]

def read(root,skill,source):
    digest=_digest(root,skill,source)
    return _read(root,skill,source,digest)

def _read(root,skill,source,digest):
    path=_path(root,skill)
    if not path.is_file(): return {}
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        row=db.execute("SELECT author,title,year,edition,place,publisher,citation_author FROM refs WHERE source=? AND digest=?",(source,digest)).fetchone()
        return dict(zip(FIELDS,row)) if row else {}

def save(root,skill,source,data):
    if data.get("confirm") is not True: raise ValueError("Confirme os metadados do documento original.")
    values={}
    for field,limit in FIELDS.items():
        value=data.get(field,"")
        if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 for c in value):
            raise ValueError("Metadado bibliográfico inválido.")
        values[field]=value.strip()
    if values["year"] and not (len(values["year"])==4 and values["year"].isascii() and values["year"].isdigit()):
        raise ValueError("Informe o ano com quatro dígitos ou deixe em branco.")
    digest=_digest(root,skill,source)
    path=_path(root,skill)
    path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS refs(source TEXT PRIMARY KEY,digest TEXT,author TEXT,title TEXT,year TEXT,edition TEXT,place TEXT,publisher TEXT,citation_author TEXT)")
        db.execute("INSERT OR REPLACE INTO refs VALUES(?,?,?,?,?,?,?,?,?)",(source,digest,*values.values()))
    return values

def enrich(root,skill,sources):
    """Sem inventar autoria, data, paginação impressa ou tipo documental."""
    path=_path(root,skill)
    if not sources or not path.is_file(): return sources
    _,index=knowledge_paths(root,skill)
    with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
        cache={}
        for source in sources:
            name=source["source"]
            if name not in cache:
                row=db.execute("SELECT digest FROM documents WHERE source=?",(name,)).fetchone()
                cache[name]=_read(root,skill,name,row[0]) if row else {}
            m=cache[name]
            if not m or not any(m.values()): continue
            # Formato bibliográfico básico, não certificação automática da ABNT.
            chunks=[m["author"],m["title"],m["edition"]]
            imprint=": ".join(v for v in (m["place"],m["publisher"]) if v)
            if m["year"]: imprint=", ".join(v for v in (imprint,m["year"]) if v)
            if imprint: chunks.append(imprint)
            source["bibliography"]=". ".join(v.rstrip(".") for v in chunks if v)+"."
            source["bibliography_complete"]=all(m[k] for k in ("author","title","year","place","publisher"))
            if m["citation_author"] and m["year"]:
                source["citation"]=f'({m["citation_author"]}, {m["year"]})'
    return sources
