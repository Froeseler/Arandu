"""Regressões: ingestão grande, OCR incremental, chat com bases isoladas."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from core import knowledge
from skills.interface import server
from fixtures_project import fixture
from test_pdf_reader import pdf_fixture

class LargeSpecialistsTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=fixture(Path(tmp.name))
        for sid,title in (("rescue","Resgate"),("admin","Administração")):
            self.call("create",id=sid,title=title,description=title,instructions="Use exclusivamente as fontes.",ocr=True)
            self.call("ocr_settings",skill=sid,enabled=True,language="eng")
    def call(self,action,**data):
        return server.dispatch(self.root,dict(action=action,**data))
    def put(self,sid,name,raw):
        return server._upload_stream(self.root,sid,name,io.BytesIO(raw),len(raw))
    def test_more_than_100_ocr_pages_and_reuse(self):
        self.put("rescue","scan.pdf",pdf_fixture([""]*125+["RCP significa reanimacao cardiopulmonar."]))
        with patch("core.ocr.engine",return_value="tesseract"), patch("core.ocr.recognize",return_value="Manual de emergencia.") as recognize:
            stats=self.call("index",skill="rescue")
            self.assertEqual(recognize.call_count,125)
            self.assertEqual(stats["pdf_summary"][0]["pages"],126)
            self.put("rescue","extra.txt",b"Protocolo adicional.")
            stats=self.call("index",skill="rescue")
            self.assertEqual(stats["reused_files"],1)
            self.assertEqual(recognize.call_count,125)
        hit=knowledge.retrieve(self.root,"rescue","emergencia")[0]
        self.assertEqual(hit.method,"ocr")
    def test_context_file_and_connected_specialist(self):
        self.put("rescue","medical.pdf",pdf_fixture(["Primeiros socorros emergencia cardiaca", "RCP significa reanimacao cardiopulmonar."]))
        self.put("admin","admin.txt",b"Recursos humanos e pessoal.\nRCP significa relatorio de controle de pessoal.")
        self.call("index",skill="rescue")
        self.call("index",skill="admin")
        context=self.call("context_export",skill="rescue")
        rows=[json.loads(line) for line in Path(context["path"]).read_text().splitlines()]
        self.assertEqual(rows[-1]["page"],2)
        self.assertEqual(rows[-1]["specialist"],"rescue")
        result=self.call("chat",skill="auto",model="demo",prompt="Qual o significado de RCP?",context="Primeiros socorros emergencia cardiaca")
        self.assertEqual(result["routing"]["selected"],"rescue")
        self.assertIn("reanimacao",result["answer"])
        result=self.call("chat",skill="auto",model="demo",prompt="Qual o significado de RCP?")
        self.assertEqual(result["status"],"ambiguous_base")
        result=self.call("chat",skill="auto",model="demo",prompt="qual o significado de ZZZ?")
        self.assertEqual(result["status"],"no_evidence")
    def test_stream_upload_above_previous_limit(self):
        class LargeStream:
            def __init__(self): self.remaining=33*1024*1024; self.first=True
            def read(self,n):
                self.assert_size(n)
                n=min(n,self.remaining)
                if not n:return b""
                self.remaining-=n
                prefix=b"%PDF-1.4\n" if self.first else b""
                self.first=False
                return prefix+b" "*(n-len(prefix))
            @staticmethod
            def assert_size(n):
                if n>1024*1024: raise AssertionError("Leitura grande demais")
        info=server._upload_stream(self.root,"rescue","large.pdf",LargeStream(),33*1024*1024)
        self.assertEqual(info["bytes"],33*1024*1024)
        with self.assertRaises(ValueError):
            server._upload_stream(self.root,"rescue","broken.pdf",io.BytesIO(b"%PDF-"),99)
        source,_=knowledge.knowledge_paths(self.root,"rescue")
        self.assertFalse((source/"broken.pdf").exists())
        self.assertFalse(list(source.glob(".upload-*")))
    def test_index_above_2000_pages(self):
        self.call("ocr_settings",skill="rescue",enabled=False,language="eng")
        self.put("rescue","long.pdf",pdf_fixture(["pagina de teste"]*2000+["Termo exclusivo ultima pagina"]))
        stats=self.call("index",skill="rescue")
        self.assertEqual(stats["pdf_summary"][0]["pages"],2001)
        self.assertEqual(knowledge.retrieve(self.root,"rescue","exclusivo")[0].page,2001)
