from fixtures_project import project
import json
from dataclasses import asdict, replace
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from core.catalog import Model, Skill
from core.orchestrator import Orchestrator
from core.routing import choose_skill
from core.runtime import Ollama

ROOT = Path(__file__).resolve().parents[1]

class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.root=project(self)
        self.ollama = Mock()
        self.demo = Mock()
        self.ollama.installed_models.return_value = {"qwen2.5:3b", "llama3.2:3b", "bge-m3"}
        self.app = Orchestrator(self.root, {"ollama": self.ollama, "demo": self.demo})

    def test_auto_local_preference(self):
        plan = self.app.plan("Qual a SIGLA deste documento?")
        self.assertEqual((plan.model_id, plan.skill_id, plan.destination), ("qwen", "documents", "local"))
        self.ollama.generate.assert_not_called()

    def test_fallback_installed_llama(self):
        self.ollama.installed_models.return_value = {"llama3.2:3b"}
        self.assertEqual(self.app.plan("Olá").model_id, "llama")

    def test_no_model_no_silent_demo(self):
        self.ollama.installed_models.return_value = {"bge-m3"}
        with self.assertRaises(ValueError):
            self.app.ask("Olá")
        self.demo.generate.assert_not_called()
        self.ollama.generate.assert_not_called()

    def test_unavailable_ollama(self):
        self.ollama.installed_models.side_effect = RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            self.app.ask("Olá")
        self.demo.generate.assert_not_called()

    def test_manual_override_and_no_probe(self):
        plan = self.app.plan("Texto de exemplo", "demo", "interface")
        self.assertEqual((plan.model_id, plan.skill_id), ("demo", "interface"))
        self.ollama.installed_models.assert_not_called()

    def test_word_boundary_and_accent(self):
        self.assertEqual(self.app.plan("Qual a RESOLUÇÃO?", "demo").skill_id, "documents")
        self.assertEqual(self.app.plan("contexto", "demo").skill_id, "interface")

    def test_ambiguous(self):
        other = Skill("other", "Outro", "", (), ("texto",))
        skills = dict(self.app.skills, other=other)
        self.assertEqual(choose_skill("texto", skills)[1], "ambiguous_fallback")

    def test_privileged_skill_blocked_before_discovery(self):
        self.app.skills["privileged"] = Skill("privileged", "Privileged", "", ("network",), ("texto",))
        with self.assertRaises(PermissionError):
            self.app.plan("texto", skill_id="privileged")
        self.ollama.installed_models.assert_not_called()

    def test_plan_does_not_include_prompt(self):
        plan = self.app.plan("segredo sintético 12345", "demo")
        self.assertNotIn("12345", json.dumps(asdict(plan)))

    def test_remote_plan_rejected(self):
        plan = replace(self.app.plan("oi", "demo"), destination="remote")
        with self.assertRaises(PermissionError):
            self.app.execute("oi", plan)
        self.demo.generate.assert_not_called()

    def test_cloud_model_denied(self):
        self.app.models["cloud"] = Model("cloud", "ollama", "llm", "example:cloud")
        with self.assertRaises(PermissionError):
            self.app.ask("oi", "cloud")
        self.ollama.generate.assert_not_called()

    def test_unknown_plan_denied(self):
        plan = replace(self.app.plan("oi", "demo"), model_id="unknown")
        with self.assertRaises(ValueError):
            self.app.execute("oi", plan)

    def test_auto_dispatch(self):
        self.ollama.generate.return_value = "ok"
        self.assertEqual(self.app.ask("texto"), "ok")
        self.ollama.generate.assert_called_once_with("qwen2.5:3b", self.app.skills["documents"].instructions, "texto")

    @patch("core.runtime.urllib.request.build_opener")
    def test_discovery_only_local(self, builder):
        response = builder.return_value.open.return_value.__enter__.return_value
        response.read.return_value = json.dumps({"models": [
            {"name": "qwen2.5:3b"}, {"name": "x-cloud"},
            {"name": "alias", "remote_host": "example.invalid"},
        ]}).encode()
        self.assertEqual(Ollama().installed_models(), {"qwen2.5:3b"})
        builder.return_value.open.assert_called_once_with("http://127.0.0.1:11434/api/tags", timeout=5)

    @patch("core.runtime.urllib.request.build_opener")
    def test_malformed_discovery(self, builder):
        builder.return_value.open.return_value.__enter__.return_value.read.return_value = b'{"models": [null]}'
        with self.assertRaises(RuntimeError):
            Ollama().installed_models()

if __name__ == "__main__":
    unittest.main()
