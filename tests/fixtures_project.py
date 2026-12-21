"""Cria projetos de teste isolados, incluindo especialista documental sintético."""
from pathlib import Path
import shutil
import tempfile

ROOT=Path(__file__).resolve().parents[1]

def fixture(root):
    for name in ("models","config"):
        shutil.copytree(ROOT/name,root/name,ignore=shutil.ignore_patterns("weights"),dirs_exist_ok=True)
    for name in ("interface","training","preprocessing"):
        shutil.copytree(ROOT/"skills"/name,root/"skills"/name,
          ignore=shutil.ignore_patterns("knowledge","state","dataset","adapter","resources","index","memory",".disabled","__pycache__",".venv","models"),dirs_exist_ok=True)
    shutil.copytree(ROOT/"tests/fixtures/documents",root/"skills/documents",dirs_exist_ok=True)
    return root

def project(test):
    tmp=tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    return fixture(Path(tmp.name))
