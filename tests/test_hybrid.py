from fixtures_project import fixture
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from core.orchestrator import Orchestrator
from core.knowledge import knowledge_paths
from core.catalog import Skill
from core.runtime import Ollama
from core.hybrid import build, search, _path
from core.rag import answer

ROOT = Path(__file__).resolve().parents[1]

class HybridTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = fixture(Path(tmp.name))
        self.backend = Mock()
        self.backend.model_digest.return_value = "model-v1"
        self.backend.embed.side_effect = lambda model, texts, **kw: [
            [1.,0.] if ("ressuscitação" in t or t == "massagem cardíaca") else [0.,1.] for t in texts]
        self.app = Orchestrator(self.root, {"ollama": self.backend, "demo": Mock()})

    def put(self, skill, name, text):
        folder, _ = knowledge_paths(self.root, skill)
        folder.mkdir(parents=True, exist_ok=True)
        (folder/name).write_text(text, encoding="utf-8")

    def test_semantic_synonym_without_lexical_match(self):
        self.put("documents", "manual.txt", "Procedimento de ressuscitação.")
        self.assertEqual(build(self.app,self.root,"documents")["vectors"],1)
        result = answer(self.app,"massagem cardíaca","demo","documents",self.root,retrieval="hybrid")
        self.assertEqual(result.retrieval["semantic_state"],"current")
        self.assertEqual(result.retrieval["lexical_hits"],0)
        self.assertIn("ressuscitação",result.sources[0]["text"])

    def test_fusion_promotes_shared_evidence(self):
        self.put("documents","a.txt","massagem cardíaca ressuscitação")
        self.put("documents","b.txt","massagem cardíaca exemplo")
        self.put("documents","c.txt","procedimento de ressuscitação")
        build(self.app,self.root,"documents")
        hits, meta = search(self.app,self.root,"documents","massagem cardíaca")
        self.assertEqual(hits[0].source,"a.txt")
        self.assertEqual(meta["used"],"hybrid")

    def test_missing_cache_lexical_fallback_no_embed(self):
        self.put("documents","a.txt","material de estudo")
        hits, meta = search(self.app,self.root,"documents","material")
        self.assertEqual(meta["semantic_state"],"missing_index")
        self.assertEqual(len(hits),1)
        self.backend.embed.assert_not_called()

    def test_stale_document_never_used(self):
        self.put("documents","a.txt","ressuscitação")
        build(self.app,self.root,"documents")
        self.put("documents","a.txt","arquivo alterado")
        hits, meta = search(self.app,self.root,"documents","massagem cardíaca")
        self.assertEqual(meta["semantic_state"],"stale_index")
        self.assertEqual(hits,[])

    def test_changed_model_never_used(self):
        self.put("documents","a.txt","ressuscitação")
        build(self.app,self.root,"documents")
        self.backend.model_digest.return_value="model-v2"
        hits,meta=search(self.app,self.root,"documents","massagem cardíaca")
        self.assertEqual(meta["semantic_state"],"stale_model")
        self.assertEqual(hits,[])

    def test_offline_fallback(self):
        self.put("documents","a.txt","massagem cardíaca")
        build(self.app,self.root,"documents")
        self.backend.model_digest.side_effect=RuntimeError("offline")
        hits,meta=search(self.app,self.root,"documents","massagem cardíaca")
        self.assertEqual(meta["used"],"lexical")
        self.assertEqual(len(hits),1)

    def test_failed_rebuild_atomic(self):
        self.put("documents","a.txt","ressuscitação")
        build(self.app,self.root,"documents")
        old=_path(self.root,"documents").read_bytes()
        self.backend.embed.side_effect=RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            build(self.app,self.root,"documents")
        self.assertEqual(_path(self.root,"documents").read_bytes(),old)

    def test_acronym_never_uses_embedding(self):
        self.put("documents","a.txt","RCP significa reanimação cardiopulmonar.")
        result=answer(self.app,"Qual o significado de RCP?","demo","documents",self.root,retrieval="hybrid")
        self.assertEqual(result.status,"acronym_defined")
        self.assertEqual(result.retrieval["used"],"glossary")
        self.backend.embed.assert_not_called()

    def test_semantic_base_fallback(self):
        self.put("documents","a.txt","ressuscitação")
        self.put("interface","b.txt","administração")
        for skill in ("documents","interface"):
            build(self.app,self.root,skill)
        result=answer(self.app,"massagem cardíaca","demo","auto",self.root,retrieval="hybrid")
        self.assertEqual(result.routing["selected"],"documents")
        self.assertEqual(result.routing["method"],"semantic_context")

    def test_semantic_tie_is_not_decided(self):
        for skill in ("documents","interface"):
            self.put(skill,"a.txt","ressuscitação")
            build(self.app,self.root,skill)
        result=answer(self.app,"massagem cardíaca","demo","auto",self.root,retrieval="hybrid")
        self.assertIsNone(result.routing["selected"])
        self.assertEqual(result.status,"ambiguous_base")
        self.assertEqual(len(result.routing["semantic_candidates"]),2)

    def test_privileged_base_blocked(self):
        self.app.skills["secret"]=Skill("secret","Secret","",("network",))
        self.put("secret","a.txt","ressuscitação")
        with self.assertRaises(PermissionError):
            build(self.app,self.root,"secret")
        self.backend.embed.assert_not_called()

    def test_model_digest_from_local_catalog(self):
        with patch.object(Ollama,"local_catalog",return_value={"bge-m3:latest":"abc"}):
            self.assertEqual(Ollama().model_digest("bge-m3:latest"),"abc")
            with self.assertRaises(RuntimeError):
                Ollama().model_digest("other")
