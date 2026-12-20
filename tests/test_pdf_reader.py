from fixtures_project import fixture
"""PDF sintético mínimo, sem fixture privada nem dependência de gerador externo."""
from pathlib import Path
from importlib.util import find_spec
from io import BytesIO
import tempfile
import unittest
from unittest.mock import patch, Mock
from core.pdf_reader import extract_pdf
from core.knowledge import knowledge_paths, retrieve, index_status, rebuild
from core.orchestrator import Orchestrator
from core.rag import answer

ROOT = Path(__file__).resolve().parents[1]
HAS_PDF = find_spec("pypdf") is not None

def pdf_fixture(texts):
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               ("<< /Type /Pages /Count %d /Kids [%s] >>" %
                (len(texts), " ".join(f"{4+i*2} 0 R" for i in range(len(texts))))).encode(),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, text in enumerate(texts):
        data = ('BT /F1 12 Tf 40 700 Td (' + text + ') Tj ET').encode() if text else b""
        objects += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {5+i*2} 0 R >>".encode(),
                    b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"]
    content = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(content))
        content.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(content)
    content.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        content.extend(f"{offset:010d} 00000 n \n".encode())
    content.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(content)

@unittest.skipUnless(HAS_PDF, "Execute uv sync --locked para instalar pypdf")
class PDFTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = fixture(Path(self.tmp.name))
        self.folder, self.index = knowledge_paths(self.root, "documents")
        self.folder.mkdir(parents=True)

    def test_extract_physical_pages(self):
        pages = list(extract_pdf(pdf_fixture(["Primeira", "RCP", ""])))
        self.assertEqual(pages, [(1, "Primeira"), (2, "RCP"), (3, "")])

    def test_rag_and_diagnostics(self):
        (self.folder/"manual.pdf").write_bytes(pdf_fixture(["Introducao", "RCP exemplo", ""]))
        results = retrieve(self.root, "documents", "RCP")
        self.assertEqual(results[0].page, 2)
        self.assertEqual(results[0].first_line, 1)
        status = index_status(self.root, "documents")
        self.assertEqual(status["pdf_summary"], [{"source":"manual.pdf","pages":3,"pages_without_text":[3]}])

    def test_search_does_not_cross_pages(self):
        (self.folder/"manual.pdf").write_bytes(pdf_fixture(["RCP", "Outro"]))
        passages = retrieve(self.root, "documents", "RCP")
        self.assertEqual(len(passages), 1)
        self.assertNotIn("Outro", passages[0].text)

    def test_rag_source_contains_page(self):
        (self.folder/"manual.pdf").write_bytes(pdf_fixture(["Primeira", "RCP significa exemplo"]))
        backend = Mock()
        backend.generate.return_value = "RCP significa exemplo. [F1]"
        app = Orchestrator(self.root, {"ollama": backend, "demo": Mock()})
        result = answer(app, "RCP", "qwen", "documents", self.root)
        self.assertEqual(result.sources[0]["page"], 2)
        self.assertIn('"page": 2', backend.generate.call_args.args[2])

    def test_reuse_without_pdf_parsing(self):
        (self.folder/"manual.pdf").write_bytes(pdf_fixture(["RCP"]))
        retrieve(self.root, "documents", "RCP")
        with patch("core.knowledge.extract_pdf", side_effect=AssertionError("PDF foi reextraído")):
            self.assertTrue(retrieve(self.root, "documents", "RCP"))

    def test_change_pdf_refreshes_pages(self):
        path = self.folder/"manual.pdf"
        path.write_bytes(pdf_fixture(["RCP"]))
        retrieve(self.root, "documents", "RCP")
        path.write_bytes(pdf_fixture(["Intro", "RCP"]))
        self.assertEqual(retrieve(self.root, "documents", "RCP")[0].page, 2)

    def test_more_than_300_pages(self):
        pages = list(extract_pdf(pdf_fixture([""]*300 + ["RCP"])))
        self.assertEqual(pages[-1], (301, "RCP"))

    def test_page_limit(self):
        with patch("core.pdf_reader.MAX_PDF_PAGES", 1), self.assertRaises(ValueError):
            list(extract_pdf(pdf_fixture(["a","b"])))

    def test_corrupt_pdf_keeps_old_index(self):
        (self.folder/"manual.txt").write_text("RCP")
        retrieve(self.root, "documents", "RCP")
        old = self.index.read_bytes()
        (self.folder/"bad.pdf").write_bytes(b"not a pdf")
        with self.assertRaises(ValueError):
            retrieve(self.root, "documents", "RCP")
        self.assertEqual(self.index.read_bytes(), old)

    def test_encrypted_pdf_rejected(self):
        from pypdf import PdfWriter
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.encrypt("example")
        buffer = BytesIO()
        writer.write(buffer)
        with self.assertRaisesRegex(ValueError, "senha"):
            list(extract_pdf(buffer.getvalue()))

class MissingDependencyTest(unittest.TestCase):
    def test_actionable_missing_dependency(self):
        with patch.dict("sys.modules", {"pypdf": None}):
            with self.assertRaisesRegex(RuntimeError, "uv sync"):
                list(extract_pdf(b""))

if __name__ == "__main__":
    unittest.main()
