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
        return [dict(zip(("id","split","question","answer"),row)) for row in
                db.execute("SELECT id,split,question,answer FROM examples ORDER BY id LIMIT ?",(MAX_EXAMPLES,))]

def _change_example(root,sid,data,remove=False):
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
        if remove:
            if not db.execute("DELETE FROM examples WHERE id=?",(data["id"],)).rowcount:
                raise ValueError("Exemplo inexistente.")
        else:
            if db.execute("SELECT count(*) FROM examples").fetchone()[0]>=MAX_EXAMPLES:
                raise ValueError("Limite de exemplos atingido.")
            key=" ".join(q.casefold().split())
            try:
                db.execute("INSERT INTO examples(split,question,answer,question_key) VALUES(?,?,?,?)",(split,q,a,key))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Pergunta duplicada; evite repetir exemplos entre treinamento e validação.") from exc

def _export_dataset(root,sid):
    skill=_skill(root,sid)
    entries=_examples(root,sid)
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
                        out.write(json.dumps({"messages":messages},ensure_ascii=False)+"\n")
        token="snapshot-"+secrets.token_hex(8)
        staging.rename(dest/token)
    return {"directory":str(dest/token),"counts":counts,"trained":False}
