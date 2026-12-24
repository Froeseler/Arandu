"""Testes sem modelos externos, documentos reais ou GPU."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from fixtures_project import project
from test_pdf_reader import pdf_fixture
from core import knowledge, skill_manager
from core.terminology import extract_definitions
from skills.preprocessing import pipeline, chunking
from skills.interface import server
from skills.preprocessing import dataset

class PreprocessingTests(unittest.TestCase):
    def setUp(self):
        self.root=project(self)
        self.folder,self.index=knowledge.knowledge_paths(self.root,"documents")
        self.folder.mkdir(parents=True,exist_ok=True)

    def test_config_invalidates_index_and_selects_layout(self):
        (self.folder/"manual.pdf").write_bytes(pdf_fixture(["ABC example","Other"]))
        self.assertEqual(knowledge.retrieve(self.root,"documents","ABC")[0].method,"text")
        pipeline.configure(self.root,"documents","docling")
        self.assertEqual(knowledge.index_status(self.root,"documents")["index_state"],"outdated")
        with patch.object(pipeline,"_convert",return_value={"1":"Section\n\nABC: Advanced Better Concept","2":"Other"}) as engine:
            status=knowledge.rebuild(self.root,"documents")
            hits=knowledge.retrieve(self.root,"documents","ABC")
        self.assertEqual(hits[0].method,"docling")
        self.assertEqual(hits[0].page,1)
        self.assertEqual(status["pdf_summary"][0]["docling_pages"],[1,2])
        self.assertEqual(engine.call_count,1)
        self.assertEqual(knowledge.lookup_terms(self.root,"documents",["ABC"])["ABC"]["status"],"defined")

    def test_docling_failure_preserves_previous_index(self):
        (self.folder/"manual.pdf").write_bytes(pdf_fixture(["ABC example"]))
        knowledge.rebuild(self.root,"documents")
        before=self.index.read_bytes()
        pipeline.configure(self.root,"documents","docling")
        with patch.object(pipeline,"_convert",side_effect=RuntimeError("worker failure")):
            with self.assertRaises(RuntimeError):
                knowledge.ensure_index(self.root,"documents")
        self.assertEqual(self.index.read_bytes(),before)

    def test_blank_layout_does_not_remove_native(self):
        (self.folder/"manual.pdf").write_bytes(pdf_fixture(["ABC example"]))
        pipeline.configure(self.root,"documents","docling")
        with patch.object(pipeline,"_convert",return_value={"1":""}):
            hit=knowledge.retrieve(self.root,"documents","ABC")[0]
        self.assertEqual(hit.method,"text")

    def test_batches_and_page_mapping(self):
        pages=[(i,str(i),False) for i in range(1,36)]
        with patch.object(pipeline,"_convert",side_effect=lambda root,source,a,b:{str(i):f"page {i}" for i in range(a,b+1)}) as engine:
            result=list(pipeline.layout_pages(self.root,self.folder/"manual.pdf",pages))
        self.assertEqual([r[0] for r in result],list(range(1,36)))
        self.assertEqual(result[-1],(35,"35",False,"page 35"))
        self.assertEqual([c.args[-2:] for c in engine.call_args_list],[(1,16),(17,32),(33,35)])

    def test_native_ocr_precedes_layout_for_unreadable_page(self):
        (self.folder/"manual.pdf").write_bytes(pdf_fixture([""]))
        from core.skill_storage import ocr_path
        ocr_path(self.root,"documents").write_text('enabled=true\nlanguage="eng"')
        pipeline.configure(self.root,"documents","docling")
        with patch.object(pipeline,"_convert",return_value={"1":"Not original"}), \
             patch("core.knowledge.ocr.engine",return_value="fake"), \
             patch("core.knowledge.ocr.recognize",return_value="ABC scanned"):
            hit=knowledge.retrieve(self.root,"documents","ABC")[0]
        self.assertEqual((hit.method,hit.text),("ocr","ABC scanned"))

    def test_chunk_structure_and_line_reference(self):
        text="# A\nABC\n\n# B\nDEF"
        parts=list(chunking.spans(text))
        self.assertEqual(parts,[(1,3,"# A\nABC\n"),(4,5,"# B\nDEF")])
        self.assertTrue(all(len(t)<=chunking.CHUNK_CHARS for _,_,t in chunking.spans("word. "*1000)))

    def test_no_special_table_interpretation(self):
        self.assertEqual(list(extract_definitions("| ABC | Advanced Better Concept |")),[])

    def test_docling_text_only_and_physical_page(self):
        from types import SimpleNamespace
        from skills.preprocessing.worker import text_pages
        class Text:
            def __init__(self,text,*pages):
                self.text=text
                self.prov=[SimpleNamespace(page_no=page) for page in pages]
        class FakeDocument:
            def iterate_items(self, *, traverse_pictures):
                assert not traverse_pictures
                yield Text("Title",1),0
                yield SimpleNamespace(text="Table data",prov=[]),0
                yield Text("Paragraph",1),0
                yield Text("Another page",2),0
        self.assertEqual(text_pages(FakeDocument(),Text,{1,2}),{"1":"Title\n\nParagraph","2":"Another page"})

    def test_docling_uncertain_provenance_falls_back_to_native(self):
        from types import SimpleNamespace
        from skills.preprocessing.worker import text_pages
        class Text:
            text="Ambiguous"
            prov=[SimpleNamespace(page_no=1),SimpleNamespace(page_no=2)]
        class FakeDocument:
            def iterate_items(self,**kwargs): yield Text(),0
        self.assertEqual(text_pages(FakeDocument(),Text,{1,2}),{"1":"","2":""})

    def test_settings_api(self):
        detail=server.dispatch(self.root,{"action":"preprocessing_settings","skill":"documents","engine":"docling"})
        self.assertEqual(detail["preprocessing"],{"engine":"docling"})
        with self.assertRaises(ValueError):
            pipeline.configure(self.root,"documents","remote")

class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.root=project(self)
        self.folder,_=knowledge.knowledge_paths(self.root,"documents")
        self.folder.mkdir(parents=True,exist_ok=True)
        self.path=self.folder/"source.txt"
        self.path.write_text("ABC: Advanced Better Concept\nDEF: Data Example Format\nXYZ: Xylophone Yellow Zone\nXYZ: Xylophone Young Zone",encoding="utf-8")

    def test_preview_requires_confirmation_and_excludes_conflicts(self):
        items=dataset.proposals(self.root,"documents")
        self.assertEqual([e["question"] for e in items],["Qual o significado de ABC?","Qual o significado de DEF?"])
        self.assertEqual(dataset._examples(self.root,"documents"),[])
        item=items[0]; request={"rowid":item["rowid"],"fingerprint":item["provenance"]["fingerprint"],"split":"train"}
        with self.assertRaises(ValueError): dataset.accept_proposal(self.root,"documents",request)
        dataset.accept_proposal(self.root,"documents",{**request,"confirm":True,"answer":"forged"})
        entry=dataset._examples(self.root,"documents")[0]
        self.assertEqual(entry["answer"],"Advanced Better Concept")
        self.assertEqual(entry["provenance"]["source"],"source.txt")
        self.assertEqual(len(dataset.proposals(self.root,"documents")),1)

    def test_snapshot_preserves_source_and_rejects_stale(self):
        for item,split in zip(dataset.proposals(self.root,"documents"),("train","validation")):
            dataset.accept_proposal(self.root,"documents",{"rowid":item["rowid"],"fingerprint":item["provenance"]["fingerprint"],"split":split,"confirm":True})
        snapshot=dataset._export_dataset(self.root,"documents")
        row=json.loads((Path(snapshot["directory"])/"train.jsonl").read_text())
        self.assertEqual(row["provenance"]["source"],"source.txt")
        self.path.write_text("ABC: Another Better Concept")
        with self.assertRaisesRegex(ValueError,"índice antigo"):
            dataset._export_dataset(self.root,"documents")

    def test_stale_proposal_rejected(self):
        item=dataset.proposals(self.root,"documents")[0]
        self.path.write_text("ABC: Another Better Concept")
        with self.assertRaisesRegex(ValueError,"Acervo alterado"):
            dataset.accept_proposal(self.root,"documents",{"rowid":item["rowid"],"fingerprint":item["provenance"]["fingerprint"],"split":"train","confirm":True})
