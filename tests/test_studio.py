import base64
import http.client
import json
from pathlib import Path
import re
import shutil
import tempfile
import threading
import unittest

from core import studio, skill_package

ROOT=Path(__file__).resolve().parents[1]

class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for name in ("skills","models","config"):
            shutil.copytree(ROOT/name,self.root/name,ignore=shutil.ignore_patterns("knowledge","state","dataset","installed","resources","index","memory",".disabled"))
        self.call("create",id="rescue",title="Rescue",description="Synthetic test",keywords=["rescue"],instructions="Synthetic instructions.")
    def call(self,action,**fields):
        return studio.dispatch(self.root,{"action":action,**fields})
    def test_create_catalog_edit_and_demo(self):
        self.assertIn("rescue",[x["id"] for x in self.call("catalog")["skills"]])
        info=self.call("detail",skill="rescue")
        self.assertTrue(info["editable"])
        from core.routing import choose_skill
        from core.catalog import load_skills
        skills=load_skills(self.root/"skills")
        self.assertTrue(skills["studio"].manual_only)
        self.assertNotEqual(choose_skill("criar skill",skills)[0].id,"studio")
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
    def test_package_excludes_datasets_and_studio_assets(self):
        import zipfile
        self.call("example_add",skill="rescue",split="train",question="test",answer="answer")
        archive=self.root/"r.arandu"
        skill_package.export(self.root,"rescue",archive)
        with zipfile.ZipFile(archive) as z:
            self.assertFalse(any("training" in n or "dataset" in n for n in z.namelist()))
        studiofile=self.root/"studio.arandu"
        skill_package.export(self.root,"studio",studiofile)
        with zipfile.ZipFile(studiofile) as z:
            self.assertEqual(set(z.namelist()),{"manifest.toml","SKILL.md","package.json"})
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
            self.assertEqual(json.loads(data)["network"],"disabled")
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
if __name__=="__main__": unittest.main()
