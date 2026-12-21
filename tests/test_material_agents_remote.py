"""Verificações sintéticas: organização documental e APIs sem rede."""
import json
import os
import unittest
from unittest.mock import Mock, patch

from fixtures_project import project
from core.knowledge import knowledge_paths, material_report
from core.orchestrator import Orchestrator
from core.rag import answer
from core.remote import Remote, PROVIDERS
from core.skill_manager import agent_catalog, set_active


class MaterialAgentTests(unittest.TestCase):
    def setUp(self):
        self.root=project(self)
        folder,_=knowledge_paths(self.root,"documents")
        folder.mkdir(parents=True,exist_ok=True)
        (folder/"private-manual.txt").write_text("A placa azul possui 12 conectores. ABC significa Análise Básica de Circuitos.",encoding="utf-8")
        (folder/"empty.txt").write_text("",encoding="utf-8")
        self.backend=Mock()
        self.app=Orchestrator(self.root,{"openai":self.backend,"ollama":Mock()})

    def test_material_counts(self):
        report=material_report(self.root,"documents")
        self.assertEqual(report["empty_files"],1)
        self.assertEqual(report["definitions"],1)
        self.assertEqual(report["empty_pages"],0)
        self.assertEqual(len(report["files"]),2)

    def test_catalog_scope(self):
        catalog=agent_catalog(self.root)
        self.assertEqual(catalog["scope"],"local")
        self.assertEqual([s["id"] for s in catalog["skills"]],["documents"])
        self.assertIn("--stdin",catalog["skills"][0]["query"]["command"])
        self.assertNotIn("private-manual",json.dumps(catalog))
        set_active(self.root,"documents",False)
        self.assertEqual(agent_catalog(self.root)["skills"],[])

    def test_consent_requires_explicit_specialist(self):
        for skill,consent in (("documents",False),("documents",1),("auto",True)):
            with self.subTest(skill=skill,consent=consent), self.assertRaises(PermissionError):
                answer(self.app,"Quantos conectores possui a placa azul?","openai",skill,self.root,allow_remote=consent)
        self.backend.generate.assert_not_called()

    def test_remote_payload_minimal_and_local_references(self):
        self.backend.generate.side_effect=['{"answer":"Ela possui 12 conectores.","sources":["F1"]}','{"supported":true}']
        result=answer(self.app,"Quantos conectores possui a placa azul?","openai","documents",self.root,allow_remote=True)
        self.assertEqual(result.status,"grounded")
        self.assertEqual(result.retrieval["destination"],"openai")
        self.assertEqual(result.sources[0]["source"],"private-manual.txt")
        for call in self.backend.generate.call_args_list:
            data=json.loads(call.args[2])
            self.assertNotIn("private-manual",call.args[2])
            self.assertNotIn("memoria",data)
            self.assertNotIn("orientacoes_especialista",data)
            self.assertEqual(set(data["fontes"][0]),{"id","text"})


class RemoteTransportTests(unittest.TestCase):
    def test_fixed_provider_endpoints(self):
        cases={
            "openai":("https://api.openai.com/v1/chat/completions",{"choices":[{"message":{"content":"ok"}}]}),
            "anthropic":("https://api.anthropic.com/v1/messages",{"content":[{"type":"text","text":"ok"}]}),
            "gemini":("https://generativelanguage.googleapis.com/v1beta/models/model-1:generateContent",{"candidates":[{"content":{"parts":[{"text":"ok"}]}}]}),
        }
        for provider,(url,response) in cases.items():
            key,model=PROVIDERS[provider]
            with self.subTest(provider=provider),patch.dict(os.environ,{key:"secret-test",model:"model-1"}),patch("core.remote.urllib.request.build_opener") as opener:
                opener.return_value.open.return_value.__enter__.return_value.read.return_value=json.dumps(response).encode()
                self.assertEqual(Remote(provider).generate("ignored","rules","test",response_schema={"type":"object"}),"ok")
                request=opener.return_value.open.call_args.args[0]
                self.assertEqual(request.full_url,url)
                self.assertNotIn(b"secret-test",request.data)
                self.assertTrue(any("secret-test" in v for v in request.headers.values()))
