"""Worker PEFT isolado do servidor; dependências pesadas importadas somente na execução."""
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import time

def emit(kind,**fields):
    print("ARANDU_EVENT "+json.dumps({"kind":kind,**fields},ensure_ascii=False,allow_nan=False),flush=True)

def fingerprint(path):
    hashes={}
    for f in sorted(path.iterdir()):
        if f.name==".cache" and f.is_dir() and not f.is_symlink(): continue
        if not f.is_file() or f.is_symlink(): raise ValueError("Checkpoint alterado ou contém links.")
        h=hashlib.sha256()
        with f.open("rb") as stream:
            for chunk in iter(lambda:stream.read(8*1024*1024),b""): h.update(chunk)
        hashes[f.name]=h.hexdigest()
    return hashes

def read_dataset(directory):
    splits={}
    seen=set()
    for split in ("train","validation"):
        result=[]
        path=directory/(split+".jsonl")
        if path.is_symlink() or path.stat().st_size>80*1024*1024: raise ValueError("Dataset inválido ou grande demais.")
        for line in path.read_text(encoding="utf-8").splitlines():
            row=json.loads(line)
            messages=row.get("messages") if isinstance(row,dict) else None
            if not isinstance(messages,list) or len(messages)!=3: raise ValueError("Dataset deve conter system/user/assistant.")
            for msg,role in zip(messages,("system","user","assistant")):
                if not isinstance(msg,dict) or msg.get("role")!=role or not isinstance(msg.get("content"),str) or not msg["content"].strip() or len(msg["content"])>65536:
                    raise ValueError("Mensagem inválida no dataset.")
            key=" ".join(messages[1]["content"].casefold().split())
            if key in seen: raise ValueError("Pergunta duplicada entre exemplos.")
            seen.add(key)
            result.append(messages)
            if len(seen)>1000: raise ValueError("Limite de 1000 exemplos excedido.")
        if not result: raise ValueError("Treino e validação devem conter exemplos.")
        splits[split]=result
    return splits

def encode(tokenizer,messages,max_length):
    # Prefixo exato: jamais treinar os tokens de instrução/pergunta.
    prefix=tokenizer.apply_chat_template(messages[:2],tokenize=True,add_generation_prompt=True)
    ids=tokenizer.apply_chat_template(messages,tokenize=True,add_generation_prompt=False)
    if not isinstance(prefix,list) or not isinstance(ids,list) or ids[:len(prefix)]!=prefix or len(ids)<=len(prefix):
        raise ValueError("Chat template não preserva o prefixo da resposta; use checkpoint Instruct compatível.")
    if len(ids)>max_length:
        raise ValueError("Um exemplo excede o contexto configurado; ajuste o limite ou revise o dataset. Não houve truncamento.")
    return {"ids":ids,"labels":[-100]*len(prefix)+ids[len(prefix):],"prefix":prefix}

def train(config):
    try:
        import torch
        import transformers
        import peft
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    except ImportError as exc:
        raise RuntimeError("Instale PyTorch, Transformers e PEFT no ambiente de treinamento.") from exc
    start=time.monotonic()
    torch.manual_seed(42); random.seed(42)
    cuda=config["device"]=="cuda"
    quant=config["method"]=="qlora"
    if cuda:
        if not torch.cuda.is_available(): raise RuntimeError("CUDA indisponível no PyTorch; verifique driver e wheel CUDA.")
        # Operação real para detectar arquitetura CUDA não suportada.
        torch.zeros(1,device="cuda:0").add_(1);torch.cuda.synchronize()
    if quant:
        try: import bitsandbytes as bnb
        except ImportError as exc: raise RuntimeError("QLoRA exige bitsandbytes no ambiente de treino.") from exc
        if not cuda or torch.cuda.get_device_capability(0)<(6,0): raise RuntimeError("NF4 exige GPU NVIDIA compatível (Pascal ou superior).")
    weights=Path(config["weights"])
    emit("phase",message="Verificando identidade dos pesos-base...")
    identity=fingerprint(weights)
    # Hashes incluem config, pesos e tokenizer; a mensagem de referência não sai do processo.
    dataset=read_dataset(Path(config["dataset"]))
    tokenizer=AutoTokenizer.from_pretrained(str(weights),local_files_only=True,trust_remote_code=False)
    if not tokenizer.chat_template: raise ValueError("Checkpoint sem chat template; use modelo Instruct.")
    encoded={split:[encode(tokenizer,m,config["max_length"]) for m in rows] for split,rows in dataset.items()}
    opts={"local_files_only":True,"trust_remote_code":False,"use_safetensors":True,
          "torch_dtype":torch.float16 if cuda else torch.float32,
          "attn_implementation":"eager"}
    if quant:
        opts.update(device_map={"":0},quantization_config=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type="nf4",bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.float16))
    emit("phase",message="Carregando modelo-base local...")
    model=AutoModelForCausalLM.from_pretrained(str(weights),**opts)
    if not quant: model.to("cuda:0" if cuda else "cpu")
    model.config.use_cache=False
    if quant: model=prepare_model_for_kbit_training(model,use_gradient_checkpointing=True)
    else:
        model.gradient_checkpointing_enable()
        model.enable_input_require_grads()
    model=get_peft_model(model,LoraConfig(r=config["rank"],lora_alpha=2*config["rank"],lora_dropout=0.05,bias="none",task_type="CAUSAL_LM",target_modules="all-linear" if quant else ["q_proj","v_proj"]))
    params=[p for p in model.parameters() if p.requires_grad]
    if not params: raise RuntimeError("Nenhum parâmetro treinável encontrado.")
    # AdamW atualiza somente parâmetros do adapter, não o modelo-base.
    optimizer=torch.optim.AdamW(params,lr=config["learning_rate"])
    scaler=torch.amp.GradScaler("cuda",enabled=cuda,init_scale=128.)
    device=torch.device("cuda:0" if cuda else "cpu")
    def loss_for(row):
        ids=torch.tensor([row["ids"]],dtype=torch.long,device=device)
        labels=torch.tensor([row["labels"]],dtype=torch.long,device=device)
        with torch.autocast(device_type=device.type,dtype=torch.float16,enabled=cuda):
            return model(input_ids=ids,attention_mask=torch.ones_like(ids),labels=labels).loss
    def evaluate():
        model.eval(); losses=[]
        with torch.no_grad():
            for row in encoded["validation"]:
                value=float(loss_for(row).item())
                if not math.isfinite(value): raise RuntimeError("Loss de validação não finita.")
                losses.append(value)
        return sum(losses)/len(losses)
    def generate(row):
        model.eval()
        ids=torch.tensor([row["prefix"]],dtype=torch.long,device=device)
        context=getattr(model.config,"max_position_embeddings",config["max_length"])
        count=min(80,context-len(row["prefix"]))
        if count<=0: return ""
        with torch.no_grad():
            out=model.generate(input_ids=ids,attention_mask=torch.ones_like(ids),max_new_tokens=count,do_sample=False,pad_token_id=tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id)
        return tokenizer.decode(out[0,len(row["prefix"]):],skip_special_tokens=True)[:4000]
    emit("phase",message="Validando modelo original...")
    with model.disable_adapter():
        baseline=evaluate()
        before=generate(encoded["validation"][0])
    total=math.ceil(len(encoded["train"])/config["accumulation"])*config["epochs"]
    emit("phase",message="Treinando somente o adapter...",total=total)
    step=0; metrics=[]
    for epoch in range(config["epochs"]):
        model.train()
        rows=list(encoded["train"]); random.Random(42+epoch).shuffle(rows)
        for offset in range(0,len(rows),config["accumulation"]):
            batch=rows[offset:offset+config["accumulation"]]
            optimizer.zero_grad(set_to_none=True)
            losses=[]
            for row in batch:
                loss=loss_for(row)
                value=float(loss.detach().item())
                if not math.isfinite(value): raise RuntimeError("Loss não finita; reduza a taxa ou verifique a precisão.")
                losses.append(value)
                scaler.scale(loss/len(batch)).backward()
            scaler.unscale_(optimizer)
            norm=torch.nn.utils.clip_grad_norm_(params,1.0)
            if not math.isfinite(float(norm)): raise RuntimeError("Gradientes não finitos; ajuste a precisão ou taxa.")
            scaler.step(optimizer);scaler.update()
            step+=1
            metric={"step":step,"epoch":epoch+1,"loss":sum(losses)/len(losses),"elapsed_s":round(time.monotonic()-start,1),
                    "vram_allocated_mib":round(torch.cuda.memory_allocated()/1048576,1) if cuda else None}
            metrics.append(metric);emit("metric",**metric)
    emit("phase",message="Validando modelo especializado...")
    after_loss=evaluate()
    after=generate(encoded["validation"][0])
    emit("phase",message="Verificando integridade dos pesos-base e salvando adapter...")
    if identity!=fingerprint(weights): raise RuntimeError("Checkpoint base mudou durante o treino. Adapter não publicado.")
    output=Path(config["output"]); output.mkdir()
    model.save_pretrained(str(output),safe_serialization=True)
    # PEFT pode registrar caminho absoluto; substituímos por ID lógico + fingerprint no relatório.
    adapter_config=output/"adapter_config.json"
    meta=json.loads(adapter_config.read_text(encoding="utf-8"))
    meta["base_model_name_or_path"]=config["model"]
    adapter_config.write_text(json.dumps(meta,indent=2),encoding="utf-8")
    report={"model":config["model"],"architecture":model.config.model_type,"method":config["method"],
            "snapshot":config["snapshot"],"base_fingerprints":identity,"train_examples":len(dataset["train"]),
            "validation_examples":len(dataset["validation"]),"trainable_parameters":sum(p.numel() for p in params),
            "before_loss":baseline,"after_loss":after_loss,"comparison":{"question":dataset["validation"][0][1]["content"],
                "reference":dataset["validation"][0][2]["content"],"before":before,"after":after},
            "metrics":metrics,"configuration":{k:config[k] for k in ("rank","epochs","max_length","accumulation","learning_rate","device")},
            "versions":{"torch":str(torch.__version__),"transformers":transformers.__version__,"peft":peft.__version__},
            "elapsed_s":round(time.monotonic()-start,1)}
    (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,allow_nan=False),encoding="utf-8")

if __name__=="__main__":
    try:
        train(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    except (ValueError,RuntimeError,ImportError) as exc:
        # Mensagens de bibliotecas podem incluir conteúdo; use diagnóstico genérico para erros inesperados.
        emit("error",message=str(exc)[:300]);sys.exit(1)
    except Exception:
        emit("error",message="Falha no worker; verifique arquivos, compatibilidade e memória disponível.");sys.exit(1)
