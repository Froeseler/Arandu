"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="arandu-token"]').content;
let catalog, current, selected, busy = false;
let draft=null, draftComplete=false, pendingProfile=null;
const profileFields=["title","id","description","keywords","instructions"];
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
function view(name,crumb){for(const id of ["home","create","detail","chat"])$(id+"-view").hidden=id!==name;$("crumb").textContent=crumb;document.querySelectorAll(".nav").forEach(n=>n.classList.toggle("active",name==="home"?n.id==="nav-home":name==="chat"?n.id==="nav-chat":name==="detail"&&n.dataset.sid===selected));}
function showHome(){if(busy)return;task("Encerrando prévia…",async()=>{await discardDraft();selected=null;view("home","Visão geral");clearFeedback();});}
function showCreate(){if(busy)return;task("Abrindo formulário…",async()=>{await discardDraft();selected=null;view("create","Nova Super Skill");clearFeedback();$("create-form").reset();$("design-result").hidden=true;});}
function renderCatalog(){
 const previousSkill=$("chat-skill").value, previousModel=$("chat-model").value, previousDesign=$("design-model").value;
 $("chat-skill").replaceChildren(new Option("Automático — consultar bases de conhecimento","auto"));
 for(const skill of catalog.skills.filter(x=>!x.manual_only))$("chat-skill").append(new Option(skill.title,skill.id));
 $("chat-model").replaceChildren(new Option("Automático (Ollama local)","auto"));
 for(const model of catalog.models)$("chat-model").append(new Option(model.name,model.id));
 if([...$("chat-skill").options].some(o=>o.value===previousSkill))$("chat-skill").value=previousSkill;
 if([...$("chat-model").options].some(o=>o.value===previousModel))$("chat-model").value=previousModel;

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
 if([...$("design-model").options].some(o=>o.value===previousDesign))$("design-model").value=previousDesign;
}
async function refreshCatalog(){catalog=await api("catalog");renderCatalog();}
function tab(name){for(const button of document.querySelectorAll(".tab")){const active=button.dataset.tab===name;button.classList.toggle("active",active);button.setAttribute("aria-selected",String(active));}for(const x of document.querySelectorAll(".tab-panel"))x.hidden=x.id!=="tab-"+name;}
function renderDetail(data){
 current=data;const {skill,documents,index,memory,examples}=data;
 $("detail-id").textContent=skill.id;$("detail-title").textContent=skill.title;$("detail-description").textContent=skill.description;$("doc-count").textContent=documents.length;
 $("index-state").textContent=({current:"Atualizado",missing:"Não criado",outdated:"Desatualizado",needs_rebuild:"Recriar"})[index.index_state]||index.index_state;
 $("index-info").textContent=index.passages===null?"Recuperação lexical":index.passages+" fragmentos indexados";
 $("example-count").textContent=examples.length;const train=examples.filter(x=>x.split==="train").length;$("example-split").textContent=train+" treino / "+(examples.length-train)+" validação";
 const pdfs=index.pdf_summary||[];
 $("pdf-info").textContent=pdfs.length?pdfs.reduce((n,p)=>n+p.pages,0)+" páginas PDF · "+pdfs.reduce((n,p)=>n+(p.ocr_pages||[]).length,0)+" lidas por OCR · "+pdfs.reduce((n,p)=>n+p.pages_without_text.length,0)+" sem texto":"";
 $("ocr-form").elements.enabled.checked=data.ocr.enabled; $("ocr-form").elements.language.value=data.ocr.language;
 $("ocr-info").textContent=data.ocr.enabled?"OCR ativo: "+data.ocr.language:"OCR desativado (configuração da skill)";
 $("document-list").replaceChildren();if(!documents.length)$("document-list").append(el("p","Nenhum documento adicionado.","empty"));
 for(const d of documents){const row=el("div",undefined,"item"),body=el("div");body.append(el("strong",d.name),el("p",(d.bytes/1024).toFixed(1)+" KiB"));row.append(body);$("document-list").append(row);}
 $("example-list").replaceChildren();if(!examples.length)$("example-list").append(el("p","Nenhum exemplo revisado.","empty"));
 for(const ex of examples){const row=el("div",undefined,"item"),body=el("div"),button=el("button","Remover","secondary");body.append(el("span",ex.split==="train"?"Treinamento":"Validação","tag"),el("strong",ex.question),el("p",ex.answer));button.onclick=()=>{if(confirm("Remover este exemplo do dataset ativo? Snapshots exportados não serão alterados."))task("Removendo exemplo…",async()=>{renderDetail(await api("example_remove",{skill:selected,id:ex.id}));feedback("Exemplo removido.");});};row.append(body,button);$("example-list").append(row);}
 $("instruction-text").textContent=skill.instructions;$("instruction-text").hidden=data.editable;$("edit-form").hidden=!data.editable;$("edit-form").elements.instructions.value=skill.instructions;$("memory-toggle").textContent=memory.enabled?"Desativar memória":"Ativar memória";
}
function openSkill(id){return task("Carregando especialista…",async()=>{await discardDraft();const data=await api("detail",{skill:id});selected=id;renderDetail(data);view("detail",data.skill.title);tab("knowledge");$("test-result").hidden=true;$("export-result").textContent="";$("example-form").reset();$("test-form").reset();$("upload-form").reset();});}
for(const id of ["nav-create","hero-create","library-create"])$(id).onclick=showCreate;
$("nav-home").onclick=showHome;$("cancel-create").onclick=showHome;
for(const b of document.querySelectorAll(".tab"))b.onclick=()=>{if(!busy){tab(b.dataset.tab);if(b.dataset.tab==="training")refreshTrainer(true);}};
function clearProfile(restore=false){
 if(restore&&pendingProfile){
  const form=$("create-form").elements;
  for(const key of profileFields)form[key].value=pendingProfile[key];
 }
 pendingProfile=null;$("design-result").hidden=true;
}
async function discardDraft(){
 clearProfile(true);
 if(draft){await api("draft_discard",{draft});draft=null;}
 draftComplete=false;
}
async function prepareDraft(files){
 if(draft&&draftComplete)return;
 await discardDraft();
 if(!files.length)return;
 draft=(await api("draft_begin")).draft;
 for(const f of files)await uploadFile(null,f,draft);
 draftComplete=true;
}
async function analyzeFiles(files){
 const form=$("create-form").elements, enabled=form.ocr.checked;
 await prepareDraft(files);
 if(!draft)return;
 feedback("Identificando o assunto com o modelo local…","busy");
 const result=await api("draft_analyze",{draft,model:$("design-model").value,ocr:enabled});
 pendingProfile=Object.fromEntries(profileFields.map(k=>[k,form[k].value]));
 for(const key of profileFields)form[key].value=key==="keywords"?result.suggestion.keywords.join(", "):result.suggestion[key];
 $("design-sample").textContent=result.model+" · "+result.sampled.length+" de "+result.total_files+" arquivo(s) amostrado(s)";
 $("design-state").textContent="Campos preenchidos abaixo. Revise e edite o que desejar. Aceitar não cria o especialista; a criação ainda depende da sua confirmação.";
 $("design-result").hidden=false;
 feedback("Sugestão preenchida. Revise e aceite ou rejeite.");
}
$("create-files").onchange=()=>{
 const files=[...$("create-files").files];
 task("Preparando análise dos documentos…",async()=>{await discardDraft();if(files.length)await analyzeFiles(files);});
};
$("design-button").onclick=()=>{
 const files=[...$("create-files").files];
 if(!files.length){feedback("Selecione documentos para analisar.","error");return;}
 task("Analisando documentos…",async()=>{clearProfile(true);await analyzeFiles(files);});
};
$("apply-design").onclick=()=>{clearProfile();feedback("Informações aceitas. Você ainda pode editá-las antes de criar.");};
$("reject-design").onclick=()=>{clearProfile(true);feedback("Sugestão rejeitada. Os documentos continuam disponíveis para criação manual.");};
$("create-form").onsubmit=e=>{
 e.preventDefault();
 if(pendingProfile){feedback("Aceite ou rejeite a sugestão antes de criar.","error");return;}
 const fields=Object.fromEntries(new FormData(e.target));const files=[...$("create-files").files];
 fields.ocr=fields.ocr==="on";fields.keywords=fields.keywords.split(",").map(x=>x.trim()).filter(Boolean);
 task("Criando especialista…",async()=>{
  if(files.length){await prepareDraft(files);fields.draft=draft;}
  await api("create",fields);draft=null;draftComplete=false;
  await refreshCatalog();selected=fields.id;renderDetail(await api("detail",{skill:selected}));view("detail",fields.title);tab("knowledge");
  $("test-result").hidden=true;$("export-result").textContent="";
  try{if(files.length)await indexAndContext(selected);feedback(files.length?"Especialista preparado e conectado ao chat.":"Especialista criado. Adicione materiais para preparar a base.");}
  finally{renderDetail(await api("detail",{skill:selected}));}
 });
};
$("edit-form").onsubmit=e=>{e.preventDefault();const value=e.target.elements.instructions.value;task("Salvando instruções…",async()=>{renderDetail(await api("instructions",{skill:selected,instructions:value}));feedback("Instruções salvas.");});};
async function uploadFile(sid,f,preview=null){
 const limit=f.name.toLowerCase().endsWith(".pdf")?2*1024*1024*1024:2*1024*1024;
 if(!f.size||f.size>limit)throw new Error("Arquivo vazio ou excede a proteção de tamanho: "+f.name);
 feedback("Importando "+f.name+"…","busy");
 const response=await fetch(preview?"/preview-upload":"/upload",{method:"POST",headers:{"Content-Type":"application/octet-stream","X-Arandu-Token":token,...(preview?{"X-Arandu-Draft":preview}:{"X-Arandu-Skill":sid}),"X-Arandu-Name":encodeURIComponent(f.name.normalize("NFC"))},body:f,cache:"no-store"});
 const result=await response.json();if(!response.ok)throw new Error(result.error||"Importação não concluída.");
}
async function indexAndContext(sid){
 feedback("Preparando índice RAG e OCR…","busy");
 const timer=setInterval(async()=>{try{const p=await api("index_progress");if(p.skill===sid)feedback("Indexando "+p.file+" ("+p.file_number+"/"+p.files+")"+(p.page?" · página "+p.page:""),"busy");}catch{}},1500);
 try{await api("index",{skill:sid});const result=await api("context_export",{skill:sid});$("context-result").textContent=result.path+" · "+result.passages+" fragmentos";}
 finally{clearInterval(timer);}
}
$("upload-form").onsubmit=e=>{e.preventDefault();const files=[...$("upload-file").files];if(!files.length)return;task("Importando documentos…",async()=>{try{for(const f of files)await uploadFile(selected,f);e.target.reset();await indexAndContext(selected);feedback("Conhecimento atualizado e conectado ao chat.");}finally{renderDetail(await api("detail",{skill:selected}));}});};
$("reindex").onclick=()=>task("Indexando acervo…",async()=>{await indexAndContext(selected);renderDetail(await api("detail",{skill:selected}));feedback("Índice e arquivo de contexto atualizados.");});
$("ocr-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task("Salvando configuração de OCR…",async()=>{renderDetail(await api("ocr_settings",{skill:selected,enabled:fields.enabled==="on",language:fields.language}));feedback("Configuração salva. Atualize o índice para aplicar.");});};
$("export-context").onclick=()=>task("Gerando contexto…",async()=>{const result=await api("context_export",{skill:selected});$("context-result").textContent=result.path+" · "+result.passages+" fragmentos";feedback("Arquivo de contexto gerado localmente.");});
function showSources(parent,result){
 if(!result.sources?.length)return;
 const group=el("div",undefined,"source-list");
 const failed=["invalid_citations","insufficient"].includes(result.status);
 group.append(el("h4",failed?"Trechos recuperados para conferência":"Trechos e referências"));
 if(result.status==="cited_unverified")group.append(el("p","IDs conferidos pelo Arandu; a correspondência factual ainda depende da leitura da fonte.","chat-source"));
 for(const source of result.sources){
  const details=el("details",undefined,"source-detail");
  details.open=failed;
  details.append(el("summary",source.id+" · "+source.source+(source.page?" · página "+source.page:"")+" · linhas "+source.first_line+"–"+source.last_line+(source.method==="ocr"?" · OCR":"")),el("pre",source.text||""));
  group.append(details);
 }
 parent.append(group);
}
let chatHistory=[];
$("nav-chat").onclick=()=>{if(!busy)task("Abrindo chat…",async()=>{await discardDraft();selected=null;view("chat","Chat com especialistas");clearFeedback();});};
$("chat-reset").onclick=()=>{chatHistory=[];$("chat-history").replaceChildren();};
$("chat-skill").onchange=()=>{$("chat-reset").click();};
$("chat-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task("Consultando especialistas locais…",async()=>{
 const context=chatHistory.join("\n").slice(-8192);
 const result=await api("chat",{...fields,context});
 const turn=el("div",undefined,"chat-turn");
 turn.append(el("strong","Você"),el("p",fields.prompt));
 const sid=result.routing?.selected||(fields.skill!=="auto"?fields.skill:null);
 turn.append(el("strong",sid?"Especialista: "+(catalog.skills.find(x=>x.id===sid)?.title||sid):"Arandu · sem especialista selecionado"),el("pre",result.answer));
 showSources(turn,result);
 $("chat-history").append(turn);chatHistory=(chatHistory.concat(fields.prompt.slice(-2048))).slice(-4);e.target.elements.prompt.value="";feedback("Consulta concluída.");
 });};
$("example-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task("Salvando exemplo…",async()=>{renderDetail(await api("example_add",{skill:selected,...fields}));e.target.reset();feedback("Exemplo salvo localmente.");});};
$("export-dataset").onclick=()=>task("Exportando snapshot…",async()=>{const result=await api("dataset_export",{skill:selected});$("export-result").textContent="Arquivos gerados em: "+result.directory;feedback("Dataset exportado. Nenhum treinamento executado.");});
$("memory-toggle").onclick=()=>task("Alterando memória…",async()=>{await api("memory",{skill:selected,enabled:!current.memory.enabled});renderDetail(await api("detail",{skill:selected}));feedback("Preferência de memória atualizada.");});
$("test-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task("Executando consulta local…",async()=>{$("test-result").hidden=true;const result=await api("test",{skill:selected,...fields});$("test-answer").textContent=result.answer;$("test-status").textContent=result.status;$("test-sources").replaceChildren();showSources($("test-sources"),result);$("test-result").hidden=false;feedback("Consulta concluída.");});};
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
