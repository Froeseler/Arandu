from fixtures_project import fixture
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from core.terminology import extract_definitions, acronym_query
from core.knowledge import lookup_terms, knowledge_paths, index_status
from core.orchestrator import Orchestrator
from core.rag import answer
from test_pdf_reader import pdf_fixture

ROOT = Path(__file__).resolve().parents[1]

class TerminologyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = fixture(Path(self.tmp.name))
        self.folder, _ = knowledge_paths(self.root, "documents")
        self.folder.mkdir(parents=True)
        self.ollama = Mock()
        self.app = Orchestrator(self.root, {"ollama": self.ollama, "demo": Mock()})

    def text(self, name, text):
        (self.folder/name).write_text(text, encoding="utf-8")

    def test_explicit_patterns(self):
        sources = [
            "RCP significa reanimação cardiopulmonar.",
            "Reanimação Cardiopulmonar (RCP)",
            "RCP — Reanimação Cardiopulmonar",
            "RCP (Reanimação Cardiopulmonar)",
            "RCP: Reanimação Cardiopulmonar",
        ]
        for source in sources:
            with self.subTest(source=source):
                found = list(extract_definitions(source))
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0].acronym, "RCP")
                self.assertEqual(found[0].expansion.lower(), "reanimação cardiopulmonar")
                self.assertIn(found[0].excerpt, source)

    def test_compound_and_connectors(self):
        definitions = list(extract_definitions("Corpo de Bombeiros Militar de Minas Gerais (CBMMG)"))
        self.assertEqual(definitions[0].acronym, "CBMMG")

    def test_not_a_definition(self):
        self.assertEqual(list(extract_definitions("Realizamos RCP. RCP foi utilizada")), [])
        self.assertEqual(list(extract_definitions("RCP: documento aprovado")), [])

    def test_acronym_query(self):
        self.assertEqual(acronym_query("Qual o significado de RCP?"), "RCP")
        self.assertEqual(acronym_query("O que é a sigla rcp?"), "RCP")
        self.assertIsNone(acronym_query("O que significa amor?"))
        self.assertIsNone(acronym_query("Explique o uso de RCP"))

    def test_same_definition_deduplicated(self):
        self.text("a.txt", "RCP significa reanimação cardiopulmonar.")
        self.text("b.txt", "RCP — Reanimação Cardiopulmonar")
        entry = lookup_terms(self.root, "documents", ["RCP"])["RCP"]
        self.assertEqual(entry["status"], "defined")
        self.assertEqual(entry["distinct_meanings"], 1)
        self.assertEqual(index_status(self.root, "documents")["definitions"], 2)

    def test_conflict_in_entire_acervo(self):
        self.text("a.txt", "RCP significa reanimação cardiopulmonar.")
        self.text("b.txt", "RCP significa relatório de controle de pessoal.")
        result = answer(self.app, "Qual o significado de RCP?", "qwen", "documents", self.root)
        self.assertEqual(result.status, "acronym_conflict")
        self.assertEqual(len(result.sources), 2)
        self.assertIn("relatório de controle de pessoal", result.answer)
        self.ollama.generate.assert_not_called()

    def test_deterministic_answer(self):
        self.text("a.txt", "Introdução\nRCP significa reanimação cardiopulmonar.")
        result = answer(self.app, "O que significa RCP?", "qwen", "documents", self.root)
        self.assertEqual(result.status, "acronym_defined")
        self.assertEqual(result.sources[0]["first_line"], 2)
        self.assertIn("[F1]", result.answer)
        self.ollama.generate.assert_not_called()

    def test_unknown_does_not_infer(self):
        self.text("a.txt", "RCP foi utilizada.")
        result = answer(self.app, "Qual o significado de RCP?", "qwen", "documents", self.root)
        self.assertEqual(result.status, "undefined_acronym")
        self.ollama.generate.assert_not_called()

    def test_glossary_added_to_llm(self):
        self.text("a.txt", "RCP significa reanimação cardiopulmonar.")
        self.ollama.generate.return_value = "Veja o texto [F1]"
        result = answer(self.app, "Explique o uso de RCP", "qwen", "documents", self.root)
        self.assertEqual(result.status, "cited_unverified")
        self.assertEqual(result.glossary["RCP"]["status"], "defined")
        self.assertIn('"glossario"', self.ollama.generate.call_args.args[2])

    def test_glossary_isolated(self):
        self.text("a.txt", "RCP significa reanimação cardiopulmonar.")
        self.assertEqual(lookup_terms(self.root, "interface", ["RCP"])["RCP"]["status"], "unknown")

    def test_removal_refresh(self):
        self.text("a.txt", "RCP significa reanimação cardiopulmonar.")
        self.assertEqual(lookup_terms(self.root, "documents", ["RCP"])["RCP"]["status"], "defined")
        (self.folder/"a.txt").unlink()
        self.assertEqual(lookup_terms(self.root, "documents", ["RCP"])["RCP"]["status"], "unknown")

    def test_pdf_page_reference(self):
        (self.folder/"glossario.pdf").write_bytes(pdf_fixture(["Intro","RCP significa reanimacao cardiopulmonar."]))
        result = answer(self.app, "O que significa RCP?", "qwen", "documents", self.root)
        self.assertEqual(result.status, "acronym_defined")
        self.assertEqual(result.sources[0]["page"], 2)

if __name__ == "__main__":
    unittest.main()
