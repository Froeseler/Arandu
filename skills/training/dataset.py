"""Curadoria e snapshots locais por Super Skill."""
import json
import secrets
import sqlite3
import tempfile
from pathlib import Path
from contextlib import closing
from core.catalog import load_skills
from core.skill_storage import folder, under

MAX_EXAMPLES=1000

def text(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or "\x00" in value:
        raise ValueError("Campo obrigatório ausente ou inválido.")
    return value.strip()

def _skill(root,sid):
    skill=load_skills(root/"skills").get(sid)
    if skill is None or skill.permissions:
        raise PermissionError("Super Skill não encontrada ou não autorizada.")
    return skill

def _dbpath(root,sid):
    _skill(root,sid)
    local=folder(root,sid)
    return under(root.resolve(),local/"state"/"training.sqlite3")

def _examples(root,sid):
    dbpath=_dbpath(root,sid)
    if not dbpath.exists():
        return []
    with closing(sqlite3.connect(dbpath.as_uri()+"?mode=ro",uri=True)) as db:
        entries = [dict(zip(("id","split","question","answer"),row)) for row in
                   db.execute("SELECT id,split,question,answer FROM examples ORDER BY id LIMIT ?",(MAX_EXAMPLES,))]
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='origins'").fetchone():
            origins = dict(db.execute("SELECT example_id,provenance FROM origins"))
            for entry in entries:
                if entry["id"] in origins:
                    entry["provenance"] = json.loads(origins[entry["id"]])
        return entries

def _change_example(root,sid,data,remove=False,*,origin=None):
    path=_dbpath(root,sid)
    if remove:
        if type(data.get("id")) is not int or not path.is_file():
            raise ValueError("Exemplo inexistente.")
    else:
        q=text(data.get("question"),4000)
        a=text(data.get("answer"),8000)
        split=data.get("split")
        if split not in ("train","validation"):
            raise ValueError("Selecione treinamento ou validação.")
    path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS examples(id INTEGER PRIMARY KEY, split TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL, question_key TEXT NOT NULL UNIQUE)")
        db.execute("CREATE TABLE IF NOT EXISTS origins(example_id INTEGER PRIMARY KEY, provenance TEXT NOT NULL)")
        if remove:
            if not db.execute("DELETE FROM examples WHERE id=?",(data["id"],)).rowcount:
                raise ValueError("Exemplo inexistente.")
            db.execute("DELETE FROM origins WHERE example_id=?",(data["id"],))
        else:
            if db.execute("SELECT count(*) FROM examples").fetchone()[0]>=MAX_EXAMPLES:
                raise ValueError("Limite de exemplos atingido.")
            key=" ".join(q.casefold().split())
            try:
                cursor=db.execute("INSERT INTO examples(split,question,answer,question_key) VALUES(?,?,?,?)",(split,q,a,key))
                if origin is not None:
                    db.execute("INSERT INTO origins VALUES(?,?)",(cursor.lastrowid,json.dumps(origin,ensure_ascii=False)))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Pergunta duplicada; evite repetir exemplos entre treinamento e validação.") from exc

def _export_dataset(root,sid):
    skill=_skill(root,sid)
    entries=_examples(root,sid)
    if any("provenance" in e for e in entries):
        from core.knowledge import ensure_index, knowledge_paths
        ensure_index(root,sid)
        _,index=knowledge_paths(root,sid)
        with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
            current=db.execute("SELECT fingerprint FROM index_meta WHERE id=1").fetchone()[0]
        if any(e.get("provenance",{}).get("fingerprint",current)!=current for e in entries):
            raise ValueError("Há exemplos documentais de um índice antigo. Remova-os e revise novas sugestões antes de exportar.")
    counts={split:sum(e["split"]==split for e in entries) for split in ("train","validation")}
    if not all(counts.values()):
        raise ValueError("Adicione pelo menos um exemplo em cada conjunto antes de exportar (não é critério de qualidade).")
    dest=under(root.resolve(),folder(root,sid)/"dataset")
    dest.mkdir(exist_ok=True)
    # Uma exportação nova não substitui snapshots anteriores.
    with tempfile.TemporaryDirectory(prefix=".export-",dir=dest) as temp:
        staging=Path(temp)/"snapshot"
        staging.mkdir()
        for split in counts:
            with (staging/(split+".jsonl")).open("w",encoding="utf-8") as out:
                for e in entries:
                    if e["split"]==split:
                        messages=[{"role":"system","content":skill.instructions},
                                  {"role":"user","content":e["question"]},{"role":"assistant","content":e["answer"]}]
                        row={"messages":messages}
                        if "provenance" in e: row["provenance"]=e["provenance"]
                        out.write(json.dumps(row,ensure_ascii=False)+"\n")
        token="snapshot-"+secrets.token_hex(8)
        staging.rename(dest/token)
    return {"directory":str(dest/token),"counts":counts,"trained":False}


def _proposal(row, fingerprint):
    rid, acronym, expansion, source, page, first, last, excerpt, method, digest = row
    return {"rowid":rid,"question":f"Qual o significado de {acronym}?","answer":expansion,
            "provenance":{"fingerprint":fingerprint,"source":source,"page":page,
                          "first_line":first,"last_line":last,"excerpt":excerpt,"method":method,
                          "digest":digest}}

# Somente uma expansão normalizada por sigla no acervo inteiro.
_PROPOSAL_QUERY = """SELECT t.rowid,t.acronym,t.expansion,t.source,t.page,t.first_line,t.last_line,t.excerpt,t.method,d.digest
FROM terminology t JOIN documents d ON t.source=d.source
JOIN (SELECT acronym,MIN(rowid) AS selected FROM terminology GROUP BY acronym HAVING COUNT(DISTINCT normalized)=1) g
ON t.rowid=g.selected"""

def _proposal_index(root,sid):
    from core.knowledge import ensure_index, knowledge_paths
    _skill(root,sid)
    ensure_index(root,sid)
    return knowledge_paths(root,sid)[1]

def proposals(root,sid):
    """Sugestões de definições explícitas; nenhuma chamada de LLM ou gravação no dataset."""
    index=_proposal_index(root,sid)
    existing={" ".join(e["question"].casefold().split()) for e in _examples(root,sid)}
    with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
        fingerprint=db.execute("SELECT fingerprint FROM index_meta WHERE id=1").fetchone()[0]
        result=[]
        for row in db.execute(_PROPOSAL_QUERY+" ORDER BY t.acronym"):
            item=_proposal(row,fingerprint)
            if item["question"].casefold() not in existing:
                result.append(item)
                if len(result)>=30: break
    return result

def accept_proposal(root,sid,data):
    """Reconstrói a resposta pelo índice atual; nunca confia no texto enviado pelo navegador."""
    if data.get("confirm") is not True or type(data.get("rowid")) is not int:
        raise ValueError("Confirme a revisão da sugestão documental.")
    index=_proposal_index(root,sid)
    with closing(sqlite3.connect(index.as_uri()+"?mode=ro",uri=True)) as db:
        fingerprint=db.execute("SELECT fingerprint FROM index_meta WHERE id=1").fetchone()[0]
        if data.get("fingerprint")!=fingerprint:
            raise ValueError("Acervo alterado. Gere novas sugestões para revisar.")
        row=db.execute(_PROPOSAL_QUERY+" WHERE t.rowid=?",(data["rowid"],)).fetchone()
        if not row:
            raise ValueError("Sugestão inexistente ou conflitante.")
        item=_proposal(row,fingerprint)
    _change_example(root,sid,{"question":item["question"],"answer":item["answer"],"split":data.get("split")},
                    origin=item["provenance"])
