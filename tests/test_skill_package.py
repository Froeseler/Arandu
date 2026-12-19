import hashlib
import json
from pathlib import Path
import shutil
import stat
import tempfile
import unittest
import zipfile

from core import skill_package as package, memory
from core.catalog import load_skills
from core.knowledge import knowledge_paths, retrieve
from core.orchestrator import Orchestrator

ROOT=Path(__file__).resolve().parents[1]

class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.source=self.root/"source"
        self.target=self.root/"target"
        for root in (self.source,self.target):
            for name in ("models","skills","config"):
                shutil.copytree(ROOT/name,root/name,ignore=shutil.ignore_patterns("memory","index","knowledge","resources","state","installed",".disabled"))
        self.skill=self.source/"skills/sample"
        self.skill.mkdir()
        (self.skill/"manifest.toml").write_text('schema_version=1\nid="sample"\ntitle="Sample"\npermissions=[]\nkeywords=["teste"]\n',encoding="utf8")
        (self.skill/"SKILL.md").write_text("Instruções sintéticas de teste.",encoding="utf8")
        (self.skill/"knowledge").mkdir()
        (self.skill/"knowledge"/"a.txt").write_text("Conhecimento sintético.",encoding="utf8")
        memory.set_enabled(self.source,"sample",True)
        memory.add(self.source,"sample","MEMORIA_PRIVADA_TESTE")
        (self.skill/"resources").mkdir()
        (self.skill/"resources"/"private.txt").write_text("RECURSO_PRIVADO_TESTE")
        (self.skill/"index").mkdir()
        (self.skill/"index"/"private.sqlite3").write_bytes(b"private")
        self.file=self.root/"sample.arandu"

    def test_default_export_no_private_resources(self):
        result=package.export(self.source,"sample",self.file)
        with zipfile.ZipFile(self.file) as z:
            self.assertEqual(set(z.namelist()),{"manifest.toml","SKILL.md","package.json"})
        inspected=package.inspect(self.file,result["sha256"])
        self.assertFalse(inspected["authenticated"])
        self.assertFalse(inspected["includes_knowledge"])
        self.assertEqual(inspected["version"],"0.1.0")

    def test_export_knowledge_explicit_and_install(self):
        result=package.export(self.source,"sample",self.file,"1.2.3",True)
        with zipfile.ZipFile(self.file) as z:
            self.assertIn("knowledge/a.txt",z.namelist())
            self.assertFalse(any("memory" in p or "index" in p or "resources" in p for p in z.namelist()))
        with self.assertRaises(PermissionError):
            package.install(self.target,self.file)
        installed=package.install(self.target,self.file,trusted=True,expected=result["sha256"])
        self.assertEqual(installed["version"],"1.2.3")
        self.assertIn("sample",load_skills(self.target/"skills"))
        self.assertTrue(retrieve(self.target,"sample","conhecimento"))
        self.assertFalse(memory.status(self.target,"sample")["enabled"])
        self.assertFalse(memory.path_for(self.target,"sample").exists())
        with self.assertRaises(ValueError):
            package.install(self.target,self.file,trusted=True)

    def test_install_does_not_inherit_legacy(self):
        package.export(self.source,"sample",self.file)
        legacy=self.target/"data/knowledge/sample"
        legacy.mkdir(parents=True)
        (legacy/"old.txt").write_text("segredo antigo")
        package.install(self.target,self.file,trusted=True)
        self.assertNotEqual(knowledge_paths(self.target,"sample")[0],legacy)
        self.assertEqual(retrieve(self.target,"sample","segredo"),[])

    def test_disable_enable_preserves_memory(self):
        package.export(self.source,"sample",self.file)
        package.install(self.target,self.file,trusted=True)
        memory.set_enabled(self.target,"sample",True)
        memory.add(self.target,"sample","nota")
        package.set_active(self.target,"sample",False)
        self.assertNotIn("sample",Orchestrator(self.target).skills)
        self.assertIn("sample",load_skills(self.target/"skills",include_disabled=True))
        self.assertEqual(memory.status(self.target,"sample")["entries"],1)
        self.assertFalse(next(x for x in package.list_local(self.target) if x["skill"]=="sample")["enabled"])
        package.set_active(self.target,"sample",True)
        self.assertIn("sample",Orchestrator(self.target).skills)

    def test_uninstall_archives_private_data(self):
        package.export(self.source,"sample",self.file)
        package.install(self.target,self.file,trusted=True)
        memory.set_enabled(self.target,"sample",True)
        memory.add(self.target,"sample","nota")
        with self.assertRaises(ValueError):
            package.uninstall(self.target,"sample")
        result=package.uninstall(self.target,"sample",confirmed=True)
        self.assertTrue((Path(result["archive"])/"state/memory.sqlite3").exists())
        self.assertNotIn("sample",load_skills(self.target/"skills"))
        with self.assertRaises(ValueError):
            package.uninstall(self.target,"documents",confirmed=True)
        with self.assertRaises(ValueError):
            package.set_active(self.target,"general",False)

    def test_hash_mismatch_and_tampered_file(self):
        result=package.export(self.source,"sample",self.file)
        with self.assertRaises(ValueError):
            package.inspect(self.file,"0"*64)
        with zipfile.ZipFile(self.file) as z:
            entries={p:z.read(p) for p in z.namelist()}
        entries["SKILL.md"]=b"changed"
        with zipfile.ZipFile(self.file,"w") as z:
            for p,data in entries.items(): z.writestr(p,data)
        with self.assertRaises(ValueError):
            package.inspect(self.file)

    def test_traversal_and_executable_rejected(self):
        for path in ("../evil.txt","knowledge/../../evil.txt","C:/bad.txt","knowledge\\bad.txt","tools/run.py","memory/memory.sqlite3","knowledge/CON.txt"):
            with self.subTest(path=path):
                with zipfile.ZipFile(self.file,"w") as z:
                    z.writestr(path,b"x")
                with self.assertRaises(ValueError):
                    package.inspect(self.file)

    def test_symlink_rejected(self):
        with zipfile.ZipFile(self.file,"w") as z:
            info=zipfile.ZipInfo("knowledge/a.txt")
            info.create_system=3
            info.external_attr=(stat.S_IFLNK|0o777)<<16
            z.writestr(info,b"../a")
        with self.assertRaises(ValueError):
            package.inspect(self.file)

    def test_case_collisions_and_duplicate(self):
        for names in (("knowledge/A.txt","knowledge/a.txt"),("knowledge/a.txt","knowledge/a.txt/b.txt")):
            with zipfile.ZipFile(self.file,"w") as z:
                for name in names: z.writestr(name,b"x")
            with self.assertRaises(ValueError):
                package.inspect(self.file)

    def test_privileged_manifest_rejected(self):
        (self.skill/"manifest.toml").write_text('schema_version=1\nid="sample"\ntitle="Sample"\npermissions=["network"]')
        with self.assertRaises(PermissionError):
            package.export(self.source,"sample",self.file)

    def test_create_local_skill_and_archive(self):
        created=package.create(self.target,"new-skill","Nova skill","Uma descrição")
        self.assertTrue(Path(created["path"]).is_dir())
        self.assertIn("new-skill",load_skills(self.target/"skills"))
        with self.assertRaises(ValueError):
            package.create(self.target,"new-skill","Outra")
        result=package.uninstall(self.target,"new-skill",confirmed=True)
        self.assertTrue(Path(result["archive"]).is_dir())

    def test_compact_example_preserves_package_wire_format(self):
        (self.skill/"ocr.example.toml").write_text("enabled=false")
        package.export(self.source,"sample",self.file)
        with zipfile.ZipFile(self.file) as archive:
            self.assertIn("config/ocr.example.toml",archive.namelist())
        package.install(self.target,self.file,trusted=True)
        installed=self.target/"skills/installed/sample"
        self.assertTrue((installed/"ocr.example.toml").is_file())
        self.assertFalse((installed/"config").exists())

    def test_no_overwrite_output(self):
        self.file.write_bytes(b"original")
        with self.assertRaises(ValueError):
            package.export(self.source,"sample",self.file)
        self.assertEqual(self.file.read_bytes(),b"original")
