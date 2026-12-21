from fixtures_project import project
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from core.catalog import Skill, load_models
from core.orchestrator import Orchestrator
from core.runtime import Ollama, NoRedirect
from core.security import authorize

ROOT = Path(__file__).resolve().parents[1]

class CoreTests(unittest.TestCase):
    def setUp(self): self.root=project(self)
    def test_catalog(self):
        app = Orchestrator(self.root)
        self.assertEqual(set(app.models), {"demo", "qwen", "llama", "laya", "bge-m3", "openai", "anthropic", "gemini"})
        self.assertIn("documents", app.skills)

    def test_demo(self):
        self.assertIn("sem IA", Orchestrator(self.root).ask("olá", "demo", "interface"))

    def test_dispatch(self):
        backend = Mock()
        backend.generate.return_value = "teste"
        app = Orchestrator(self.root, {"ollama": backend})
        self.assertEqual(app.ask("exemplo", "qwen", "documents"), "teste")
        backend.generate.assert_called_once_with("qwen2.5:3b", app.skills["documents"].instructions, "exemplo")

    def test_pending_models(self):
        app = Orchestrator(self.root)
        for model in ("laya", "bge-m3"):
            with self.assertRaises(ValueError):
                app.ask("oi", model, "interface")

    def test_unknown_and_empty(self):
        app = Orchestrator(self.root)
        for args in [("", "demo", "interface"), ("hi", "missing", "interface"), ("hi", "demo", "missing")]:
            with self.assertRaises(ValueError):
                app.ask(*args)

    def test_privileged_skill_denied(self):
        with self.assertRaises(PermissionError):
            authorize(Skill("bad", "Teste", "", ("network",)), Orchestrator(self.root).models["demo"])

    def test_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("a", "b"):
                folder = root / name
                folder.mkdir()
                (folder / "manifest.toml").write_text('schema_version=1\nid="same"\nname="test"\nkind="llm"\nbackend="demo"')
            with self.assertRaises(ValueError):
                load_models(root)

    @patch("core.runtime.urllib.request.build_opener")
    def test_ollama_loopback(self, builder):
        opener = builder.return_value
        opener.open.return_value.__enter__.return_value.read.return_value = b'{"message":{"content":"ok"}}'
        self.assertEqual(Ollama().generate("qwen", "contexto", "pergunta"), "ok")
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(builder.call_args.args[0].proxies, {})
        self.assertIsInstance(builder.call_args.args[1], NoRedirect)

    @patch("core.runtime.urllib.request.build_opener")
    def test_ollama_structured_selection(self,builder):
        import json
        opener=builder.return_value
        opener.open.return_value.__enter__.return_value.read.return_value=b'{"message":{"content":"ok"}}'
        shape={"type":"object"}
        Ollama().generate("qwen","selecionar","dados",response_schema=shape)
        payload=json.loads(opener.open.call_args.args[0].data)
        self.assertEqual(payload["format"],shape)
        self.assertEqual(payload["options"]["temperature"],0)
        self.assertEqual(payload["options"]["num_predict"],256)

    @patch("core.runtime.urllib.request.build_opener")
    def test_ollama_error(self, builder):
        builder.return_value.open.side_effect = OSError("test")
        with self.assertRaises(RuntimeError):
            Ollama().generate("qwen", "", "question")

if __name__ == "__main__":
    unittest.main()
