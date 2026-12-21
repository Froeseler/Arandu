from pathlib import Path
import tempfile
import unittest
from fixtures_project import fixture, ROOT
from core import skill_manager, skill_storage, memory
from core.catalog import load_skills
from core.knowledge import retrieve

class SuperSkillsTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=fixture(Path(t.name))
    def create(self,name="rescue"):
        return skill_manager.create(self.root,name,"Rescue","Local",instructions="Synthetic",keywords=["rescue"])
    def test_only_base_skills_in_distribution(self):
        self.assertEqual({p.name for p in (ROOT/"skills").iterdir() if (p/"manifest.toml").is_file()},{"interface","training","preprocessing"})
    def test_flat_create_and_archive(self):
        out=self.create()
        p=self.root/"skills/rescue"
        self.assertEqual(Path(out["path"]),p)
        self.assertEqual(skill_storage.folder(self.root,"rescue"),p)
        memory.set_enabled(self.root,"rescue",True)
        memory.add(self.root,"rescue","Synthetic private note")
        self.assertTrue((p/"state/memory.sqlite3").is_file())
        skill_manager.set_active(self.root,"rescue",False)
        self.assertNotIn("rescue",load_skills(self.root/"skills"))
        skill_manager.set_active(self.root,"rescue",True)
        self.assertIn("rescue",load_skills(self.root/"skills"))
        result=skill_manager.uninstall(self.root,"rescue",confirmed=True)
        self.assertTrue((Path(result["archive"])/"state/memory.sqlite3").is_file())
        self.assertFalse(p.exists())
    def test_base_and_reserved_protected(self):
        for name in ("interface","training","preprocessing","installed","specialists","../bad","con","auto"):
            with self.subTest(name=name),self.assertRaises(ValueError): self.create(name)
        for name in ("interface","training","preprocessing"):
            with self.assertRaises(ValueError): skill_manager.uninstall(self.root,name,confirmed=True)
            with self.assertRaises(ValueError): skill_manager.set_active(self.root,name,False)
    def test_catalog_never_descends_into_resources(self):
        self.create()
        deep=self.root/"skills/rescue/knowledge/injected";deep.mkdir()
        (deep/"manifest.toml").write_text("invalid toml")
        self.assertIn("rescue",load_skills(self.root/"skills"))
    def test_migration_preserves_data_and_no_merge(self):
        self.create()
        skill=self.root/"skills/rescue"
        (skill/"knowledge/note.txt").write_text("synthetic rescue data")
        memory.set_enabled(self.root,"rescue",True)
        memory.add(self.root,"rescue","private synthetic")
        old=self.root/"skills/installed";old.mkdir()
        skill.rename(old/"rescue")
        legacy=self.root/"skills/general";legacy.mkdir()
        (legacy/"private.txt").write_text("synthetic legacy")
        with self.assertRaises(ValueError): skill_storage.migrate_layout(self.root)
        self.assertNotIn("rescue",load_skills(self.root/"skills"))
        out=skill_storage.migrate_layout(self.root,confirmed=True)
        self.assertEqual(out["moved"],["rescue"])
        self.assertTrue((Path(out["archive"])/"general/private.txt").is_file())
        self.assertFalse(old.exists())
        self.assertIn("rescue",load_skills(self.root/"skills"))
        self.assertTrue(retrieve(self.root,"rescue","rescue"))
        self.assertEqual(memory.entries(self.root,"rescue")[0]["text"],"private synthetic")
    def test_migration_conflict_does_not_overwrite(self):
        self.create()
        old=self.root/"skills/installed/rescue";old.mkdir(parents=True)
        (old/"manifest.toml").write_text('id="rescue"')
        with self.assertRaises(ValueError): skill_storage.migrate_layout(self.root,confirmed=True)
        self.assertTrue(old.exists())
        self.assertTrue((self.root/"skills/rescue/manifest.toml").exists())

if __name__=="__main__":unittest.main()
