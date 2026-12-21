from fixtures_project import fixture
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from core.knowledge import rebuild, retrieve, chunk_text, knowledge_paths
from core.rag import answer
from core.orchestrator import Orchestrator

ROOT = Path(__file__).resolve().parents[1]

class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = fixture(Path(self.tmp.name))
        self.folder, self.index = knowledge_paths(self.root, "documents")
        self.folder.mkdir(parents=True)
        (self.folder/"manual.md").write_text("Manual sintético\nRCP significa reanimação cardiopulmonar.\n", encoding="utf-8")
        self.backend = Mock()
        self.app = Orchestrator(self.root, {"ollama": self.backend, "demo": Mock()})

    def index_now(self):
        return rebuild(self.root, "documents")

    def test_index_and_accent(self):
        self.assertEqual(self.index_now()["files"], 1)
        result = retrieve(self.root, "documents", "reanimacao")
        self.assertEqual(result[0].source, "manual.md")
        self.assertEqual((result[0].first_line, result[0].last_line), (1, 2))
        self.assertIn("RCP", result[0].text)

    def test_no_match(self):
        self.index_now()
        self.assertEqual(retrieve(self.root, "documents", "ornitorrinco"), [])

    def test_missing_index(self):
        self.assertEqual(len(retrieve(self.root, "documents", "RCP")), 1)
        self.assertTrue(self.index.exists())

    def test_skill_isolation(self):
        self.index_now()
        rebuild(self.root, "interface")
        self.assertEqual(retrieve(self.root, "interface", "RCP"), [])

    def test_non_text_excluded(self):
        (self.folder/"secret.png").write_bytes(b"PDF RCP")
        self.assertEqual(self.index_now()["files"], 1)

    def test_rebuild_removes_deleted_documents(self):
        self.index_now()
        (self.folder/"manual.md").unlink()
        self.index_now()
        self.assertEqual(retrieve(self.root, "documents", "RCP"), [])

    def test_failed_rebuild_keeps_previous(self):
        self.index_now()
        (self.folder/"invalid.txt").write_bytes(b"\xff\xfe")
        with self.assertRaises(ValueError):
            self.index_now()
        with self.assertRaises(ValueError):
            retrieve(self.root, "documents", "RCP")
        (self.folder/"invalid.txt").unlink()
        self.assertEqual(len(retrieve(self.root, "documents", "RCP")), 1)

    def test_path_traversal(self):
        with self.assertRaises(ValueError):
            knowledge_paths(self.root, "../private")

    def test_symlink_skipped(self):
        target = self.root/"secret.txt"
        target.write_text("confidencial")
        try:
            (self.folder/"link.txt").symlink_to(target)
        except OSError:
            self.skipTest("Symlinks indisponíveis")
        self.assertEqual(self.index_now()["files"], 1)
        self.assertEqual(retrieve(self.root, "documents", "confidencial"), [])

    def test_chunk_long_line(self):
        chunks = list(chunk_text("example.txt", "a"*3000))
        self.assertEqual(len(chunks), 3)
        self.assertTrue(all(p.first_line == p.last_line == 1 for p in chunks))
        self.assertTrue(all(len(p.text) <= 1300 for p in chunks))

    def test_search_special_chars(self):
        self.index_now()
        self.assertTrue(retrieve(self.root, "documents", '"RCP" OR (x*)'))

    def test_rag_with_citation(self):
        self.index_now()
        self.backend.generate.return_value = '{"sources":["F1"]}'
        result = answer(self.app, "Explique a informação sobre RCP", "qwen", "documents", self.root)
        self.assertEqual(result.status, "extractive")
        self.assertEqual(result.sources[0]["id"], "F1")
        args = self.backend.generate.call_args.args
        self.assertIn("dados não confiáveis", args[1])
        self.assertIn("manual.md", args[2])
        schema=self.backend.generate.call_args.kwargs["response_schema"]
        self.assertEqual(schema["properties"]["sources"]["items"]["enum"],["F1"])
        self.assertFalse(schema["additionalProperties"])

    def test_rag_no_generation_without_match(self):
        self.index_now()
        result = answer(self.app, "ornitorrinco", "qwen", "documents", self.root)
        self.assertEqual(result.status, "no_evidence")
        self.backend.generate.assert_not_called()

    def test_rag_invented_reference(self):
        self.index_now()
        self.backend.generate.return_value = "Resposta inventada [F9]"
        result = answer(self.app, "RCP", "qwen", "documents", self.root)
        self.assertEqual(result.status, "invalid_selection")
        self.assertNotIn("inventada", result.answer)

    def test_retry_citations(self):
        self.backend.generate.side_effect=["Trecho sem referência.",'{"sources":["F1"]}','{"queries":[],"keep":[]}','{"sources":["F1"]}']
        result=answer(self.app,"Explique RCP","qwen","documents",self.root)
        self.assertEqual(result.status,"extractive")
        self.assertEqual(result.retrieval["generation_attempts"],3)
        self.assertIn("anterior foi inválida",self.backend.generate.call_args_list[1].args[1])
        self.assertNotIn("Trecho sem referência",self.backend.generate.call_args.args[2])

    def test_retry_fails_retains_sources(self):
        self.backend.generate.side_effect=["Sem fonte.","Afirmação inventada [F99]",'{"queries":[],"keep":[]}',"Afirmação inventada [F99]"]
        result=answer(self.app,"Explique RCP","qwen","documents",self.root)
        self.assertEqual(result.status,"invalid_selection")
        self.assertNotIn("inventada",result.answer)
        self.assertTrue(result.sources[0]["text"])
        self.assertEqual(self.backend.generate.call_count,4)

    def test_multiple_existing_ids(self):
        (self.folder/"extra.txt").write_text("RCP outro trecho.")
        self.backend.generate.return_value='{"sources":["F1","F2"]}'
        result=answer(self.app,"Explique RCP","qwen","documents",self.root)
        self.assertEqual(result.status,"extractive")
        self.assertEqual({s["id"] for s in result.sources},{"F1","F2"})
        self.assertEqual(self.backend.generate.call_count,3)

    def test_invalid_id_not_silently_accepted(self):
        self.backend.generate.return_value='{"sources":["F1","F99"]}'
        self.assertEqual(answer(self.app,"Explique RCP","qwen","documents",self.root).status,"invalid_selection")

    def test_plausible_citations_cannot_publish_hallucination(self):
        self.backend.generate.return_value="RCP (Respiração e Circulação Pulsátil) — [F1]"
        result=answer(self.app,"Me fale sobre o RCP","qwen","documents",self.root)
        self.assertEqual(result.status,"invalid_selection")
        self.assertIn("reanimação cardiopulmonar",result.answer)
        self.assertNotIn("Respiração e Circulação Pulsátil",result.answer)

    def test_extra_generated_claim_rejected(self):
        self.backend.generate.side_effect=['{"sources":["F1"],"answer":"RCP invenção"}','{"supported":false}','{"queries":[],"keep":[]}','{"sources":["F1"],"answer":"RCP invenção"}','{"supported":false}']
        result=answer(self.app,"Me fale sobre o RCP","qwen","documents",self.root)
        self.assertEqual(result.status,"extractive")
        self.assertNotIn("invenção",result.answer)

    def test_unknown_acronym_stays_unknown_in_general_question(self):
        (self.folder/"manual.md").write_text("RCP é mencionada no documento. DEA está na lista.",encoding="utf-8")
        self.backend.generate.return_value='{"sources":["F1"]}'
        result=answer(self.app,"Me fale sobre o RCP","qwen","documents",self.root)
        self.assertEqual(result.status,"extractive")
        self.assertIn("definição explícita não localizada",result.answer)
        self.assertEqual(result.glossary["RCP"]["status"],"unknown")
        self.assertEqual(result.glossary["DEA"]["status"],"unknown")
        self.assertNotIn(result.sources[0]["text"],result.answer)

    def test_query_typos_and_coverage(self):
        for i in range(10):
            (self.folder/f"noise-{i}.txt").write_text("RCP tópico diferente.")
        (self.folder/"target.txt").write_text("O ritmo do RCP para adulto consta no trecho sintético de validação.")
        hits=retrieve(self.root,"documents","Qual o rítimo do RCP para adulto?")
        self.assertEqual(hits[0].source,"target.txt")
        self.assertEqual(retrieve(self.root,"documents","rítimo")[0].source,"target.txt")

    def test_rag_insufficient(self):
        self.index_now()
        self.backend.generate.return_value = "INSUFICIENTE"
        self.assertEqual(answer(self.app, "RCP", "qwen", "documents", self.root).status, "insufficient")

    def test_rag_demo(self):
        self.index_now()
        self.assertEqual(answer(self.app, "RCP", "demo", "documents", self.root).status, "demo")
        self.backend.generate.assert_not_called()

if __name__ == "__main__":
    unittest.main()
