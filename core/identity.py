"""Identidade Ed25519 local e política explícita de confiança em assinantes."""
import base64
import binascii
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

from .skill_storage import under

DOMAIN = b"Arandu skill package v2\x00"
FINGERPRINT = re.compile(r"[0-9a-f]{64}")

def _crypto():
    # Docker demo não carrega bibliotecas de criptografia até serem necessárias.
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
        from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    except ImportError as exc:
        raise RuntimeError("Criptografia indisponível. Execute uv sync --locked.") from exc
    return serialization, Ed25519PrivateKey, Ed25519PublicKey, InvalidSignature, UnsupportedAlgorithm

def _path(root, name):
    root=root.resolve()
    return under(root,root/"data"/name)

def fingerprint(raw):
    if len(raw)!=32:
        raise ValueError("Chave pública Ed25519 inválida.")
    return hashlib.sha256(raw).hexdigest()

def _hex(value):
    if not isinstance(value,str) or not FINGERPRINT.fullmatch(value.lower()):
        raise ValueError("Fingerprint deve ser SHA-256 hexadecimal de 64 caracteres.")
    return value.lower()

def _b64(raw):
    return base64.b64encode(raw).decode("ascii")

def _decode(value,size):
    if not isinstance(value,str) or len(value)>128:
        raise ValueError("Codificação de assinatura inválida.")
    try:
        raw=base64.b64decode(value,validate=True)
    except (binascii.Error,ValueError) as exc:
        raise ValueError("Codificação de assinatura inválida.") from exc
    if len(raw)!=size or _b64(raw)!=value:
        raise ValueError("Tamanho ou codificação de assinatura inválidos.")
    return raw

def _raw_public(key):
    serialization,*_ = _crypto()
    return key.public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw)

def _write_new(path,data,mode=0o600):
    # O_EXCL evita substituir uma identidade existente.
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,mode)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data)
    except BaseException:
        path.unlink(missing_ok=True)
        raise

def generate(root,password):
    if not isinstance(password,bytes) or not 12<=len(password)<=1024:
        raise ValueError("Escolha uma senha de pelo menos 12 bytes (máximo 1024).")
    serialization,Private,_,_,_=_crypto()
    path=_path(root,"identity.pem")
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        raise ValueError("Já existe uma identidade; não será sobrescrita.")
    key=Private.generate()
    data=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                           serialization.BestAvailableEncryption(password))
    _write_new(path,data)
    return {"algorithm":"Ed25519","fingerprint":fingerprint(_raw_public(key.public_key())),
            "created":True,"encrypted":True}

def load_private(root,password):
    serialization,Private,_,_,Unsupported=_crypto()
    if not isinstance(password,bytes) or not password:
        raise ValueError("Informe a senha da identidade.")
    path=_path(root,"identity.pem")
    if not path.is_file():
        raise ValueError("Identidade local inexistente. Execute identity init.")
    try:
        with path.open("rb") as stream:
            data=stream.read(16385)
        if len(data)>16384 or not data.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----"):
            raise ValueError("Formato de chave privada inválido.")
        key=serialization.load_pem_private_key(data,password=password)
    except (ValueError,TypeError,Unsupported) as exc:
        raise ValueError("Senha incorreta ou identidade inválida.") from exc
    if not isinstance(key,Private):
        raise ValueError("Identidade não é Ed25519.")
    return key

def export_public(root,destination,password):
    serialization,*_=_crypto()
    key=load_private(root,password).public_key()
    path=Path(destination)
    if not path.name.endswith(".pub"):
        raise ValueError("Use uma extensão .pub para a chave pública.")
    if path.exists() or path.is_symlink():
        raise ValueError("Destino da chave pública já existe.")
    _write_new(path,key.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo),0o644)
    return {"path":str(path),"fingerprint":fingerprint(_raw_public(key)),"algorithm":"Ed25519"}

def _read_public(path):
    serialization,_,Public,_,Unsupported=_crypto()
    with Path(path).open("rb") as stream:
        data=stream.read(8193)
    if len(data)>8192:
        raise ValueError("Chave pública grande demais.")
    try:
        key=serialization.load_pem_public_key(data)
    except (ValueError,TypeError,Unsupported) as exc:
        raise ValueError("Chave pública inválida.") from exc
    if not isinstance(key,Public):
        raise ValueError("A chave pública deve ser Ed25519.")
    return _raw_public(key)

def _canonical(meta):
    try:
        return DOMAIN+json.dumps(meta,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False).encode("ascii")
    except (TypeError,ValueError) as exc:
        raise ValueError("Metadados de assinatura inválidos.") from exc

def sign(root,meta,password):
    key=load_private(root,password)
    raw=_raw_public(key.public_key())
    body={**meta,"format":2,"signer":{"algorithm":"Ed25519","public_key":_b64(raw),"fingerprint":fingerprint(raw)}}
    return {**body,"signature":_b64(key.sign(_canonical(body)))}

def verify(meta):
    serialization,_,Public,InvalidSignature,_=_crypto()
    signer=meta.get("signer")
    if not isinstance(signer,dict) or set(signer)!={"algorithm","public_key","fingerprint"} or signer["algorithm"]!="Ed25519":
        raise ValueError("Assinante ou algoritmo inválido.")
    raw=_decode(signer["public_key"],32)
    fp=fingerprint(raw)
    if signer["fingerprint"]!=fp:
        raise ValueError("Fingerprint do assinante não corresponde à sua chave.")
    signature=_decode(meta.get("signature"),64)
    body={k:v for k,v in meta.items() if k!="signature"}
    try:
        Public.from_public_bytes(raw).verify(signature,_canonical(body))
    except (InvalidSignature,ValueError) as exc:
        raise ValueError("Assinatura Ed25519 inválida.") from exc
    return fp,raw

@contextmanager
def _trust_db(root,write=False):
    path=_path(root,"publishers.sqlite3")
    try:
        if write:
            path.parent.mkdir(parents=True,exist_ok=True)
            db=sqlite3.connect(path)
        else:
            db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
        with closing(db),db:
            if write:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS publishers(fingerprint TEXT PRIMARY KEY, public_key BLOB, label TEXT NOT NULL, revoked INTEGER NOT NULL CHECK(revoked IN(0,1)))")
            yield db
    except sqlite3.Error as exc:
        raise RuntimeError("Falha no registro local de confiança.") from exc

def trust(root,public_file,expected,label):
    raw=_read_public(public_file)
    fp=fingerprint(raw)
    if _hex(expected)!=fp:
        raise ValueError("Fingerprint informado não corresponde à chave pública.")
    if not isinstance(label,str) or not label.strip() or len(label)>200 or any(ord(c)<32 for c in label):
        raise ValueError("Informe um rótulo de assinante válido.")
    with _trust_db(root,True) as db:
        row=db.execute("SELECT public_key,revoked FROM publishers WHERE fingerprint=?",(fp,)).fetchone()
        if row and (row[1] or row[0]!=raw):
            raise PermissionError("Chave revogada ou registro inconsistente.")
        db.execute("INSERT INTO publishers VALUES(?,?,?,0) ON CONFLICT(fingerprint) DO UPDATE SET label=excluded.label",(fp,raw,label))
    return {"fingerprint":fp,"label":label,"trusted":True}

def revoke(root,fp):
    fp=_hex(fp)
    with _trust_db(root,True) as db:
        db.execute("INSERT INTO publishers VALUES(?,NULL,'',1) ON CONFLICT(fingerprint) DO UPDATE SET revoked=1",(fp,))
    return {"fingerprint":fp,"revoked":True}

def list_publishers(root):
    if not _path(root,"publishers.sqlite3").exists():
        return []
    with _trust_db(root) as db:
        return [{"fingerprint":fp,"label":label,"revoked":bool(revoked)} for fp,label,revoked in
                db.execute("SELECT fingerprint,label,revoked FROM publishers ORDER BY fingerprint")]

def status(root,fp,raw):
    if root is None or not _path(root,"publishers.sqlite3").exists():
        return "untrusted",None
    with _trust_db(root) as db:
        row=db.execute("SELECT public_key,label,revoked FROM publishers WHERE fingerprint=?",(fp,)).fetchone()
    if row is None: return "untrusted",None
    if row[2]: return "revoked",row[1]
    if row[0]!=raw: raise RuntimeError("Registro de confiança inconsistente.")
    return "trusted",row[1]

def package_status(root,meta):
    if meta["format"]==1:
        return {"signature_status":"unsigned","signature_valid":False,"trusted_signer":False,"authenticated":False}
    fp,raw=verify(meta)
    state,label=status(root,fp,raw)
    return {"signature_status":state,"signature_valid":True,"trusted_signer":state=="trusted",
            "authenticated":state=="trusted","signer_fingerprint":fp,"signer_label":label}
