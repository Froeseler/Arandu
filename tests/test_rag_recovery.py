"""Recuperação em duas rodadas com documentos sintéticos e modelos simulados."""
import json
import unittest
from unittest.mock import Mock
from fixtures_project import project
from core.knowledge import knowledge_paths
from core.orchestrator import Orchestrator
from core.rag import answer

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root=project(self)
        self.folder,_=knowledge_paths(self.root,"documents")
        self.folder.mkdir(parents=True,exist_ok=True)
        # Termos parecidos, situações diferentes. O primeiro tem melhor cobertura lexical.
        (self.folder/"a-ruido.txt").write_text("Placa azul: conectores para diagnóstico durante manutenção. Possui 3 conectores de teste.",encoding="utf8")
        (self.folder/"b-alvo.txt").write_text("Unidade celeste em teste de inicialização: possui 8 portas de serviço.",encoding="utf8")
        self.backend=Mock()
        self.app=Orchestrator(self.root,{"ollama":self.backend,"openai":self.backend})
        self.question="Quantos conectores possui a placa azul na inicialização?"
    def ask(self,**kw):
        return answer(self.app,self.question,"qwen","documents",self.root,limit=1,**kw)

    def test_rejected_wrong_section_retrieves_new_source(self):
        self.backend.generate.side_effect=[
            '{"answer":"Possui 3 conectores.","sources":["F1"]}',
            '{"supported":false}',
            '{"queries":["unidade celeste teste inicialização portas"],"keep":[]}',
            '{"answer":"Na inicialização, possui 8 portas de serviço.","sources":["F1"]}',
            '{"supported":true}']
        result=self.ask()
        self.assertEqual(result.status,"grounded")
        self.assertEqual(result.sources[0]["source"],"b-alvo.txt")
        self.assertIn("8 portas",result.answer)
        self.assertTrue(result.retrieval["recovery_succeeded"])
        self.assertGreater(result.retrieval["recovery_new_passages"],0)
        self.assertEqual(self.backend.generate.call_count,5)
        self.assertNotIn("Possui 3 conectores.",self.backend.generate.call_args_list[3].args[2])
        self.assertIn("Segunda rodada",self.backend.generate.call_args_list[3].args[1])

    def test_insufficient_recovers_with_new_search(self):
        self.backend.generate.side_effect=[
            '{"answer":"","sources":[]}',
            '{"queries":["unidade celeste inicialização portas"],"keep":[]}',
            '{"answer":"Possui 8 portas de serviço.","sources":["F1"]}',
            '{"supported":true}']
        self.assertTrue(self.ask().retrieval["recovery_succeeded"])

    def test_second_answer_still_rejected_and_no_inline_excerpt(self):
        self.backend.generate.side_effect=[
            '{"answer":"Possui 3 conectores.","sources":["F1"]}',
            '{"supported":false}',
            '{"queries":[],"keep":[]}',
            '{"answer":"Possui 99 unidades.","sources":["F1"]}']
        result=self.ask()
        self.assertNotEqual(result.status,"grounded")
        self.assertFalse(result.retrieval["recovery_succeeded"])
        self.assertNotIn("99 unidades",result.answer)
        self.assertNotIn("3 conectores",result.answer)
        self.assertTrue(result.sources)
        self.assertEqual(self.backend.generate.call_count,4)

    def test_invalid_diagnostic_does_not_inject_instructions(self):
        self.backend.generate.side_effect=[
            '{"answer":"","sources":[]}',
            '{"queries":["x"],"keep":["F999"]}',
            '{"answer":"","sources":[]}']
        result=self.ask()
        self.assertEqual(result.retrieval["recovery_queries"],0)
        self.assertEqual(result.status,"insufficient")
        self.assertFalse(result.retrieval["recovery_succeeded"])

    def test_remote_consent_and_minimal_payload_in_every_round(self):
        self.backend.generate.side_effect=[
            '{"answer":"Possui 3 conectores.","sources":["F1"]}',
            '{"supported":false}',
            '{"queries":["unidade celeste inicialização portas"],"keep":[]}',
            '{"answer":"Possui 8 portas de serviço.","sources":["F1"]}',
            '{"supported":true}']
        with self.assertRaises(PermissionError):
            answer(self.app,self.question,"openai","documents",self.root,limit=1)
        self.backend.generate.assert_not_called()
        r=answer(self.app,self.question,"openai","documents",self.root,limit=1,allow_remote=True)
        self.assertTrue(r.retrieval["recovery_succeeded"])
        for call in self.backend.generate.call_args_list:
            fields=json.loads(call.args[2])
            self.assertTrue(all(set(src)=={"id","text"} for src in fields["fontes"]))
            self.assertNotIn("memoria",fields)
            self.assertNotIn("a-ruido.txt",call.args[2])
            self.assertNotIn("b-alvo.txt",call.args[2])

    def test_offline_generation_bounded(self):
        self.backend.generate.side_effect=RuntimeError("offline")
        r=self.ask()
        self.assertFalse(r.retrieval.get("recovery_attempted",False))
        self.assertEqual(self.backend.generate.call_count,2)
