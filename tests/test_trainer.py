import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from core import trainer, trainer_worker, studio

ROOT=Path(__file__).resolve().parents[1]

class TrainerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for directory in ("models","skills","config"):
            shutil.copytree(ROOT/directory,self.root/directory,ignore=shutil.ignore_patterns("weights","knowledge","state","dataset","adapter","installed","resources"))
        self.call("create",id="example",title="Example",description="Synthetic",instructions="Synthetic instructions",keywords=["example"])
        self.call("example_add",skill="example",split="train",question="Synthetic Q1",answer="Synthetic A1")
        self.call("example_add",skill="example",split="validation",question="Synthetic Q2",answer="Synthetic A2")
        self.snapshot=Path(self.call("dataset_export",skill="example")["directory"]).name
        self.weights=self.root/"models"/"qwen"/"weights";self.weights.mkdir()
        (self.weights/"config.json").write_text('{"model_type":"qwen2"}')
        (self.weights/"tokenizer_config.json").write_text('{}')
        (self.weights/"model.safetensors").write_bytes(b"synthetic placeholder")
        self.fields={"model":"qwen","snapshot":self.snapshot,"method":"lora","device":"cpu","confirm":True}
        self.manager=trainer.Supervisor(self.root)
        self.addCleanup(self.manager.close)
    def call(self,action,**fields): return studio.dispatch(self.root,{"action":action,**fields})
    def test_preflight_validation(self):
        result=trainer.validate(self.root,"example",self.fields)
        self.assertEqual(Path(result["weights"]),self.weights)
        for change in ({"model":"../qwen"},{"snapshot":"../outside"},{"method":"qlora"},{"rank":True},{"epochs":6},{"learning_rate":float("nan")},{"max_length":5000}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                trainer.validate(self.root,"example",{**self.fields,**change})
        with self.assertRaises(PermissionError): trainer.validate(self.root,"studio",self.fields)
        with self.assertRaises(ValueError): self.call("trainer_start",skill="example",**{**self.fields,"confirm":False})
    def test_reject_pickle_quantized_and_wrong_architecture(self):
        bad=self.weights/"pytorch_model.bin";bad.write_bytes(b"fake")
        with self.assertRaises(ValueError): trainer.check_weights(self.root,"qwen")
        bad.unlink()
        path=self.weights/"config.json"
        for config in ({"model_type":"llama"},{"model_type":"qwen2","auto_map":{"AutoModel":"bad"}},{"model_type":"qwen2","quantization_config":{"load_in_4bit":True}}):
            path.write_text(json.dumps(config))
            with self.assertRaises(ValueError): trainer.check_weights(self.root,"qwen")
    def test_reject_symlink(self):
        (self.weights/"test.json").symlink_to(self.root/"skills"/"studio"/"manifest.toml")
        with self.assertRaises(ValueError):trainer.check_weights(self.root,"qwen")
    def test_dataset_and_response_mask(self):
        directory=self.root/"skills"/"installed"/"example"/"dataset"/self.snapshot
        dataset=trainer_worker.read_dataset(directory)
        class Tokenizer:
            def apply_chat_template(self,messages,tokenize,add_generation_prompt):
                return [1,2] if add_generation_prompt else [1,2,3,4]
        row=trainer_worker.encode(Tokenizer(),dataset["train"][0],4)
        self.assertEqual(row["labels"],[-100,-100,3,4])
        with self.assertRaises(ValueError): trainer_worker.encode(Tokenizer(),dataset["train"][0],3)
        (directory/"validation.jsonl").write_bytes((directory/"train.jsonl").read_bytes())
        with self.assertRaises(ValueError): trainer_worker.read_dataset(directory)
    def _fake_worker(self,code):
        directory=self.root/"core";directory.mkdir()
        (directory/"trainer_worker.py").write_text(code,encoding="utf-8")
    def test_supervisor_publish_and_status(self):
        self._fake_worker("""
import json,sys
from pathlib import Path
c=json.loads(Path(sys.argv[1]).read_text())
print('ARANDU_EVENT '+json.dumps({'kind':'phase','message':'Synthetic','total':1}),flush=True)
print('ARANDU_EVENT '+json.dumps({'kind':'metric','step':1,'loss':1.0}),flush=True)
p=Path(c['output']);p.mkdir()
(p/'adapter_model.safetensors').write_bytes(b'synthetic')
(p/'adapter_config.json').write_text('{}')
(p/'report.json').write_text('{"synthetic": true}')
""")
        with patch("core.trainer.interpreter",return_value=Path(sys.executable)):
            self.manager.start("example",self.fields)
            self.manager.thread.join(timeout=10)
        info=self.manager.info("example")
        self.assertEqual(info["job"]["state"],"completed")
        self.assertEqual(info["job"]["step"],1)
        self.assertEqual(len(info["adapters"]),1)
        self.assertFalse((self.root/"data"/"trainer.lock").exists())
        self.assertEqual((self.weights/"model.safetensors").read_bytes(),b"synthetic placeholder")
    def test_cancellation_does_not_publish(self):
        self._fake_worker("import time;time.sleep(60)")
        with patch("core.trainer.interpreter",return_value=Path(sys.executable)):
            self.manager.start("example",self.fields)
            with self.assertRaises(ValueError): self.manager.start("example",self.fields)
            self.manager.cancel("example")
            self.manager.thread.join(timeout=10)
        self.assertEqual(self.manager.info("example")["job"]["state"],"cancelled")
        self.assertEqual(self.manager.info("example")["adapters"],[])
    def test_failure_no_adapter(self):
        self._fake_worker("raise SystemExit(1)")
        with patch("core.trainer.interpreter",return_value=Path(sys.executable)):
            self.manager.start("example",self.fields)
            self.manager.thread.join(timeout=10)
        self.assertEqual(self.manager.info("example")["job"]["state"],"failed")
        self.assertFalse((self.root/"data"/"trainer.lock").exists())
    def test_api_read_only_status(self):
        status=self.call("trainer_status",skill="example")
        self.assertIn(self.snapshot,status["snapshots"])
        self.assertFalse(status["busy"])
        with patch("core.trainer._gpu",return_value=[]):
            hw=self.call("trainer_hardware")
        self.assertFalse(hw["environment"])
        self.assertTrue(next(m for m in hw["models"] if m["id"]=="qwen")["ready"])

if __name__=="__main__":unittest.main()
