import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from core import memory, skill_storage, ocr
from core.catalog import load_skills
from core.knowledge import knowledge_paths,retrieve
from core.orchestrator import Orchestrator
from core.rag import answer
import shutil

ROOT=Path(__file__).resolve().parents[1]

class SkillMemoryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for name in ("models","skills","config"):
            shutil.copytree(ROOT/name,self.root/name,ignore=shutil.ignore_patterns("memory","index","knowledge","resources","state",".migration-*"))
        self.backend=Mock()
        self.backend.generate.return_value="Resposta [F1]"
        self.app=Orchestrator(self.root,{"ollama":self.backend,"demo":Mock()})

    def test_storage_layout(self):
        docs,index=knowledge_paths(self.root,"documents")
        self.assertEqual(docs,self.root/"skills/documents/knowledge")
        self.assertEqual(index,self.root/"skills/documents/state/knowledge.sqlite3")
        self.assertEqual(memory.path_for(self.root,"documents"),docs.parent/"state/memory.sqlite3")

    def test_recall_isolation_and_persistence(self):
        self.assertFalse(memory.status(self.root,"documents")["enabled"])
        self.assertFalse(memory.path_for(self.root,"documents").exists())
        memory.set_enabled(self.root,"documents",True)
        memory.set_enabled(self.root,"general",True)
        a=memory.add(self.root,"documents","preferência de treinamento técnico","preference")
        b=memory.add(self.root,"general","registro privado fictício","note")
        self.assertEqual(memory.recall(self.root,"documents","treinamento")[0]["id"],a["id"])
        self.assertNotIn("privado",str(memory.recall(self.root,"documents","privado")))
        self.assertEqual(memory.entries(self.root,"general")[0]["id"],b["id"])
        reopened=Orchestrator(self.root,{"ollama":self.backend})
        reopened.ask("treinamento","qwen","documents")
        self.assertIn("preferência de treinamento",self.backend.generate.call_args.args[2])
        self.assertNotIn("privado",self.backend.generate.call_args.args[2])

    def test_disable_update_remove_clear(self):
        memory.set_enabled(self.root,"documents",True)
        rec=memory.add(self.root,"documents","nota antiga")
        memory.update(self.root,"documents",rec["id"],"nota nova")
        self.assertEqual(memory.entries(self.root,"documents")[0]["text"],"nota nova")
        memory.set_enabled(self.root,"documents",False)
        self.assertEqual(memory.recall(self.root,"documents","nota"),[])
        self.assertEqual(memory.status(self.root,"documents")["entries"],1)
        memory.remove(self.root,"documents",rec["id"])
        self.assertEqual(memory.status(self.root,"documents")["entries"],0)
        memory.set_enabled(self.root,"documents",True)
        memory.add(self.root,"documents","outra nota")
        self.assertEqual(memory.clear(self.root,"documents")["removed"],1)

    def test_disabled_does_not_autosave(self):
        with self.assertRaises(ValueError):
            memory.add(self.root,"documents","texto")
        self.assertEqual(memory.recall(self.root,"documents","texto"),[])

    def test_rag_memory_not_evidence_and_not_glossary(self):
        memory.set_enabled(self.root,"documents",True)
        rec=memory.add(self.root,"documents","RCP significa outra coisa")
        folder,index=knowledge_paths(self.root,"documents")
        folder.mkdir(parents=True)
        (folder/"manual.txt").write_text("RCP significa reanimação cardiopulmonar.",encoding="utf8")
        result=answer(self.app,"O que significa RCP?","qwen","documents",self.root)
        self.assertIn("reanimação",result.answer)
        self.assertEqual(result.memory_ids,[])
        self.backend.generate.assert_not_called()
        result=answer(self.app,"Explique RCP em detalhes","qwen","documents",self.root)
        self.assertEqual(result.memory_ids,[rec["id"]])
        self.assertIn('"memoria"',self.backend.generate.call_args.args[2])
        self.assertTrue(all("outra coisa" not in src["text"] for src in result.sources))

    def test_legacy_migration_preserves_source_and_rebuilds(self):
        old=self.root/"data/knowledge/documents"
        old.mkdir(parents=True,exist_ok=True)
        (old/"a.txt").write_text("material anterior",encoding="utf8")
        self.assertEqual(knowledge_paths(self.root,"documents")[0],old)
        self.assertTrue(retrieve(self.root,"documents","material"))
        result=skill_storage.migrate(self.root,"documents")
        self.assertTrue(result["legacy_preserved"])
        self.assertTrue((old/"a.txt").exists())
        new=knowledge_paths(self.root,"documents")[0]
        self.assertNotEqual(new,old)
        self.assertTrue(retrieve(self.root,"documents","material"))
        (old/"a.txt").write_text("alteração antiga",encoding="utf8")
        self.assertFalse(retrieve(self.root,"documents","alteração"))
        with self.assertRaises(ValueError):
            skill_storage.migrate(self.root,"documents")

    def test_private_manifest_not_loaded(self):
        folder=knowledge_paths(self.root,"documents")[0]
        folder.mkdir(parents=True)
        (folder/"manifest.toml").write_text("invalid=1")
        self.assertEqual(set(load_skills(self.root/"skills")),set(self.app.skills))

    def test_ocr_override(self):
        default=self.root/"config/ocr.toml"
        default.write_text('enabled = true\nlanguage = "eng"\ndpi=200\n')
        specific=self.root/"skills/documents/ocr.toml"
        specific.parent.mkdir(exist_ok=True)
        specific.write_text('enabled = false\n')
        self.assertFalse(ocr.settings(self.root,"documents").enabled)
        self.assertTrue(ocr.settings(self.root,"general").enabled)

    def test_symlink_blocked(self):
        local=self.root/"skills/documents"
        try:
            (local/"state").symlink_to(self.root/"other",target_is_directory=True)
        except OSError:
            self.skipTest("Links simbólicos indisponíveis.")
        with self.assertRaises(ValueError):
            memory.status(self.root,"documents")

    def test_memory_deduplicated(self):
        memory.set_enabled(self.root,"documents",True)
        a=memory.add(self.root,"documents","nota")
        b=memory.add(self.root,"documents","nota")
        self.assertEqual(a["id"],b["id"])
        self.assertFalse(b["created"])

    def test_upgrade_from_old_builtin_path(self):
        new=self.root/"skills/documents"
        old=self.root/"skills/specialists/documents"
        old.mkdir(parents=True,exist_ok=True)
        memory.set_enabled(self.root,"documents",True)
        memory.add(self.root,"documents","memória preservada")
        (old/"memory").mkdir()
        (new/"state/memory.sqlite3").rename(old/"memory/memory.sqlite3")
        (old/"knowledge").mkdir()
        (old/"knowledge/manual.txt").write_text("material legado",encoding="utf8")
        (old/"knowledge/manifest.toml").write_text("invalid = true")
        (old/"config").mkdir(exist_ok=True)
        (old/"config/ocr.toml").write_text('enabled=false\nlanguage="eng"')
        (old/"resources").mkdir()
        (old/"resources/note.txt").write_text("privado")
        (old/".disabled").touch()
        self.assertNotIn("documents", load_skills(self.root/"skills"))
        self.assertEqual(knowledge_paths(self.root,"documents")[0],old/"knowledge")
        self.assertEqual(memory.entries(self.root,"documents")[0]["text"],"memória preservada")
        self.assertEqual(ocr.settings(self.root,"documents").language,"eng")
        result=skill_storage.compact(self.root,"documents")
        self.assertEqual(set(result["copied"]),{"knowledge","memory","ocr","resources"})
        self.assertNotIn("documents",load_skills(self.root/"skills"))
        self.assertEqual(knowledge_paths(self.root,"documents")[0],new/"knowledge")
        self.assertEqual(memory.path_for(self.root,"documents"),new/"state/memory.sqlite3")
        self.assertEqual(memory.entries(self.root,"documents")[0]["text"],"memória preservada")
        self.assertTrue((old/"memory/memory.sqlite3").exists())
        self.assertTrue(retrieve(self.root,"documents","material"))
        memory.clear(self.root,"documents")
        self.assertEqual(memory.entries(self.root,"documents"),[])
        self.assertTrue(skill_storage.compact(self.root,"documents")["already_compact"])
        from core.skill_package import set_active
        set_active(self.root,"documents",True)
        self.assertIn("documents",load_skills(self.root/"skills"))

    def test_compact_old_index_in_installed_skill(self):
        folder=self.root/"skills/installed/local"
        folder.mkdir(parents=True)
        (folder/"manifest.toml").write_text('schema_version=1\nid="local"\ntitle="Local"\npermissions=[]')
        (folder/"SKILL.md").write_text("Local")
        (folder/"knowledge").mkdir()
        (folder/"knowledge/a.txt").write_text("texto local")
        (folder/"index").mkdir()
        (folder/"index/knowledge.sqlite3").touch()
        self.assertEqual(knowledge_paths(self.root,"local")[1],folder/"index/knowledge.sqlite3")
        skill_storage.compact(self.root,"local")
        self.assertEqual(knowledge_paths(self.root,"local")[1],folder/"state/knowledge.sqlite3")
        self.assertTrue(retrieve(self.root,"local","texto"))
