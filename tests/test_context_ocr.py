from fixtures_project import fixture
import tempfile
import unittest
from pathlib import Path
from io import BytesIO
from unittest.mock import Mock, patch
from core.orchestrator import Orchestrator
from core.knowledge import knowledge_paths, retrieve, index_status
from core.rag import answer
from core.ocr import engine, OCRSettings
from test_pdf_reader import pdf_fixture

ROOT = Path(__file__).resolve().parents[1]

class ContextOCRTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = fixture(Path(tmp.name))
        self.backend = Mock()
        self.app = Orchestrator(self.root, {"ollama": self.backend, "demo": Mock()})

    def put(self, skill, name, content):
        folder, _ = knowledge_paths(self.root, skill)
        folder.mkdir(parents=True, exist_ok=True)
        (folder/name).write_bytes(content.encode() if isinstance(content, str) else content)

    def enable(self):
        folder = self.root/"config"
        folder.mkdir(exist_ok=True)
        (folder/"ocr.toml").write_text('enabled = true\nlanguage = "eng"\ndpi = 200\n')

    def test_context_selects_base_and_avoids_llm(self):
        self.put("documents", "medical.txt", "Emergência cardíaca primeiros socorros\nRCP significa reanimação cardiopulmonar.")
        self.put("interface", "admin.txt", "Gestão de pessoal e recursos humanos\nRCP significa relatório de controle de pessoal.")
        response = answer(self.app, "Qual o significado de RCP?", "qwen", "auto", self.root, context="primeiros socorros emergência cardíaca")
        self.assertEqual(response.routing["selected"], "documents")
        self.assertIn("reanimação", response.answer)
        self.backend.generate.assert_not_called()
        response = answer(self.app, "Qual o significado de RCP?", "qwen", "auto", self.root)
        self.assertEqual(response.status, "ambiguous_base")

    def test_context_disambiguates_same_base(self):
        self.put("documents", "medical.txt", "Emergência cardíaca primeiros socorros\nRCP significa reanimação cardiopulmonar.")
        self.put("documents", "admin.txt", "Gestão de pessoal e recursos humanos\nRCP significa relatório de controle de pessoal.")
        result = answer(self.app, "O que significa RCP?", "qwen", "documents", self.root, context="primeiros socorros emergência cardíaca")
        self.assertEqual(result.status, "acronym_contextual")
        self.assertIn("reanimação", result.answer)
        self.assertEqual(result.glossary["RCP"]["status"], "conflict")

    def test_context_never_overrides_current_entity(self):
        self.put("documents", "medical.txt", "Emergência cardíaca primeiros socorros")
        self.put("interface", "admin.txt", "RCP significa relatório de controle de pessoal.")
        response = answer(self.app, "Qual o significado de RCP?", "qwen", "auto", self.root, context="emergência cardíaca primeiros socorros")
        self.assertEqual(response.routing["selected"], "interface")

    def test_ocr_only_blank_pages_and_refresh(self):
        self.put("documents", "mixed.pdf", pdf_fixture(["RCP texto", ""]))
        self.assertEqual(retrieve(self.root, "documents", "RCP")[0].method, "text")
        self.enable()
        self.assertEqual(index_status(self.root, "documents")["index_state"], "outdated")
        with patch("core.ocr.engine", return_value="tesseract"), patch("core.ocr.recognize", return_value="RCP significa reanimacao cardiopulmonar.") as run:
            result = answer(self.app, "O que significa RCP?", "qwen", "documents", self.root)
            self.assertEqual(result.status, "acronym_defined_ocr")
            self.assertEqual(result.sources[0]["page"], 2)
            self.assertEqual(result.sources[0]["method"], "ocr")
            self.assertEqual(index_status(self.root, "documents")["pdf_summary"][0]["ocr_pages"], [2])
            run.assert_called_once()

    def test_failed_ocr_does_not_use_stale_index(self):
        self.put("documents", "mixed.pdf", pdf_fixture(["RCP", ""]))
        retrieve(self.root, "documents", "RCP")
        self.enable()
        with patch("core.ocr.engine", side_effect=RuntimeError("missing")):
            with self.assertRaisesRegex(RuntimeError, "missing"):
                retrieve(self.root, "documents", "RCP")

    def test_real_ocr(self):
        try:
            engine(OCRSettings(True, "eng"))
        except RuntimeError as exc:
            self.skipTest(str(exc))
        from PIL import Image, ImageDraw, ImageFont
        image = Image.new("RGB", (1600, 900), "white")
        draw = ImageDraw.Draw(image)
        draw.text((100, 200), "RCP significa reanimacao cardiopulmonar.", font=ImageFont.load_default(size=55), fill="black")
        buffer = BytesIO()
        image.save(buffer, format="PDF", resolution=200)
        self.put("documents", "scan.pdf", buffer.getvalue())
        self.enable()
        result = answer(self.app, "O que significa RCP?", "qwen", "documents", self.root)
        self.assertEqual(result.status, "acronym_defined_ocr")
        self.assertIn("cardiopulmonar", result.answer)
        self.assertEqual(result.sources[0]["page"], 1)
