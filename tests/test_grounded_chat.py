"""Síntese natural com evidência local, sem modelo real nem dados clínicos."""
import json
import unittest
from unittest.mock import Mock
from fixtures_project import project
from core.knowledge import knowledge_paths
from core.rag import answer, parse_draft
from core.orchestrator import Orchestrator

class GroundedChatTests(unittest.TestCase):
    def setUp(self):
        self.root=project(self)
        self.folder,_=knowledge_paths(self.root,"documents")
        self.folder.mkdir(parents=True,exist_ok=True)
        (self.folder/"manual.txt").write_text("A placa azul possui 12 conectores. ABC significa Análise Básica de Circuitos.",encoding="utf-8")
        self.backend=Mock()
        self.app=Orchestrator(self.root,{"ollama":self.backend,"demo":Mock()})

    def ask(self):
        return answer(self.app,"Quantos conectores possui a placa azul?", "qwen","documents",self.root)

    def draft(self,prose,ids=("F1",)):
        return json.dumps({"answer":prose,"sources":list(ids)},ensure_ascii=False)

    def test_natural_response_approved_and_references(self):
        self.backend.generate.side_effect=[self.draft("Ela possui 12 conectores."),'{"supported":true}']
        result=self.ask()
        self.assertEqual(result.status,"grounded")
        self.assertEqual(result.answer,"Ela possui 12 conectores.\n\nReferências: [F1]")
        self.assertEqual(result.sources[0]["source"],"manual.txt")
        self.assertEqual(self.backend.generate.call_count,2)
        audit=json.loads(self.backend.generate.call_args.args[2])
        self.assertNotIn("memoria",audit)
        self.assertEqual(audit["fontes"],result.sources)

    def test_novel_number_blocked_before_review(self):
        self.backend.generate.return_value=self.draft("Ela possui 90 conectores.")
        result=self.ask()
        self.assertEqual(result.status,"extractive")
        self.assertNotIn("90 conectores",result.answer)
        self.assertEqual(self.backend.generate.call_count,3)
        self.assertEqual(result.retrieval["verification"],"local_checks")

    def test_wrong_acronym_rejected(self):
        self.backend.generate.return_value=self.draft("ABC (Associação Brasileira de Coisas).")
        result=self.ask()
        self.assertEqual(result.status,"extractive")
        self.assertNotIn("Associação Brasileira",result.answer)
        self.assertEqual(self.backend.generate.call_count,3)

    def test_false_verifier_never_publishes_draft(self):
        self.backend.generate.side_effect=[self.draft("A placa é vermelha."),'{"supported":false}','{"queries":[],"keep":[]}',self.draft("A placa é vermelha."),'{"supported":false}']
        result=self.ask()
        self.assertEqual(result.status,"extractive")
        self.assertNotIn("vermelha",result.answer)
        self.assertTrue(any("12 conectores" in src["text"] for src in result.sources))
        self.assertNotIn("12 conectores",result.answer)

    def test_verifier_malformed_or_integer_is_not_approval(self):
        for invalid in ('{"supported":1}',"ok",'{"supported":true,"extra":"yes"}'):
            with self.subTest(invalid=invalid):
                self.backend.generate.side_effect=[self.draft("A placa é azul."),invalid,'{"queries":[],"keep":[]}',self.draft("A placa é azul."),invalid]
                self.assertEqual(self.ask().status,"extractive")

    def test_fake_citation_or_empty_sources_rejected(self):
        allowed={"F1":{}}
        self.assertIsNone(parse_draft(self.draft("Texto",[ "F9"]),allowed))
        self.assertIsNone(parse_draft(self.draft("Texto [F9]"),allowed))
        self.assertIsNone(parse_draft(self.draft("Texto",[]),allowed))

    def test_unavailable_review_falls_back(self):
        self.backend.generate.side_effect=[self.draft("A placa é azul."),RuntimeError("offline")]
        result=self.ask()
        self.assertEqual(result.status,"extractive")
        self.assertEqual(result.retrieval["verification"],"review_unavailable")


    def test_general_question_uses_document_sample(self):
        self.backend.generate.side_effect=[self.draft("O documento menciona uma placa azul."),'{"supported":true}']
        result=answer(self.app,"Resuma o documento","qwen","documents",self.root)
        self.assertEqual(result.status,"grounded")
        self.assertEqual(result.retrieval["used"],"overview_sample")
        self.assertIn("amostra",result.answer)
