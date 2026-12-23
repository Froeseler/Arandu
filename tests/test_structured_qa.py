"""Hierarquia, recuperação revisada, referências: sem rede nem documentos privados."""
import json
import unittest
from unittest.mock import Mock
from fixtures_project import project
from test_pdf_reader import pdf_fixture
from core import knowledge
from core.rag import answer
from core.orchestrator import Orchestrator
from skills.preprocessing import qa, dataset
from skills.preprocessing import references, chunking
from skills.interface.server import export_context

class StructuredQA(unittest.TestCase):
    def setUp(self):
        self.root=project(self)
        self.folder,_=knowledge.knowledge_paths(self.root,"documents")
        self.folder.mkdir(parents=True,exist_ok=True)
        self.path=self.folder/"manual.md"
        self.path.write_text("# 1 EQUIPAMENTOS\nA placa azul possui 12 conectores.\n## 1.1 Montagem\nEncaixe a tampa.\n# 2 LIMITES\nO módulo vermelho possui 8 pinos.",encoding="utf-8")
        self.backend=Mock()
        self.app=Orchestrator(self.root,{"ollama":self.backend,"demo":Mock()})

    def fragment(self):
        parcel=knowledge.section_fragments(self.root,"documents","manual.md","1 EQUIPAMENTOS")
        return {"rowid":parcel["fragments"][0]["rowid"],"fingerprint":parcel["fingerprint"]}

    def test_hierarchy_and_no_cross_section_context(self):
        items=knowledge.sections(self.root,"documents")["sections"]
        self.assertEqual([x["section"] for x in items],["1 EQUIPAMENTOS","1 EQUIPAMENTOS > 1.1 Montagem","2 LIMITES"])
        p=knowledge.retrieve(self.root,"documents","conectores",1)
        self.assertEqual(p[0].section,"1 EQUIPAMENTOS")
        self.assertEqual(knowledge.add_adjacent_context(self.root,"documents",p),p)
        self.assertNotIn("vermelho",p[0].text)

    def test_pdf_continuation_and_reset(self):
        (self.folder/"a.pdf").write_bytes(pdf_fixture(["CAPITULO I","texto continuado","CAPITULO II","outro texto"]))
        (self.folder/"b.txt").write_text("isolado",encoding="utf-8")
        self.assertEqual(knowledge.retrieve(self.root,"documents","continuado",1)[0].section,"CAPITULO I")
        self.assertEqual(knowledge.retrieve(self.root,"documents","isolado",1)[0].section,"")

    def test_suggest_review_and_match(self):
        data=self.fragment()
        self.backend.generate.side_effect=['{"question":"Quantas conexões a placa comporta?","answer":"Ela possui 12 conectores."}','{"supported":true}']
        suggested=qa.generate(self.app,self.root,"documents",{**data,"model":"qwen"})
        self.assertTrue(suggested["verified"])
        self.assertEqual(dataset._examples(self.root,"documents"),[])
        qa.accept(self.root,"documents",{**data,**suggested,"split":"train","confirm":True})
        result=answer(self.app,suggested["question"],"qwen","documents",self.root)
        self.assertEqual(result.status,"reviewed_qa")
        self.assertIn("12 conectores",result.answer)
        self.assertEqual(result.sources[0]["section"],"1 EQUIPAMENTOS")
        self.assertEqual(self.backend.generate.call_count,2)
        auto=answer(self.app,suggested["question"],"qwen","auto",self.root)
        self.assertEqual(auto.routing["selected"],"documents")
        self.path.write_text("Material substituído.",encoding="utf-8")
        self.assertIsNone(qa.match(self.root,"documents",suggested["question"]))

    def test_validation_not_retrieved_and_number_rejected(self):
        data={**self.fragment(),"question":"Quantas conexões a placa comporta?","answer":"Ela possui 99 conectores.","split":"validation","confirm":True}
        with self.assertRaises(ValueError): qa.accept(self.root,"documents",data)
        data["answer"]="Ela possui 12 conectores."
        qa.accept(self.root,"documents",data)
        self.assertIsNone(qa.match(self.root,"documents",data["question"]))

    def test_reference_and_context(self):
        meta={"author":"SILVA, Ana","citation_author":"Silva","title":"Manual de equipamentos","year":"2026","place":"Belo Horizonte","publisher":"Instituição","confirm":True}
        references.save(self.root,"documents","manual.md",meta)
        self.backend.generate.side_effect=['{"answer":"Ela possui 12 conectores.","sources":["F1"]}','{"supported":true}']
        r=answer(self.app,"Quantos conectores possui a placa azul?","qwen","documents",self.root)
        self.assertIn("Manual de equipamentos",r.sources[0]["bibliography"])
        self.assertEqual(r.sources[0]["citation"],"(Silva, 2026)")
        path=export_context(self.root,"documents")["path"]
        with open(path,encoding="utf-8") as f: entry=json.loads(next(f))
        self.assertEqual(entry["section"],"1 EQUIPAMENTOS")
        self.assertIn("Manual de equipamentos",entry["bibliography"])
        self.path.write_text("new",encoding="utf-8")
        self.assertEqual(references.read(self.root,"documents","manual.md"),{})

    def test_toc_and_numbered_steps_not_headings(self):
        self.assertIsNone(chunking.heading("1 INTRODUCAO ........ 8"))
        self.assertIsNone(chunking.heading("1. Feche a porta."))
