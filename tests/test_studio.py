from fixtures_project import fixture
import base64
import http.client
import json
from pathlib import Path
import re
import shutil
import tempfile
import threading
import unittest

from skills.interface import server as studio
from core import skill_manager

ROOT=Path(__file__).resolve().parents[1]

class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        fixture(self.root)
        self.call("create",id="rescue",title="Rescue",description="Synthetic test",keywords=["rescue"],instructions="Synthetic instructions.")
    def call(self,action,**fields):
        return studio.dispatch(self.root,{"action":action,**fields})
    def test_training_retired_but_curated_data_preserved(self):
        legacy=self.root/"skills"/"training"
        legacy.mkdir()
        (legacy/"manifest.toml").write_text('schema_version=1\nid="training"\ntitle="Legacy"\n')
        (legacy/"SKILL.md").write_text("Legacy reference")
        (legacy/"private-marker.txt").write_text("Synthetic private data")
        self.assertNotIn("training",[s["id"] for s in self.call("catalog")["skills"]])
        for action in ("trainer_start", "trainer_status", "trainer_cancel", "trainer_hardware"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.call(action,skill="rescue",confirm=True)
        self.call("example_add",skill="rescue",split="train",question="Synthetic question",answer="Synthetic answer")
        self.assertEqual(self.call("detail",skill="rescue")["examples"][0]["answer"],"Synthetic answer")
        self.assertTrue((self.root/"skills/rescue/state/training.sqlite3").is_file())
        self.assertEqual((legacy/"private-marker.txt").read_text(),"Synthetic private data")
        html=(ROOT/"skills/interface/index.html").read_text()
        self.assertIn('data-tab="curation"',html)
        self.assertNotIn('id="trainer-form"',html)
    def test_create_catalog_edit_and_demo(self):
        self.assertIn("rescue",[x["id"] for x in self.call("catalog")["skills"]])
        info=self.call("detail",skill="rescue")
        self.assertTrue(info["editable"])
        from core.routing import choose_skill
        from core.catalog import load_skills
        skills=load_skills(self.root/"skills")
        self.assertNotIn("training",skills)
        self.assertTrue(skills["preprocessing"].manual_only)
        self.assertNotEqual(choose_skill("criar skill",skills)[0].id,"training")
        self.assertEqual(info["skill"]["keywords"],("rescue",))
        self.call("instructions",skill="rescue",instructions="Revised synthetic instructions.")
        self.assertIn("Revised",self.call("detail",skill="rescue")["skill"]["instructions"])
        with self.assertRaises(PermissionError):
            self.call("instructions",skill="documents",instructions="unauthorized changes")
        output=self.call("test",skill="rescue",prompt="test",model="demo",mode="instructions")
        self.assertIn("DEMO",output["answer"])
    def test_upload_index_and_definition(self):
        raw=base64.b64encode(b"RCP: Recurso de Controle de Projeto\n").decode()
        self.call("upload",skill="rescue",name="test.txt",content=raw)
        self.assertEqual(len(self.call("detail",skill="rescue")["documents"]),1)
        self.call("index",skill="rescue")
        self.assertEqual(self.call("detail",skill="rescue")["index"]["index_state"],"current")
        answer=self.call("test",skill="rescue",prompt="Qual o significado de RCP?",model="demo",mode="rag")
        self.assertIn("Recurso de Controle de Projeto",answer["answer"])
        for name in ("../bad.txt","bad\\path.txt","evil.py","TEST.txt","CON.txt"):
            with self.subTest(name=name),self.assertRaises(ValueError):
                self.call("upload",skill="rescue",name=name,content=raw)
    def test_edit_specialist_preserves_knowledge(self):
        from core.knowledge import knowledge_paths
        raw=base64.b64encode(b"RCP: Recurso de Controle de Projeto").decode()
        self.call("upload",skill="rescue",name="source.txt",content=raw)
        self.call("index",skill="rescue")
        source,index=knowledge_paths(self.root,"rescue")
        before=index.read_bytes()
        updated=self.call("edit",skill="rescue",title="Revised specialist",description="Revised description",keywords=["updated"],instructions="Revised instructions.")
        self.assertEqual(updated["skill"]["id"],"rescue")
        self.assertEqual(updated["skill"]["title"],"Revised specialist")
        self.assertEqual(updated["skill"]["description"],"Revised description")
        self.assertEqual(updated["skill"]["keywords"],("updated",))
        self.assertEqual(updated["skill"]["instructions"],"Revised instructions.")
        self.assertEqual(updated["index"]["index_state"],"current")
        self.assertEqual(index.read_bytes(),before)
        self.assertEqual((source/"source.txt").read_bytes(),base64.b64decode(raw))
        for skill,fields in (("interface",{}),("rescue",{"id":"different"})):
            with self.assertRaises((PermissionError,ValueError)):
                self.call("edit",skill=skill,title="Invalid",description="Invalid",keywords=[],instructions="Invalid",**fields)

    def test_examples_and_dataset(self):
        with self.assertRaises(ValueError):
            self.call("dataset_export",skill="rescue")
        self.call("example_add",skill="rescue",split="train",question="What is X?",answer="Synthetic example.")
        with self.assertRaises(ValueError):
            self.call("example_add",skill="rescue",split="validation",question=" what IS x? ",answer="Duplicated.")
        self.call("example_add",skill="rescue",split="validation",question="What is Y?",answer="Synthetic validation.")
        first=self.call("dataset_export",skill="rescue")
        second=self.call("dataset_export",skill="rescue")
        self.assertNotEqual(first["directory"],second["directory"])
        self.assertFalse(first["trained"])
        for split in ("train","validation"):
            record=json.loads((Path(first["directory"])/(split+".jsonl")).read_text())
            self.assertEqual([m["role"] for m in record["messages"]],["system","user","assistant"])
        ex=self.call("detail",skill="rescue")["examples"][0]
        self.call("example_remove",skill="rescue",id=ex["id"])
        self.assertEqual(len(self.call("detail",skill="rescue")["examples"]),1)
        self.assertTrue(Path(first["directory"]).exists())
    def test_http_security_and_api(self):
        server=studio.make_server(self.root)
        self.assertEqual(server.server_address[0],"127.0.0.1")
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            host=f"127.0.0.1:{server.server_port}"
            def request(method,path,body=None,headers=None):
                conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                try:
                    conn.request(method,path,body,headers or {})
                    resp=conn.getresponse()
                    return resp.status,resp.read(),dict(resp.getheaders())
                finally: conn.close()
            status,html,headers=request("GET","/")
            self.assertEqual(status,200)
            self.assertIn(b'id="ui-language"',html)
            self.assertEqual(request("GET","/i18n.js")[0],200)
            self.assertIn(b'href="/tools/typing/"',html)
            status,tool_html,tool_headers=request("GET","/tools/typing/")
            self.assertEqual(status,200)
            self.assertIn(b"Arandu",tool_html)
            self.assertNotIn(b"arandu-token",tool_html)
            self.assertIn("connect-src 'none'",tool_headers["Content-Security-Policy"])
            for name, mime in (("app.js","text/javascript"),("style.css","text/css"),("index.html","text/html")):
                status,_,headers=request("GET","/tools/typing/"+name)
                self.assertEqual(status,200)
                self.assertIn(mime,headers["Content-Type"])
            for path in ("/tools/typing/../server.py","/tools/typing/%2e%2e/server.py","/tools/typing/private.json"):
                self.assertEqual(request("GET",path)[0],404)
            self.assertEqual(request("GET","/tools/typing/",headers={"Host":"evil.test"})[0],403)

            self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
            token=re.search(rb'name="arandu-token" content="([^"]+)"',html)[1].decode()
            self.assertNotEqual(token,"__STUDIO_TOKEN__")
            self.assertEqual(request("GET","/",headers={"Host":"evil.test"})[0],403)
            self.assertEqual(request("GET","/../data/identity.pem")[0],404)
            body=json.dumps({"action":"catalog"})
            h={"Content-Type":"application/json","Origin":"http://"+host,"X-Arandu-Token":token}
            self.assertEqual(request("POST","/api",body,{"Content-Type":"application/json"})[0],403)
            self.assertEqual(request("POST","/api",body,{**h,"Origin":"https://evil.test"})[0],403)
            self.assertEqual(request("POST","/api",body,{**h,"X-Arandu-Token":"bad"})[0],403)
            status,data,_=request("POST","/api",body,h)
            self.assertEqual(status,200)
            self.assertIn("skills",json.loads(data))
            binary={**h,"Content-Type":"application/octet-stream","X-Arandu-Skill":"rescue","X-Arandu-Name":"http.txt"}
            self.assertEqual(request("POST","/upload",b"Documento de teste.",binary)[0],200)
            self.assertEqual(request("POST","/upload",b"Documento de teste.",{**binary,"X-Arandu-Token":"bad"})[0],403)
            self.assertEqual((self.root/"skills/rescue/knowledge/http.txt").read_bytes(),b"Documento de teste.")
            self.assertEqual(request("POST","/api",json.dumps({"action":"index_progress"}),h)[0],200)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
if __name__=="__main__": unittest.main()
