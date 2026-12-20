from fixtures_project import project
import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from core.catalog import Skill
from core.orchestrator import Orchestrator
from core.runtime import Ollama, NoRedirect
from core.semantic import cosine

ROOT = Path(__file__).resolve().parents[1]

class SemanticTests(unittest.TestCase):
    def setUp(self):
        self.root=project(self)
        self.backend = Mock()
        self.backend.installed_models.return_value = {"qwen2.5:3b", "bge-m3:latest"}
        # Ordem determinística: consulta, documents, general.
        self.backend.embed.return_value = [[1.,0.], [1.,0.], [0.,1.]]
        self.app = Orchestrator(self.root, {"ollama": self.backend, "demo": Mock()})

    def test_semantic_match(self):
        plan = self.app.plan("Decifre o significado dessas abreviações")
        self.assertEqual((plan.skill_id, plan.skill_reason), ("documents", "semantic_match"))
        self.backend.installed_models.assert_called_once()
        self.backend.generate.assert_not_called()
        model, texts = self.backend.embed.call_args.args
        self.assertEqual(model, "bge-m3:latest")
        self.assertEqual(len(texts), 3)
        self.assertNotIn("Decifre", str(plan))

    def test_keyword_fast_path(self):
        self.assertEqual(self.app.plan("Analise o documento").skill_reason, "keyword_match")
        self.backend.embed.assert_not_called()

    def test_manual_skill_and_demo(self):
        self.app.plan("oi", skill_id="interface")
        self.app.plan("oi", model_id="demo")
        self.backend.embed.assert_not_called()

    def test_bge_missing(self):
        self.backend.installed_models.return_value = {"qwen2.5:3b"}
        plan = self.app.plan("oi")
        self.assertEqual((plan.skill_id, plan.skill_reason), ("interface", "semantic_unavailable"))
        self.backend.embed.assert_not_called()

    def test_semantic_off(self):
        self.app.semantic_enabled = False
        self.assertEqual(self.app.plan("oi").skill_reason, "interface_fallback")
        self.backend.embed.assert_not_called()

    def test_low_similarity(self):
        self.backend.embed.return_value = [[1.,0.], [.2,1.], [0.,1.]]
        self.assertEqual(self.app.plan("oi").skill_reason, "semantic_low_similarity")

    def test_ambiguous(self):
        self.backend.embed.return_value = [[1.,0.], [1.,0.], [1.,0.]]
        self.assertEqual(self.app.plan("oi").skill_reason, "semantic_ambiguous")

    def test_general_wins(self):
        self.backend.embed.return_value = [[0.,1.], [1.,0.], [0.,1.]]
        self.assertEqual(self.app.plan("oi").skill_reason, "semantic_interface")

    def test_bad_vectors(self):
        for vectors in ([[1.,0.]], [[1.,0.],[0.],[1.,0.]],
                        [[1.,0.],[float("nan"),0.],[1.,0.]], [[0.,0.],[1.,0.],[1.,0.]]):
            self.backend.embed.return_value = vectors
            self.assertEqual(self.app.plan("oi").skill_reason, "semantic_error")

    def test_service_failure(self):
        self.backend.embed.side_effect = RuntimeError("offline")
        self.assertEqual(self.app.plan("oi").skill_reason, "semantic_error")

    def test_privileged_profile_excluded(self):
        self.app.skills["secret"] = Skill("secret", "Secret", "secret instruction", ("network",), (), "SECRET PROFILE")
        self.app.plan("oi")
        self.assertNotIn("SECRET PROFILE", str(self.backend.embed.call_args))

    def test_cosine(self):
        self.assertAlmostEqual(cosine([2.,0.], [3.,0.]), 1.)
        self.assertAlmostEqual(cosine([2.,0.], [-3.,0.]), -1.)
        with self.assertRaises(ValueError):
            cosine([0.,0.],[1.,0.])

    @patch("core.runtime.urllib.request.build_opener")
    def test_loopback_embed_batch(self, builder):
        builder.return_value.open.return_value.__enter__.return_value.read.return_value = b'{"embeddings":[[1,0],[0,1]]}'
        self.assertEqual(Ollama().embed("bge-m3:latest", ["x","y"]), [[1,0],[0,1]])
        request = builder.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/embed")
        self.assertEqual(json.loads(request.data), {"model":"bge-m3:latest","input":["x","y"],"truncate":False,"keep_alive":"0s"})
        self.assertEqual(builder.call_args.args[0].proxies, {})
        self.assertIsInstance(builder.call_args.args[1], NoRedirect)

    @patch("core.runtime.urllib.request.build_opener")
    def test_invalid_api_payload(self, builder):
        builder.return_value.open.return_value.__enter__.return_value.read.return_value = b'{"embeddings":[[NaN]]}'
        with self.assertRaises(RuntimeError):
            Ollama().embed("bge-m3:latest", ["x"])

if __name__ == "__main__":
    unittest.main()
