"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="arandu-token"]').content;
let catalog, current, selected, busy = false;
const glyph = id => id === "training" ? "◈" : id === "documents" ? "▤" : id === "interface" ? "✳" : "✦";
const el=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
function feedback(message,type="ok"){const node=$("feedback");node.textContent=message;node.className="feedback "+type;node.hidden=false;}
function clearFeedback(){$("feedback").hidden=true;}
async function api(action,data={}) {
 const response=await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Arandu-Token":token},body:JSON.stringify({action,...data}),cache:"no-store"});
 const result=await response.json();
 if(!response.ok) throw new Error(result.error || "Operação não concluída.");
 return result;
}
async function task(label,work){
 if(busy)return;
 busy=true;feedback(label,"busy");
 document.querySelectorAll("button,input,textarea,select").forEach(x=>x.disabled=true);
 try{await work();if($("feedback").classList.contains("busy"))clearFeedback();}
 catch(error){feedback(error.message,"error");}
 finally{busy=false;document.querySelectorAll("button,input,textarea,select").forEach(x=>x.disabled=false);}
}
function view(name,crumb){for(const id of ["home","create","detail"])$(id+"-view").hidden=id!==name;$("crumb").textContent=crumb;document.querySelectorAll(".nav").forEach(n=>n.classList.toggle("active",name==="home"?n.id==="nav-home":name==="detail"&&n.dataset.sid===selected));}
function showHome(){if(busy)return;selected=null;view("home","Visão geral");clearFeedback();}
function showCreate(){if(busy)return;selected=null;view("create","Nova Super Skill");clearFeedback();$("create-form").reset();$("design-result").hidden=true;}
function renderCatalog(){
 $("skill-count").textContent=catalog.skills.length;$("metric-skills").textContent=catalog.skills.length;$("metric-models").textContent=catalog.models.length;$("version").textContent="Arandu "+catalog.version;
 $("skill-list").replaceChildren();$("skill-cards").replaceChildren();
 for(const skill of catalog.skills){
  const nav=el("button",undefined,"nav");nav.dataset.sid=skill.id;nav.append(el("span",glyph(skill.id),"nav-symbol"),el("span",skill.title));nav.onclick=()=>openSkill(skill.id);$("skill-list").append(nav);
  const card=el("button",undefined,"skill-card");card.append(el("span",glyph(skill.id),"card-glyph"),el("strong",skill.title),el("p",skill.description||"Especialista local"),el("span","Abrir workspace →","card-link"));card.onclick=()=>openSkill(skill.id);$("skill-cards").append(card);
 }
 $("test-model").replaceChildren(new Option("Automático (Ollama local)","auto"));
 for(const model of catalog.models)$("test-model").append(new Option(model.name+(model.backend==="demo"?" — demonstração":""),model.id));
 $("design-model").replaceChildren(new Option("Automático (Ollama local)","auto"));
 for(const model of catalog.models.filter(x=>x.backend==="ollama"))$("design-model").append(new Option(model.name,model.id));
}
async function refreshCatalog(){catalog=await api("catalog");renderCatalog();}
function tab(name){for(const button of document.querySelectorAll(".tab")){const active=button.dataset.tab===name;button.classList.toggle("active",active);button.setAttribute("aria-selected",String(active));}for(const x of document.querySelectorAll(".tab-panel"))x.hidden=x.id!=="tab-"+name;}
function renderDetail(data){
 current=data;const {skill,documents,index,memory,examples}=data;
 $("detail-id").textContent=skill.id;$("detail-title").textContent=skill.title;$("detail-description").textContent=skill.description;$("doc-count").textContent=documents.length;
 $("index-state").textContent=({current:"Atualizado",missing:"Não criado",outdated:"Desatualizado",needs_rebuild:"Recriar"})[index.index_state]||index.index_state;
 $("index-info").textContent=index.passages===null?"Recuperação lexical":index.passages+" fragmentos indexados";
 $("example-count").textContent=examples.length;const train=examples.filter(x=>x.split==="train").length;$("example-split").textContent=train+" treino / "+(examples.length-train)+" validação";
 $("document-list").replaceChildren();if(!documents.length)$("document-list").append(el("p","Nenhum documento adicionado.","empty"));
 for(const d of documents){const row=el("div",undefined,"item"),body=el("div");body.append(el("strong",d.name),el("p",(d.bytes/1024).toFixed(1)+" KiB"));row.append(body);$("document-list").append(row);}
 $("example-list").replaceChildren();if(!examples.length)$("example-list").append(el("p","Nenhum exemplo revisado.","empty"));
 for(const ex of examples){const row=el("div",undefined,"item"),body=el("div"),button=el("button","Remover","secondary");body.append(el("span",ex.split==="train"?"Treinamento":"Validação","tag"),el("strong",ex.question),el("p",ex.answer));button.onclick=()=>{if(confirm("Remover este exemplo do dataset ativo? Snapshots exportados não serão alterados."))task("Removendo exemplo…",async()=>{renderDetail(await api("example_remove",{skill:selected,id:ex.id}));feedback("Exemplo removido.");});};row.append(body,button);$("example-list").append(row);}
 $("instruction-text").textContent=skill.instructions;$("instruction-text").hidden=data.editable;$("edit-form").hidden=!data.editable;$("edit-form").elements.instructions.value=skill.instructions;$("memory-toggle").textContent=memory.enabled?"Desativar memória":"Ativar memória";
}
function openSkill(id){return task("Carregando especialista…",async()=>{const data=await api("detail",{skill:id});selected=id;renderDetail(data);view("detail",data.skill.title);tab("knowledge");$("test-result").hidden=true;$("export-result").textContent="";$("example-form").reset();$("test-form").reset();$("upload-form").reset();});}
for(const id of ["nav-create","hero-create","library-create"])$(id).onclick=showCreate;
$("nav-home").onclick=showHome;$("cancel-create").onclick=showHome;
for(const b of document.querySelectorAll(".tab"))b.onclick=()=>{if(!busy){tab(b.dataset.tab);if(b.dataset.tab==="training")refreshTrainer(true);}};
$("create-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));fields.keywords=fields.keywords.split(",").map(x=>x.trim()).filter(Boolean);task("Criando skill…",async()=>{await api("create",fields);await refreshCatalog();const data=await api("detail",{skill:fields.id});selected=fields.id;renderDetail(data);view("detail",data.skill.title);tab("knowledge");$("test-result").hidden=true;$("export-result").textContent="";feedback("Super Skill criada com sucesso.");});};
$("design-button").onclick=()=>{const f=$("create-form").elements;const title=f.title.value,description=f.description.value;task("Gerando sugestão no modelo local…",async()=>{const out=await api("design",{title,description,model:$("design-model").value});$("design-text").textContent=out.suggestion;$("design-result").hidden=false;feedback("Sugestão gerada. Revise antes de usar.");});};
$("apply-design").onclick=()=>{$("create-form").elements.instructions.value=$("design-text").textContent.slice(0,16000);$("design-result").hidden=true;};
$("edit-form").onsubmit=e=>{e.preventDefault();const value=e.target.elements.instructions.value;task("Salvando instruções…",async()=>{renderDetail(await api("instructions",{skill:selected,instructions:value}));feedback("Instruções salvas.");});};
function toBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(",")[1]);reader.onerror=()=>reject(new Error("Não foi possível ler o arquivo."));reader.readAsDataURL(file);});}
$("upload-form").onsubmit=e=>{e.preventDefault();const f=$("upload-file").files[0];if(!f)return;task("Importando documento local…",async()=>{const limit=f.name.toLowerCase().endsWith(".pdf")?32*1024*1024:2*1024*1024;if(f.size>limit)throw new Error("Arquivo excede o limite.");await api("upload",{skill:selected,name:f.name,content:await toBase64(f)});e.target.reset();renderDetail(await api("detail",{skill:selected}));feedback("Documento importado. Atualize o índice para preparar a busca.");});};
$("reindex").onclick=()=>task("Indexando acervo. PDFs e OCR podem levar tempo…",async()=>{await api("index",{skill:selected});renderDetail(await api("detail",{skill:selected}));feedback("Índice atualizado.");});
$("example-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task("Salvando exemplo…",async()=>{renderDetail(await api("example_add",{skill:selected,...fields}));e.target.reset();feedback("Exemplo salvo localmente.");});};
$("export-dataset").onclick=()=>task("Exportando snapshot…",async()=>{const result=await api("dataset_export",{skill:selected});$("export-result").textContent="Arquivos gerados em: "+result.directory;feedback("Dataset exportado. Nenhum treinamento executado.");});
$("memory-toggle").onclick=()=>task("Alterando memória…",async()=>{await api("memory",{skill:selected,enabled:!current.memory.enabled});renderDetail(await api("detail",{skill:selected}));feedback("Preferência de memória atualizada.");});
$("test-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task("Executando consulta local…",async()=>{$("test-result").hidden=true;const result=await api("test",{skill:selected,...fields});$("test-answer").textContent=result.answer;$("test-status").textContent=result.status;$("test-sources").replaceChildren();for(const source of result.sources||[]){const row=el("div",undefined,"item");row.append(el("div",source.id+" · "+source.source+(source.page?" · página "+source.page:"")+" · linhas "+source.first_line+"–"+source.last_line));$("test-sources").append(row);}$("test-result").hidden=false;feedback("Consulta concluída.");});};
let trainerPolling=false, trainerKnown=null, trainerHardware=null;
function trainerCard(title,main,sub){const d=el("div");d.append(el("small",title),el("strong",main),el("small",sub));return d;}
function renderHardware(data){
 trainerHardware=data;
 const h=$("trainer-hardware");h.replaceChildren();
 h.append(trainerCard("Ambiente",data.environment?"Encontrado":"Não instalado",data.environment?"Dependências verificadas ao iniciar.":"Siga o README para instalar o ambiente da Super Skill Treinamento."));
 h.append(trainerCard("CPU / RAM",String(data.cpu_threads||"—")+" threads",data.ram?Math.round(data.ram.available_mib/1024)+" GB livres / "+Math.round(data.ram.total_mib/1024)+" GB":"Memória não detectada"));
 for(const gpu of data.gpus)h.append(trainerCard("GPU NVIDIA",gpu.name,(gpu.used_mib??"—")+" / "+(gpu.total_mib??"—")+" MiB • "+(gpu.utilization??"—")+"% • "+(gpu.temperature??"—")+" °C"));
 if(!data.gpus.length)h.append(trainerCard("GPU","Não detectada","nvidia-smi indisponível ou sem GPU."));
 const sel=$("trainer-model"),previous=sel.value;sel.replaceChildren(new Option("Selecione um checkpoint",""));
 for(const model of data.models){const o=new Option(model.id+" — "+(model.ready?"local":"indisponível"),model.id);o.disabled=!model.ready;sel.append(o);h.append(trainerCard(model.id,model.ready?"Checkpoint pronto":"Checkpoint ausente",model.reason));}
 if([...sel.options].some(o=>o.value===previous&&!o.disabled))sel.value=previous;
}
function plotLoss(metrics){
 const canvas=$("trainer-chart"),ctx=canvas.getContext("2d"),w=canvas.width,h=canvas.height;
 ctx.clearRect(0,0,w,h);ctx.fillStyle="#fff";ctx.fillRect(0,0,w,h);
 if(!metrics.length)return;
 const vals=metrics.map(m=>m.loss),low=Math.min(...vals),high=Math.max(...vals),span=Math.max(high-low,0.01);
 ctx.strokeStyle="#dfe7df";ctx.lineWidth=1;for(let i=0;i<=3;i++){const y=15+i*(h-30)/3;ctx.beginPath();ctx.moveTo(18,y);ctx.lineTo(w-18,y);ctx.stroke();}
 ctx.strokeStyle="#216b53";ctx.fillStyle="#216b53";ctx.lineWidth=2.5;ctx.beginPath();
 metrics.forEach((m,i)=>{const x=18+(w-36)*i/Math.max(metrics.length-1,1),y=h-15-(h-30)*(m.loss-low)/span;if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});ctx.stroke();
 if(metrics.length===1){ctx.beginPath();ctx.arc(18,h-15,4,0,Math.PI*2);ctx.fill();}
}
function renderTrainer(data){
 trainerKnown=data;
 const snap=$("trainer-snapshot"),old=snap.value;snap.replaceChildren(new Option("Selecione um snapshot",""));
 for(const name of data.snapshots)snap.append(new Option(name,name));
 if(data.snapshots.includes(old))snap.value=old;else if(data.snapshots.length)snap.value=data.snapshots[0];
 const job=data.job,active=job&&["starting","running","cancelling"].includes(job.state);
 $("trainer-cancel").hidden=!active;
 $("trainer-start").disabled=data.busy||!trainerHardware?.environment||!data.snapshots.length;
 $("trainer-progress").hidden=!job;
 if(job){
  const labels={starting:"Preparando",running:"Em execução",cancelling:"Cancelando",cancelled:"Cancelado",failed:"Falhou",completed:"Concluído"};
  $("trainer-state").textContent=labels[job.state]||job.state;$("trainer-message").textContent=job.message;$("trainer-steps").textContent=job.step+" / "+(job.total??"—");
  const bar=$("trainer-bar");if(job.total){bar.max=job.total;bar.value=job.step;}else bar.removeAttribute("value");
  const latest=job.metrics.at(-1);$("trainer-loss").textContent=latest?latest.loss.toFixed(4):"—";$("trainer-vram").textContent=latest?.vram_allocated_mib!=null?latest.vram_allocated_mib+" MiB VRAM alocada":"";
  plotLoss(job.metrics);
 }
 const results=$("trainer-results");results.replaceChildren();
 for(const adapter of data.adapters){
  if(!adapter.report)continue;const r=adapter.report,div=el("div");
  div.append(el("h3","Adapter "+adapter.id),el("p",r.model+" · "+r.method.toUpperCase()+" · "+r.train_examples+" treino / "+r.validation_examples+" validação"),el("p","Loss de validação: "+r.before_loss.toFixed(4)+" → "+r.after_loss.toFixed(4)+" (menor é melhor neste conjunto; não comprova qualidade geral)."));
  if(r.comparison){div.append(el("strong","Pergunta de validação"),el("pre",r.comparison.question),el("strong","Modelo original"),el("pre",r.comparison.before),el("strong","Modelo especializado"),el("pre",r.comparison.after),el("strong","Resposta de referência"),el("pre",r.comparison.reference));}
  results.append(div);
 }
}
async function refreshTrainer(checkHardware=false){
 if(trainerPolling||busy||!selected||$("detail-view").hidden||$("tab-training").hidden)return;
 trainerPolling=true;const sid=selected;
 try{
  if(checkHardware||!trainerHardware){const hw=await api("trainer_hardware");if(selected===sid)renderHardware(hw);}
  const result=await api("trainer_status",{skill:sid});if(selected===sid&&!$("tab-training").hidden)renderTrainer(result);
 }catch(e){if(checkHardware)feedback(e.message,"error");}
 finally{trainerPolling=false;}
}
$("trainer-refresh").onclick=()=>refreshTrainer(true);
$("trainer-form").onsubmit=e=>{e.preventDefault();const raw=Object.fromEntries(new FormData(e.target));const fields={...raw,confirm:raw.confirm==="on"};for(const key of ["epochs","rank","max_length","accumulation","learning_rate"])fields[key]=Number(raw[key]);const sid=selected;task("Iniciando treinamento local…",async()=>{await api("trainer_start",{skill:sid,...fields});feedback("Worker iniciado. Acompanhe o progresso abaixo.");}).then(()=>refreshTrainer(false));};
$("trainer-cancel").onclick=()=>{if(confirm("Cancelar o treinamento em execução?"))task("Cancelando…",async()=>{await api("trainer_cancel",{skill:selected});feedback("Cancelamento solicitado.");}).then(()=>refreshTrainer(false));};
setInterval(()=>refreshTrainer(false),2000);setInterval(()=>{if(trainerKnown?.busy)refreshTrainer(true);},10000);
task("Carregando catálogo…",async()=>{await refreshCatalog();view("home","Visão geral");});
