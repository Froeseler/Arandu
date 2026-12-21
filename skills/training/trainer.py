"""Supervisor do treinador: valida entradas, executa worker local e publica adapters."""
from pathlib import Path
import json
import os
import re
import secrets
import subprocess
import threading
import time
import sys
import math

from core.catalog import load_models, load_skills
from core.skill_storage import folder, under

RUN_ID=re.compile(r"run-[0-9a-f]{16}")
SNAPSHOT=re.compile(r"snapshot-[0-9a-f]{16}")
SUPPORTED={"llama":{"llama"},"qwen":{"qwen2","qwen3"}}
_MANAGERS={}
_MANAGER_LOCK=threading.Lock()

def model_path(root,model):
    if model not in SUPPORTED or model not in load_models(root/"models"):
        raise ValueError("Selecione Llama ou Qwen do catálogo.")
    return under(root.resolve(),root.resolve()/"models"/model/"weights")

def _json_file(path,limit=4*1024*1024):
    with path.open("rb") as f: raw=f.read(limit+1)
    if len(raw)>limit: raise ValueError("Metadados grandes demais.")
    return json.loads(raw)

def check_weights(root,model):
    directory=model_path(root,model)
    if not directory.is_dir():
        raise ValueError("Coloque o checkpoint Hugging Face local em models/"+model+"/weights.")
    config=_json_file(under(root.resolve(),directory/"config.json"))
    if not isinstance(config,dict) or config.get("model_type") not in SUPPORTED[model] or config.get("auto_map") or config.get("quantization_config"):
        raise ValueError("Arquitetura incompatível, código customizado ou checkpoint já quantizado.")
    if not (directory/"tokenizer_config.json").is_file():
        raise ValueError("Checkpoint sem configuração de tokenizer.")
    files=[p for p in directory.iterdir() if not (p.name==".cache" and p.is_dir() and not p.is_symlink())]
    if len(files)>128 or any(p.is_symlink() or not p.is_file() for p in files):
        raise ValueError("Use uma pasta plana de arquivos locais sem links.")
    if any(p.suffix.lower() in (".bin",".pt",".pth",".pkl",".pickle",".py",".gguf") for p in files):
        raise ValueError("Use somente pesos safetensors, sem pickle, GGUF ou código.")
    if not any(p.suffix==".safetensors" for p in files):
        raise ValueError("Nenhum peso safetensors encontrado.")
    index=directory/"model.safetensors.index.json"
    if index.exists():
        mapping=_json_file(index).get("weight_map")
        if not isinstance(mapping,dict) or not mapping or any(not isinstance(n,str) or Path(n).name!=n or "/" in n or "\\" in n or not n.endswith(".safetensors") or not (directory/n).is_file() for n in mapping.values()):
            raise ValueError("Índice de pesos inválido.")
    elif not (directory/"model.safetensors").is_file():
        raise ValueError("Checkpoint sem model.safetensors ou índice de shards.")
    return directory

def interpreter(root):
    base=under(root.resolve(),root.resolve()/"skills"/"training"/".venv")
    if not base.exists():
        base=under(root.resolve(),root.resolve()/".trainer-venv") # compatibilidade com instalações existentes
    # O executável de venv no Linux é normalmente um symlink para Python do host.
    p=base/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    if not p.is_file():
        raise ValueError("Ambiente de treino ausente. Siga a instalação do README.")
    return p

def snapshots(root,sid):
    skill=folder(root,sid)
    if skill is None: raise ValueError("Skill inexistente.")
    directory=under(root.resolve(),skill/"dataset")
    if not directory.is_dir(): return []
    return [p.name for p in sorted(directory.iterdir(),reverse=True) if SNAPSHOT.fullmatch(p.name) and p.is_dir() and not p.is_symlink() and all((p/x).is_file() and not (p/x).is_symlink() for x in ("train.jsonl","validation.jsonl"))]

def _gpu():
    cmd=["nvidia-smi","--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu","--format=csv,noheader,nounits"]
    try:
        result=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=3,check=True)
        def number(s):
            try: return int(s.strip())
            except ValueError: return None
        return [{"name":parts[0].strip(),"total_mib":number(parts[1]),"used_mib":number(parts[2]),"utilization":number(parts[3]),"temperature":number(parts[4])} for line in result.stdout.splitlines() if len(parts:=line.split(","))==5]
    except (OSError,subprocess.SubprocessError): return []

def _ram():
    try:
        if sys.platform=="win32":
            import ctypes
            class MEMORY(ctypes.Structure):
                _fields_=[("length",ctypes.c_ulong),("load",ctypes.c_ulong)]+[(k,ctypes.c_ulonglong) for k in ("total","available","page_total","page_available","virtual_total","virtual_available","extended")]
            m=MEMORY();m.length=ctypes.sizeof(m)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return {"total_mib":m.total//1048576,"available_mib":m.available//1048576}
        if Path("/proc/meminfo").is_file():
            values={k:int(v.split()[0]) for k,v in (line.split(":",1) for line in Path("/proc/meminfo").read_text().splitlines())}
            return {"total_mib":values["MemTotal"]//1024,"available_mib":values["MemAvailable"]//1024}
    except (OSError,ValueError,KeyError): pass
    return None

PACKAGES=("torch","transformers","peft","accelerate","bitsandbytes","safetensors")
def dependency_versions(root):
    versions={name:None for name in PACKAGES}
    try:
        python=interpreter(root)
        script="import importlib.metadata as m,json; names="+repr(PACKAGES)+"; data={d.metadata.get('Name','').lower(): d.version for d in m.distributions()}; print(json.dumps({n:data.get(n) for n in names}))"
        completed=subprocess.run([str(python),"-I","-c",script],capture_output=True,text=True,timeout=8,check=True)
        data=json.loads(completed.stdout)
        if isinstance(data,dict):
            versions.update({name:data.get(name) for name in PACKAGES if isinstance(data.get(name),str)})
    except (ValueError,OSError,subprocess.SubprocessError):
        pass
    return versions

def hardware(root):
    models=[]
    for model in SUPPORTED:
        try:
            check_weights(root,model); ready=True; reason="Checkpoint local encontrado."
        except (ValueError,OSError,TypeError,AttributeError) as exc:
            ready=False; reason=str(exc)
        models.append({"id":model,"ready":ready,"reason":reason})
    try: interpreter(root); env=True
    except (ValueError,OSError): env=False
    return {"environment":env,"models":models,"gpus":_gpu(),"ram":_ram(),"cpu_threads":os.cpu_count(),"technologies":dependency_versions(root)}

def validate(root,sid,data):
    skill=load_skills(root/"skills").get(sid)
    if skill is None or skill.permissions or skill.manual_only:
        raise PermissionError("Escolha uma skill especialista ativa sem privilégios.")
    model=data.get("model")
    if not isinstance(model,str): raise ValueError("Modelo inválido.")
    weights=check_weights(root,model)
    snapshot=data.get("snapshot")
    if not isinstance(snapshot,str) or snapshot not in snapshots(root,sid):
        raise ValueError("Exporte e selecione um snapshot válido desta skill.")
    dataset=under(root.resolve(),folder(root,sid)/"dataset"/snapshot)
    method=data.get("method")
    device=data.get("device")
    if method not in ("lora","qlora") or device not in ("cuda","cpu") or (method=="qlora" and device!="cuda"):
        raise ValueError("QLoRA exige CUDA; LoRA permite CPU ou CUDA.")
    opts={}
    for name,default,low,high in (("epochs",1,1,5),("rank",8,2,32),("max_length",512,128,2048),("accumulation",4,1,16)):
        value=data.get(name,default)
        if type(value) is not int or not low<=value<=high: raise ValueError("Parâmetro inválido: "+name)
        opts[name]=value
    lr=data.get("learning_rate",0.0002)
    if type(lr) not in (float,int) or not math.isfinite(lr) or not 1e-6<=lr<=0.001: raise ValueError("Taxa de aprendizado inválida.")
    return {"model":model,"weights":str(weights),"dataset":str(dataset),"snapshot":snapshot,"method":method,"device":device,"learning_rate":lr,**opts}

def _report(path):
    if path.is_file():
        return _json_file(path)
    return None

class Supervisor:
    def __init__(self,root):
        self.root=root.resolve()
        self.lock=threading.RLock()
        self.job=None
        self.process=None
        self.thread=None
        self.cancelled=False
    def info(self,sid):
        with self.lock:
            job=json.loads(json.dumps(self.job)) if self.job and self.job["skill"]==sid else None
            active=bool(self.job and self.job["state"] in ("starting","running","cancelling"))
        skill=folder(self.root,sid)
        adapter=under(self.root,skill/"adapter")
        runs=[]
        if adapter.is_dir():
            for p in sorted(adapter.iterdir(),key=lambda x:x.stat().st_mtime,reverse=True):
                if RUN_ID.fullmatch(p.name) and p.is_dir() and not p.is_symlink() and (p/"report.json").is_file() and (p/"adapter_model.safetensors").is_file():
                    runs.append({"id":p.name,"report":_report(under(self.root,p/"report.json"))})
                    if len(runs)>=10: break
        return {"job":job,"busy":active,"snapshots":snapshots(self.root,sid),"adapters":runs}
    def start(self,sid,data):
        with self.lock:
            if self.job and self.job["state"] in ("starting","running","cancelling"):
                raise ValueError("Já existe um treinamento ativo.")
            config=validate(self.root,sid,data)
            python=interpreter(self.root)
            skill=folder(self.root,sid)
            state=under(self.root,skill/"state"/"training-runs")
            state.mkdir(parents=True,exist_ok=True)
            run="run-"+secrets.token_hex(8)
            stage=under(self.root,state/run)
            # Trava de projeto impede concorrência entre instâncias do Studio.
            lockfile=under(self.root,self.root/"skills"/"training"/"state"/"trainer.lock")
            lockfile.parent.mkdir(parents=True,exist_ok=True)
            if (self.root/"data"/"trainer.lock").exists():
                raise ValueError("Trava legada de treino encontrada. Confira se o worker anterior foi encerrado.")
            try:
                with lockfile.open("x",encoding="utf-8") as f: f.write(str(os.getpid()))
            except FileExistsError as exc:
                raise ValueError("Outro treinador está ativo ou existe trava de sessão interrompida. Consulte README.") from exc
            try:
                stage.mkdir()
                config["output"]=str(stage/"adapter")
                config["run"]=run
                request=stage/"request.json"
                request.write_text(json.dumps(config),encoding="utf-8")
                env=os.environ.copy()
                env.update({"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1","HF_DATASETS_OFFLINE":"1","HF_HUB_DISABLE_TELEMETRY":"1","TOKENIZERS_PARALLELISM":"false","PYTHONUNBUFFERED":"1"})
                env.pop("PYTHONPATH",None)
                self.process=subprocess.Popen([str(python),"-I",str(self.root/"skills"/"training"/"worker.py"),str(request)],cwd=self.root,env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding="utf-8",errors="replace")
                self.cancelled=False
                self.job={"id":run,"skill":sid,"state":"starting","message":"Preparando ambiente e checkpoint...","step":0,"total":None,"metrics":[],"created":time.time()}
                self.thread=threading.Thread(target=self._watch,args=(self.process,stage,skill,lockfile),daemon=True)
                self.thread.start()
                return dict(self.job)
            except BaseException:
                if self.process and self.process.poll() is None: self.process.kill();self.process.wait()
                lockfile.unlink(missing_ok=True)
                raise
    def _watch(self,process,stage,skill,lockfile):
        failure=None
        try:
            with process.stdout as stream:
                for line in stream:
                    if not line.startswith("ARANDU_EVENT "): continue
                    try: event=json.loads(line.removeprefix("ARANDU_EVENT "))
                    except ValueError: continue
                    with self.lock:
                        if self.cancelled: continue
                        kind=event.get("kind")
                        if kind=="phase":
                            self.job.update(state="running",message=str(event.get("message",""))[:300])
                            if type(event.get("total")) is int: self.job["total"]=event["total"]
                        if kind=="metric":
                            self.job.update(state="running",step=event["step"],message="Treinando adapter...")
                            self.job["metrics"].append(event)
                        if kind=="error": failure=str(event.get("message",""))[:300]
            code=process.wait()
            with self.lock:
                if self.cancelled:
                    self.job.update(state="cancelled",message="Treinamento cancelado.")
                elif code!=0:
                    self.job.update(state="failed",message=failure or "Worker falhou. Verifique dependências CUDA, checkpoint e memória.")
                else:
                    output=under(self.root,stage/"adapter")
                    if not all(under(self.root,output/name).is_file() for name in ("adapter_model.safetensors","adapter_config.json","report.json")):
                        raise RuntimeError("Worker não produziu adapter completo.")
                    destination=under(self.root,skill/"adapter"/self.job["id"])
                    destination.parent.mkdir(exist_ok=True)
                    if destination.exists(): raise RuntimeError("Destino de adapter já existe.")
                    output.rename(destination)
                    self.job.update(state="completed",message="Adapter salvo; pesos-base preservados.",adapter=str(destination.relative_to(self.root)))
        except Exception:
            if process.poll() is None: process.kill();process.wait()
            with self.lock: self.job.update(state="failed",message="Falha ao processar ou publicar o adapter.")
        finally:
            # Não publicar artefatos incompletos; staging permanece apenas em área privada.
            with self.lock:
                try: lockfile.unlink(missing_ok=True)
                finally: self.process=None
    def cancel(self,sid):
        with self.lock:
            if not self.job or self.job["skill"]!=sid or self.job["state"] not in ("starting","running","cancelling"):
                raise ValueError("Nenhum treinamento ativo nesta skill.")
            self.cancelled=True
            self.job.update(state="cancelling",message="Encerrando worker...")
            if self.process and self.process.poll() is None:
                process=self.process
                process.terminate()
                def escalate():
                    try: process.wait(timeout=8)
                    except subprocess.TimeoutExpired: process.kill()
                threading.Thread(target=escalate,daemon=True).start()
            return dict(self.job)
    def close(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                self.cancelled=True; self.process.terminate()
            thread=self.thread
        if thread: thread.join(timeout=8)
        with self.lock:
            if self.process and self.process.poll() is None: self.process.kill()
        if thread: thread.join(timeout=5)

def manager(root):
    with _MANAGER_LOCK:
        return _MANAGERS.setdefault(root.resolve(),Supervisor(root))
