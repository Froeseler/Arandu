"""Prévia automática, amostragem e confirmação de especialista."""
import http.client
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from fixtures_project import fixture
from test_pdf_reader import pdf_fixture
from skills.interface import profile, server
from core.orchestrator import Orchestrator
from core import ocr

def proposed():
    return {"title":"Atendimento pré-hospitalar","description":"Protocolos de primeiros socorros.",
            "keywords":["ressuscitação","emergência"],"instructions":"Responda com as fontes. Cite a página."}

class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=fixture(Path(self.tmp.name))
        self.backend=Mock()
        self.backend.installed_models.return_value={"qwen2.5:3b"}
        self.backend.generate.return_value=json.dumps(proposed())
        self.app=Orchestrator(self.root,{"ollama":self.backend,"demo":Mock()})

    def test_pdf_sample_and_local_model(self):
        doc=self.root/"manual.pdf"
        doc.write_bytes(pdf_fixture(["atendimento"]*30+["protocolo final"]))
        result=profile.suggest(self.root,[doc],"qwen",ocr_enabled=False,app=self.app)
        self.assertEqual(result["suggestion"]["id"],"atendimento-pre-hospitalar")
        self.assertEqual(result["sampled"][0]["pages"],[1,2,16,31])
        model,system,raw=self.backend.generate.call_args.args
        self.assertEqual(model,"qwen2.5:3b")
        self.assertIn("NÃO CONFIÁVEIS",system)
        self.assertIn("protocolo final",raw)
        self.assertFalse((self.root/"skills"/result["suggestion"]["id"]).exists())

    def test_ocr_sample(self):
        doc=self.root/"scan.pdf"
        doc.write_bytes(pdf_fixture(["","texto nativo"]))
        with patch("core.ocr.engine",return_value="tesseract"),patch("core.ocr.recognize",return_value="Atendimento cardiaco") as run:
            result=profile.suggest(self.root,[doc],"qwen",app=self.app)
        self.assertEqual(result["sampled"][0]["ocr_pages"],[1])
        run.assert_called_once()
        self.assertIn("Atendimento cardiaco",self.backend.generate.call_args.args[2])

    def test_empty_sample_never_calls_llm(self):
        doc=self.root/"empty.pdf";doc.write_bytes(pdf_fixture([""]))
        with self.assertRaisesRegex(ValueError,"texto"):
            profile.suggest(self.root,[doc],"qwen",ocr_enabled=False,app=self.app)
        self.backend.generate.assert_not_called()

    def test_invalid_and_unavailable(self):
        doc=self.root/"text.txt";doc.write_text("Primeiros socorros.")
        self.backend.generate.return_value="not JSON"
        with self.assertRaisesRegex(ValueError,"JSON"):
            profile.suggest(self.root,[doc],"qwen",app=self.app)
        self.backend.reset_mock()
        self.backend.installed_models.return_value=set()
        with self.assertRaisesRegex(ValueError,"instalado"):
            profile.suggest(self.root,[doc],"qwen",app=self.app)
        self.backend.generate.assert_not_called()
        self.assertEqual(profile.slug(self.root,"Interface"),"interface-2")
        self.assertEqual(profile.parse_profile("```json\n"+json.dumps(proposed())+"\n```")["title"],proposed()["title"])

    def test_http_draft_lifecycle(self):
        srv=server.make_server(self.root)
        thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
        try:
            def request(path,body=None,headers=None):
                conn=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=10)
                try:
                    conn.request("GET" if body is None else "POST",path,body,headers or {})
                    response=conn.getresponse()
                    return response.status,response.read()
                finally:conn.close()
            status,html=request("/")
            token=re.search(rb'name="arandu-token" content="([^"]+)"',html)[1].decode()
            headers={"Origin":f"http://127.0.0.1:{srv.server_port}","X-Arandu-Token":token,"Content-Type":"application/json"}
            def api(action,**fields):
                status,data=request("/api",json.dumps(dict(action=action,**fields)),headers)
                return status,json.loads(data)
            _,new=api("draft_begin");draft=new["draft"]
            binary={**headers,"Content-Type":"application/octet-stream","X-Arandu-Draft":draft,"X-Arandu-Name":"manual.pdf"}
            raw=pdf_fixture(["Primeiros socorros"])
            self.assertEqual(request("/preview-upload",raw,{**binary,"X-Arandu-Token":"bad"})[0],403)
            self.assertEqual(request("/preview-upload",raw,{**binary,"X-Arandu-Name":"../evil.pdf"})[0],400)
            self.assertEqual(request("/preview-upload",raw,binary)[0],200)
            with patch("skills.interface.profile.Orchestrator",return_value=self.app):
                status,data=api("draft_analyze",draft=draft,model="qwen",ocr=False)
            self.assertEqual(status,200,data)
            fields=data["suggestion"];sid=fields["id"]
            self.assertFalse((self.root/"skills"/sid).exists())
            fields["description"]="Descrição revisada pelo usuário."
            status,result=api("create",draft=draft,ocr=False,**fields)
            self.assertEqual(status,200,result)
            self.assertEqual((self.root/"skills"/sid/"knowledge/manual.pdf").read_bytes(),raw)
            self.assertEqual(server.detail(self.root,sid)["skill"]["description"],fields["description"])
            self.assertEqual(api("draft_discard",draft=draft)[0],400)
            _,new=api("draft_begin")
            self.assertEqual(request("/preview-upload",raw,{**binary,"X-Arandu-Draft":new["draft"]})[0],200)
            self.assertEqual(api("draft_discard",draft=new["draft"])[0],200)
            self.assertEqual(api("draft_analyze",draft=new["draft"],model="qwen")[0],400)
        finally:
            srv.shutdown();srv.server_close();thread.join()
        self.assertFalse(list((self.root/"data").glob(".preview-*")))
