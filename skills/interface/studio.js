"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="arandu-token"]').content;
let catalog, current, selected, busy = false;
const tr=window.ArduI18n.t;
let draft=null, draftComplete=false, pendingProfile=null;
const profileFields=["title","id","description","keywords","instructions"];
const glyph = id => id === "training" ? "◈" : id === "documents" ? "▤" : id === "interface" ? "✳" : "✦";
const el=(tag,text,cls)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;};
function feedback(message,type="ok"){const node=$("feedback");node.textContent=message;node.className="feedback "+type;node.hidden=false;}
function clearFeedback(){$("feedback").hidden=true;}
async function api(action,data={}) {
 const response=await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Arandu-Token":token},body:JSON.stringify({action,...data}),cache:"no-store"});
 const result=await response.json();
 if(!response.ok) throw new Error(result.error || tr("Operação não concluída."));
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
function view(name,crumb){for(const id of ["home","create","detail","chat"])$(id+"-view").hidden=id!==name;$("crumb").textContent=name==="detail"?crumb:tr(crumb);document.querySelectorAll(".nav").forEach(n=>n.classList.toggle("active",name==="home"?n.id==="nav-home":name==="chat"?n.id==="nav-chat":name==="detail"&&n.dataset.sid===selected));}
function showHome(){if(busy)return;task(tr("Encerrando prévia…"),async()=>{await discardDraft();selected=null;view("home",tr("Visão geral"));clearFeedback();});}
function showCreate(){if(busy)return;task(tr("Abrindo formulário…"),async()=>{await discardDraft();selected=null;view("create",tr("Nova Super Skill"));clearFeedback();$("create-form").reset();$("design-result").hidden=true;});}
function renderCatalog(){
 const previousSkill=$("chat-skill").value, previousModel=$("chat-model").value, previousDesign=$("design-model").value,previousTest=$("test-model").value;
 $("chat-skill").replaceChildren(new Option(tr("Automático — consultar bases de conhecimento"),"auto"));
 for(const skill of catalog.skills.filter(x=>!x.manual_only))$("chat-skill").append(new Option(skill.title,skill.id));
 $("chat-model").replaceChildren(new Option(tr("Automático (Ollama local)"),"auto"));
 for(const model of catalog.models){
  const option=new Option(model.remote?model.name+" — "+(model.configured?model.model:tr("Configurar API")):model.name,model.id);
  option.disabled=!!model.remote&&!model.configured;$("chat-model").append(option);
 }
 if([...$("chat-skill").options].some(o=>o.value===previousSkill))$("chat-skill").value=previousSkill;
 if([...$("chat-model").options].some(o=>o.value===previousModel&&!o.disabled))$("chat-model").value=previousModel;
 updateRemoteNotice();

 $("skill-count").textContent=catalog.skills.length;$("metric-skills").textContent=catalog.skills.length;$("metric-models").textContent=catalog.models.length;$("version").textContent="Arandu "+catalog.version;
 $("skill-list").replaceChildren();$("skill-cards").replaceChildren();
 for(const skill of catalog.skills){
  const nav=el("button",undefined,"nav");nav.dataset.sid=skill.id;nav.append(el("span",glyph(skill.id),"nav-symbol"),el("span",skill.title));nav.onclick=()=>openSkill(skill.id);$("skill-list").append(nav);
  const card=el("button",undefined,"skill-card");card.append(el("span",glyph(skill.id),"card-glyph"),el("strong",skill.title),el("p",skill.description||tr("Especialista local")),el("span",tr("Abrir workspace →"),"card-link"));card.onclick=()=>openSkill(skill.id);$("skill-cards").append(card);
 }
 $("test-model").replaceChildren(new Option(tr("Automático (Ollama local)"),"auto"));
 for(const model of catalog.models.filter(x=>!x.remote))$("test-model").append(new Option(model.name+(model.backend==="demo"?tr(" — demonstração"):""),model.id));
 if([...$("test-model").options].some(o=>o.value===previousTest))$("test-model").value=previousTest;
 $("design-model").replaceChildren(new Option(tr("Automático (Ollama local)"),"auto"));
 for(const model of catalog.models.filter(x=>x.backend==="ollama"))$("design-model").append(new Option(model.name,model.id));
 if([...$("design-model").options].some(o=>o.value===previousDesign))$("design-model").value=previousDesign;
}
async function refreshCatalog(){catalog=await api("catalog");renderCatalog();}
function tab(name){for(const button of document.querySelectorAll(".tab")){const active=button.dataset.tab===name;button.classList.toggle("active",active);button.setAttribute("aria-selected",String(active));}for(const x of document.querySelectorAll(".tab-panel"))x.hidden=x.id!=="tab-"+name;}
function renderExamples(examples){
 $("example-list").replaceChildren();if(!examples.length)$("example-list").append(el("p",tr("Nenhum exemplo revisado."),"empty"));
 for(const ex of examples){const row=el("div",undefined,"item"),body=el("div"),button=el("button",tr("Remover"),"secondary");body.append(el("span",ex.split==="train"?tr("Treinamento"):tr("Validação"),"tag"),el("strong",ex.question),el("p",ex.answer));if(ex.provenance)body.append(el("small",ex.provenance.source+(ex.provenance.section?" · "+ex.provenance.section:"")+(ex.provenance.page?tr(" · página ")+ex.provenance.page:"")));button.onclick=()=>{if(confirm(tr("Remover este exemplo do dataset ativo? Snapshots exportados não serão alterados.")))task(tr("Removendo exemplo…"),async()=>{renderDetail(await api("example_remove",{skill:selected,id:ex.id}));feedback(tr("Exemplo removido."));});};row.append(body,button);$("example-list").append(row);}
}
function renderDetail(data){
 current=data;const {skill,documents,index,memory,examples}=data;
 resetQA();renderQAApproved(examples);
 $("reference-document").replaceChildren(new Option(tr("Selecione um documento"),""));
 for(const d of documents)$("reference-document").append(new Option(d.name,d.name));
 $("reference-form").reset();
 $("chat-selected").hidden=skill.manual_only;
 $("agent-command").textContent='uv run --locked python main.py rag ask --skill '+skill.id+' --stdin';
 $("step-material").textContent=index.index_state==="current"&&index.passages>0?tr("Indexado"):tr("Pendente");
 const trainCount=examples.filter(x=>x.split==="train").length;
 $("step-examples").textContent=trainCount&&examples.length>trainCount?tr("Conjuntos presentes"):tr("Pendente");
 for(const id of ["step-dataset","step-run","step-evaluate"])$(id).textContent=tr("Verificar");
 for(const id of ["material-report","training-material-report"])$(id).replaceChildren();
 renderTechnologies(trainerHardware?.technologies||{});
 $("detail-id").textContent=skill.id;$("detail-title").textContent=skill.title;$("detail-description").textContent=skill.description;$("doc-count").textContent=documents.length;
 $("index-state").textContent=({current:tr("Atualizado"),missing:tr("Não criado"),outdated:tr("Desatualizado"),needs_rebuild:tr("Recriar")})[index.index_state]||index.index_state;
 $("index-info").textContent=index.passages===null?tr("Recuperação lexical"):index.passages+tr(" fragmentos indexados");
 $("example-count").textContent=examples.length;const train=examples.filter(x=>x.split==="train").length;$("example-split").textContent=train+tr(" treino / ")+(examples.length-train)+tr(" validação");
 const pdfs=index.pdf_summary||[];
 $("pdf-info").textContent=pdfs.length?pdfs.reduce((n,p)=>n+p.pages,0)+tr(" páginas PDF · ")+pdfs.reduce((n,p)=>n+(p.ocr_pages||[]).length,0)+tr(" lidas por OCR · ")+pdfs.reduce((n,p)=>n+p.pages_without_text.length,0)+tr(" sem texto")+(pdfs.some(p=>p.docling_pages)?tr(" · páginas Docling: ")+pdfs.reduce((n,p)=>n+(p.docling_pages||[]).length,0):""):"";
 $("preprocessing-form").elements.engine.value=data.preprocessing.engine;
 $("ocr-form").elements.enabled.checked=data.ocr.enabled; $("ocr-form").elements.language.value=data.ocr.language;
 $("ocr-info").textContent=data.ocr.enabled?tr("OCR ativo: ")+data.ocr.language:tr("OCR desativado (configuração da skill)");
 $("document-list").replaceChildren();if(!documents.length)$("document-list").append(el("p",tr("Nenhum documento adicionado."),"empty"));
 for(const d of documents){const row=el("div",undefined,"item"),body=el("div");body.append(el("strong",d.name),el("p",(d.bytes/1024).toFixed(1)+" KiB"));row.append(body);$("document-list").append(row);}
 $("proposal-list").replaceChildren();
 renderExamples(examples);
 $("instruction-text").textContent=skill.instructions;$("instruction-text").hidden=data.editable;$("edit-form").hidden=!data.editable;const edit=$("edit-form").elements;edit.instructions.value=skill.instructions;edit.title.value=skill.title;edit.description.value=skill.description;edit.keywords.value=skill.keywords.join(", ");$("memory-toggle").textContent=memory.enabled?tr("Desativar memória"):tr("Ativar memória");
}
function openSkill(id){return task(tr("Carregando especialista…"),async()=>{await discardDraft();const data=await api("detail",{skill:id});selected=id;renderDetail(data);view("detail",data.skill.title);tab("knowledge");$("test-result").hidden=true;$("export-result").textContent="";$("example-form").reset();$("test-form").reset();$("upload-form").reset();});}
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
 feedback(tr("Identificando o assunto com o modelo local…"),"busy");
 const result=await api("draft_analyze",{draft,model:$("design-model").value,ocr:enabled});
 pendingProfile=Object.fromEntries(profileFields.map(k=>[k,form[k].value]));
 for(const key of profileFields)form[key].value=key==="keywords"?result.suggestion.keywords.join(", "):result.suggestion[key];
 $("design-sample").textContent=result.model+" · "+result.sampled.length+tr(" de ")+result.total_files+tr(" arquivo(s) amostrado(s)");
 $("design-state").textContent=tr("Campos preenchidos abaixo. Revise e edite o que desejar. Aceitar não cria o especialista; a criação ainda depende da sua confirmação.");
 $("design-result").hidden=false;
 feedback(tr("Sugestão preenchida. Revise e aceite ou rejeite."));
}
$("create-files").onchange=()=>{
 const files=[...$("create-files").files];
 task(tr("Preparando análise dos documentos…"),async()=>{await discardDraft();if(files.length)await analyzeFiles(files);});
};
$("design-button").onclick=()=>{
 const files=[...$("create-files").files];
 if(!files.length){feedback(tr("Selecione documentos para analisar."),"error");return;}
 task(tr("Analisando documentos…"),async()=>{clearProfile(true);await analyzeFiles(files);});
};
$("apply-design").onclick=()=>{clearProfile();feedback(tr("Informações aceitas. Você ainda pode editá-las antes de criar."));};
$("reject-design").onclick=()=>{clearProfile(true);feedback(tr("Sugestão rejeitada. Os documentos continuam disponíveis para criação manual."));};
$("create-form").onsubmit=e=>{
 e.preventDefault();
 if(pendingProfile){feedback(tr("Aceite ou rejeite a sugestão antes de criar."),"error");return;}
 const fields=Object.fromEntries(new FormData(e.target));const files=[...$("create-files").files];
 fields.ocr=fields.ocr==="on";fields.keywords=fields.keywords.split(",").map(x=>x.trim()).filter(Boolean);
 task(tr("Criando especialista…"),async()=>{
  if(files.length){await prepareDraft(files);fields.draft=draft;}
  await api("create",fields);draft=null;draftComplete=false;
  await refreshCatalog();selected=fields.id;renderDetail(await api("detail",{skill:selected}));view("detail",fields.title);tab("knowledge");
  $("test-result").hidden=true;$("export-result").textContent="";
  try{if(files.length)await indexAndContext(selected);feedback(files.length?tr("Especialista preparado e conectado ao chat."):tr("Especialista criado. Adicione materiais para preparar a base."));}
  finally{renderDetail(await api("detail",{skill:selected}));}
 });
};
$("edit-form").onsubmit=e=>{
 e.preventDefault();
 const fields=Object.fromEntries(new FormData(e.target));
 fields.keywords=fields.keywords.split(",").map(x=>x.trim()).filter(Boolean);
 task(tr("Salvando especialista…"),async()=>{
  renderDetail(await api("edit",{skill:selected,...fields}));
  await refreshCatalog();view("detail",current.skill.title);tab("settings");
  feedback(tr("Especialista atualizado. Os documentos e o índice foram preservados."));
 });
};
async function uploadFile(sid,f,preview=null){
 const limit=f.name.toLowerCase().endsWith(".pdf")?2*1024*1024*1024:2*1024*1024;
 if(!f.size||f.size>limit)throw new Error(tr("Arquivo vazio ou excede a proteção de tamanho: ")+f.name);
 feedback(tr("Importando ")+f.name+"…","busy");
 const response=await fetch(preview?"/preview-upload":"/upload",{method:"POST",headers:{"Content-Type":"application/octet-stream","X-Arandu-Token":token,...(preview?{"X-Arandu-Draft":preview}:{"X-Arandu-Skill":sid}),"X-Arandu-Name":encodeURIComponent(f.name.normalize("NFC"))},body:f,cache:"no-store"});
 const result=await response.json();if(!response.ok)throw new Error(result.error||tr("Importação não concluída."));
}
async function indexAndContext(sid){
 feedback(tr("Preparando índice RAG e OCR…"),"busy");
 const timer=setInterval(async()=>{try{const p=await api("index_progress");if(p.skill===sid)feedback(tr("Indexando ")+p.file+" ("+p.file_number+"/"+p.files+")"+(p.page?tr(" · página ")+p.page:""),"busy");}catch{}},1500);
 try{await api("index",{skill:sid});const result=await api("context_export",{skill:sid});$("context-result").textContent=result.path+" · "+result.passages+tr(" fragmentos");}
 finally{clearInterval(timer);}
}
$("upload-form").onsubmit=e=>{e.preventDefault();const files=[...$("upload-file").files];if(!files.length)return;task(tr("Importando documentos…"),async()=>{try{for(const f of files)await uploadFile(selected,f);e.target.reset();await indexAndContext(selected);feedback(tr("Conhecimento atualizado e conectado ao chat."));}finally{renderDetail(await api("detail",{skill:selected}));}});};
$("reindex").onclick=()=>task(tr("Indexando acervo…"),async()=>{await indexAndContext(selected);renderDetail(await api("detail",{skill:selected}));feedback(tr("Índice e arquivo de contexto atualizados."));});
$("preprocessing-form").onsubmit=e=>{e.preventDefault();const engine=e.target.elements.engine.value;task(tr("Salvando pré-processamento…"),async()=>{renderDetail(await api("preprocessing_settings",{skill:selected,engine}));feedback(tr("Configuração salva. Atualize o índice para aplicar."));});};
$("ocr-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task(tr("Salvando configuração de OCR…"),async()=>{renderDetail(await api("ocr_settings",{skill:selected,enabled:fields.enabled==="on",language:fields.language}));feedback(tr("Configuração salva. Atualize o índice para aplicar."));});};
$("export-context").onclick=()=>task(tr("Gerando contexto…"),async()=>{const result=await api("context_export",{skill:selected});$("context-result").textContent=result.path+" · "+result.passages+tr(" fragmentos");feedback(tr("Arquivo de contexto gerado localmente."));});
function renderMaterial(report){
 for(const id of ["material-report","training-material-report"]){
  const node=$(id);node.replaceChildren();
  node.append(el("p",report.fragments+tr(" fragmentos · ")+report.definitions+tr(" definições · ")+report.conflict_count+tr(" siglas em conflito")));
  if(report.empty_pages||report.empty_files)node.append(el("p",report.empty_pages+tr(" páginas sem texto · ")+report.empty_files+tr(" arquivos sem fragmentos. Revise OCR e fontes."),"material-warning"));
  if(report.conflicts.length)node.append(el("p",tr("Siglas conflitantes: ")+report.conflicts.join(", "),"material-warning"));
  for(const f of report.files){
   const row=el("div",undefined,"item"),body=el("div");
   body.append(el("strong",f.source),el("p",f.fragments+tr(" fragmentos · ")+f.definitions+tr(" definições")));
   if(f.pages!==null)body.append(el("small",f.pages+tr(" páginas · ")+f.ocr_pages+tr(" OCR · ")+f.pages_without_text.length+tr(" sem texto")));
   if(f.pages_without_text.length)body.append(el("p",tr("Páginas para revisão: ")+f.pages_without_text.slice(0,30).join(", ")+(f.pages_without_text.length>30?"…":"")));
   row.append(body);node.append(row);
  }
 }
}
async function prepareMaterial(exportFile){
 const sid=selected;
 if(exportFile)await indexAndContext(sid);
 const report=await api("material_report",{skill:sid});
 renderDetail(await api("detail",{skill:sid}));renderMaterial(report);
 feedback(tr("Diagnóstico do material concluído."));
}
$("material-analyze").onclick=()=>task(tr("Analisando material…"),()=>prepareMaterial(false));
$("training-prepare").onclick=()=>task(tr("Preparando material…"),()=>prepareMaterial(true));
let sectionNext=null,fragmentNext=null,chosenSection=null,chosenFragment=null;
function resetQA(){
 sectionNext=fragmentNext=chosenSection=chosenFragment=null;
 for(const id of ["section-list","section-fragments","qa-evidence"])$(id).replaceChildren();
 for(const id of ["section-panel","qa-panel","section-more","fragment-more"])$(id).hidden=true;
 $("qa-form").reset();
}
function renderQAApproved(examples){
 const list=$("qa-approved");list.replaceChildren();
 for(const item of examples.filter(e=>e.provenance?.kind==="qa")){
  const row=el("div",undefined,"item"),body=el("div"),button=el("button",tr("Remover"),"secondary");
  body.append(el("span",item.split==="train"?tr("Treinamento e busca"):tr("Validação (fora da busca)"),"tag"),el("strong",item.question),el("p",item.answer),el("small",item.provenance.source+" · "+(item.provenance.section||tr("Sem seção identificada"))+(item.provenance.page?tr(" · página ")+item.provenance.page:"")));
  button.onclick=()=>{if(confirm(tr("Remover este exemplo do dataset ativo? Snapshots exportados não serão alterados.")))task(tr("Removendo exemplo…"),async()=>{const data=await api("example_remove",{skill:selected,id:item.id});renderDetail(data);});};
  row.append(body,button);list.append(row);
 }
 if(!list.children.length)list.append(el("p",tr("Nenhum par aprovado."),"empty"));
}
async function loadSections(offset){
 const data=await api("sections",{skill:selected,offset});
 if(!offset)resetQA();
 for(const section of data.sections){
  const row=el("div",undefined,"item"),body=el("div"),button=el("button",tr("Ver fragmentos"),"secondary");
  body.append(el("strong",section.section||tr("Sem seção identificada")),el("p",section.source+(section.first_page?tr(" · páginas PDF ")+section.first_page+"–"+section.last_page:"")),el("small",section.fragments+tr(" fragmentos")));
  button.onclick=()=>task(tr("Carregando fragmentos…"),async()=>{chosenSection=section;await loadFragments(0);});
  row.append(body,button);$("section-list").append(row);
 }
 sectionNext=data.next;$("section-more").hidden=sectionNext===null;
 if(!$("section-list").children.length)$("section-list").append(el("p",tr("Nenhum fragmento indexado."),"empty"));
}
async function loadFragments(offset){
 const data=await api("section_fragments",{skill:selected,source:chosenSection.source,section:chosenSection.section,offset});
 if(!offset){$("section-fragments").replaceChildren();$("qa-panel").hidden=true;chosenFragment=null;}
 $("section-title").textContent=chosenSection.section||tr("Sem seção identificada");$("section-source").textContent=chosenSection.source;$("section-panel").hidden=false;
 for(const fragment of data.fragments){
  const row=el("div",undefined,"item"),body=el("div"),button=el("button",tr("Criar par"),"secondary");
  body.append(el("small",(fragment.page?tr("Página PDF ")+fragment.page+" · ":"")+tr("Linhas ")+fragment.first_line+"–"+fragment.last_line+" · "+fragment.method),el("pre",fragment.text,"fragment-text"));
  button.onclick=()=>{if(busy)return;chosenFragment={...fragment,fingerprint:data.fingerprint};$("qa-panel").hidden=false;$("qa-form").reset();$("qa-evidence").replaceChildren(el("p",fragment.source+" · "+(fragment.section||tr("Sem seção identificada"))+(fragment.page?tr(" · página ")+fragment.page:"")+" · "+tr("Linhas ")+fragment.first_line+"–"+fragment.last_line),el("pre",fragment.text,"fragment-text"));$("qa-panel").scrollIntoView({block:"nearest"});};
  row.append(body,button);$("section-fragments").append(row);
 }
 fragmentNext=data.next;$("fragment-more").hidden=fragmentNext===null;
}
$("section-load").onclick=()=>task(tr("Carregando estrutura…"),()=>loadSections(0));
$("section-more").onclick=()=>task(tr("Carregando estrutura…"),()=>loadSections(sectionNext));
$("fragment-more").onclick=()=>task(tr("Carregando fragmentos…"),()=>loadFragments(fragmentNext));
$("qa-generate").onclick=()=>task(tr("Gerando par com IA local…"),async()=>{
 if(!chosenFragment)throw Error(tr("Selecione um fragmento."));
 const result=await api("qa_generate",{skill:selected,rowid:chosenFragment.rowid,fingerprint:chosenFragment.fingerprint,model:"auto"});
 const form=$("qa-form").elements;form.question.value=result.question;form.answer.value=result.answer;form.confirm.checked=false;feedback(tr("Sugestão gerada. Revise a fonte antes de aprovar."));
});
$("qa-form").onsubmit=e=>{e.preventDefault();const f=Object.fromEntries(new FormData(e.target));task(tr("Salvando exemplo…"),async()=>{
 if(!chosenFragment)throw Error(tr("Selecione um fragmento."));
 const result=await api("qa_accept",{skill:selected,rowid:chosenFragment.rowid,fingerprint:chosenFragment.fingerprint,...f,confirm:f.confirm==="on"});
 current=result;renderQAApproved(result.examples);renderExamples(result.examples);$("example-count").textContent=result.examples.length;
 const train=result.examples.filter(x=>x.split==="train").length; $("example-split").textContent=train+tr(" treino / ")+(result.examples.length-train)+tr(" validação");$("step-examples").textContent=train&&result.examples.length>train?tr("Conjuntos presentes"):tr("Pendente");
 e.target.reset();feedback(tr("Par aprovado e vinculado à fonte original."));
});};
const referenceFields=["author","title","year","edition","place","publisher","citation_author"];
$("reference-document").onchange=()=>{const form=$("reference-form").elements;for(const k of referenceFields)form[k].value="";form.confirm.checked=false;};
$("reference-load").onclick=()=>task(tr("Carregando referência…"),async()=>{
 const form=$("reference-form").elements;if(!form.source.value)throw Error(tr("Selecione um documento"));
 const result=await api("reference_get",{skill:selected,source:form.source.value});
 for(const k of referenceFields)form[k].value=result[k]||"";form.confirm.checked=false;
});
$("reference-form").onsubmit=e=>{e.preventDefault();const f=Object.fromEntries(new FormData(e.target));task(tr("Salvando referência…"),async()=>{
 await api("reference_save",{skill:selected,...f,confirm:f.confirm==="on"});e.target.elements.confirm.checked=false;feedback(tr("Referência salva para este documento."));
});};
function showSources(parent,result){
 if(!result.sources?.length)return;
 const group=el("div",undefined,"source-list");
 const failed=["invalid_citations","invalid_selection","insufficient","extractive"].includes(result.status);
 group.append(el("h4",failed?tr("Trechos recuperados para conferência"):tr("Trechos e referências")));
 if(result.retrieval?.recovery_attempted){
  const message=result.retrieval.recovery_succeeded?tr("Segunda rodada concluída: resposta revisada."):tr("Segunda rodada concluída: evidência não confirmada.");
  group.append(el("p",message+" · "+(result.retrieval.recovery_new_passages||0)+tr(" novos fragmentos"),"chat-source"));
 }
 if(result.status==="reviewed_qa")group.append(el("p",tr("Resposta de um par revisado pelo operador; confira o original."),"chat-source"));
 if(result.status==="grounded")group.append(el("p",tr("Síntese revisada por IA; a revisão não garante exatidão. Confira as fontes."),"chat-source"));
 if(failed)group.append(el("p",tr("Trechos não confirmados como resposta. Abra somente para conferir a fonte e a seção original."),"chat-source"));
 for(const source of result.sources){
  const details=el("details",undefined,"source-detail");
  details.open=false;
  details.append(el("summary",source.id+" · "+(source.citation?source.citation+" · ":"")+source.source+(source.section?" · "+source.section:"")+(source.page?tr(" · página ")+source.page:"")+tr(" · linhas ")+source.first_line+"–"+source.last_line+(source.method==="ocr"?" · OCR":source.method==="docling"?" · Docling":"")),el("pre",source.text||""));
  if(source.section)details.append(el("p",tr("Seção: ")+source.section));
  if(source.bibliography)details.append(el("p",source.bibliography+(source.bibliography_complete?"":tr(" (metadados incompletos)"))));
  if(source.citation)details.append(el("small",source.citation));
  group.append(details);
 }
 parent.append(group);
}
let chatHistory=[];
function updateRemoteNotice(){const remote=catalog?.models.find(m=>m.id===$("chat-model").value)?.remote;$("remote-chat-notice").hidden=!remote;}
$("chat-model").onchange=updateRemoteNotice;
$("chat-selected").onclick=()=>{if(!busy&&selected){const sid=selected;task(tr("Abrindo chat…"),async()=>{
 await discardDraft();selected=null;view("chat",tr("Chat com especialistas"));
 $("chat-skill").value=sid;$("chat-reset").click();clearFeedback();
});}};
$("nav-chat").onclick=()=>{if(!busy)task(tr("Abrindo chat…"),async()=>{await discardDraft();selected=null;view("chat",tr("Chat com especialistas"));clearFeedback();});};
$("chat-reset").onclick=()=>{chatHistory=[];$("chat-history").replaceChildren();};
$("chat-skill").onchange=()=>{$("chat-reset").click();};
$("chat-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task(tr("Consultando especialista…"),async()=>{
 const context=chatHistory.join("\n").slice(-8192);
 const remote=catalog.models.find(m=>m.id===fields.model)?.remote;
 if(remote&&fields.skill==="auto")throw new Error(tr("Escolha um especialista específico para usar API externa."));
 if(remote&&!confirm(tr("Autoriza enviar a pergunta, histórico e trechos deste especialista para a API externa selecionada? A segunda rodada pode fazer chamadas adicionais e gerar cobrança. Não envie dados sensíveis.")))return;
 const result=await api("chat",{...fields,context,allow_remote:!!remote});
 const turn=el("div",undefined,"chat-turn");
 turn.append(el("strong",tr("Você")),el("p",fields.prompt));
 const sid=result.routing?.selected||(fields.skill!=="auto"?fields.skill:null);
 turn.append(el("small",result.retrieval?.destination&&result.retrieval.destination!=="local"?tr("API externa: ")+result.retrieval.destination:tr("Processamento local")));
 turn.append(el("strong",sid?tr("Especialista: ")+(catalog.skills.find(x=>x.id===sid)?.title||sid):tr("Arandu · sem especialista selecionado")),el("pre",result.answer));
 showSources(turn,result);
 $("chat-history").append(turn);chatHistory=(chatHistory.concat(fields.prompt.slice(-2048))).slice(-4);e.target.elements.prompt.value="";feedback(tr("Consulta concluída."));
 });};
$("generate-proposals").onclick=()=>task(tr("Preparando sugestões…"),async()=>{
 const result=await api("example_proposals",{skill:selected}), list=$("proposal-list");list.replaceChildren();
 if(!result.proposals.length)list.append(el("p",tr("Nenhuma nova definição sem conflito encontrada."),"empty"));
 for(const item of result.proposals){
  const row=el("div",undefined,"item"), body=el("div"), actions=el("div",undefined,"actions"), p=item.provenance;
  body.append(el("strong",item.question),el("p",item.answer),el("small",p.source+(p.page?tr(" · página ")+p.page:"")+tr(" · linhas ")+p.first_line+"–"+p.last_line+" · "+p.method),el("pre",p.excerpt));
  for(const [split,label] of [["train","Aprovar para treino"],["validation","Aprovar para validação"]]){
   const button=el("button",tr(label),"secondary");button.onclick=()=>{if(!busy&&confirm(tr("Confirma a revisão da fonte e a ausência de dados sensíveis?")))task(tr("Salvando exemplo…"),async()=>{renderDetail(await api("example_accept",{skill:selected,rowid:item.rowid,fingerprint:p.fingerprint,split,confirm:true}));feedback(tr("Exemplo salvo localmente."));});};actions.append(button);
  }
  row.append(body,actions);list.append(row);
 }
});
$("example-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task(tr("Salvando exemplo…"),async()=>{renderDetail(await api("example_add",{skill:selected,...fields}));e.target.reset();feedback(tr("Exemplo salvo localmente."));});};
$("export-dataset").onclick=()=>task(tr("Exportando snapshot…"),async()=>{const result=await api("dataset_export",{skill:selected});$("export-result").textContent=tr("Arquivos gerados em: ")+result.directory;feedback(tr("Dataset exportado. Nenhum treinamento executado."));});
$("memory-toggle").onclick=()=>task(tr("Alterando memória…"),async()=>{await api("memory",{skill:selected,enabled:!current.memory.enabled});renderDetail(await api("detail",{skill:selected}));feedback(tr("Preferência de memória atualizada."));});
$("test-form").onsubmit=e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));task(tr("Executando consulta local…"),async()=>{$("test-result").hidden=true;const result=await api("test",{skill:selected,...fields});$("test-answer").textContent=result.answer;$("test-status").textContent=result.status;$("test-sources").replaceChildren();showSources($("test-sources"),result);$("test-result").hidden=false;feedback(tr("Consulta concluída."));});};
let trainerPolling=false, trainerKnown=null, trainerHardware=null;
function trainerCard(title,main,sub){const d=el("div");d.append(el("small",title),el("strong",main),el("small",sub));return d;}
const trainingTechnologies=[
 ["torch","PyTorch","Calcula gradientes e atualiza os adaptadores (AdamW)."],
 ["transformers","Transformers","Carrega tokenizer e checkpoint Instruct local."],
 ["peft","PEFT","Cria e treina adaptadores LoRA com os pesos-base congelados."],
 ["accelerate","Accelerate","Apoia carregamento e distribuição de dispositivos."],
 ["bitsandbytes","bitsandbytes","Quantização NF4 de 4 bits para QLoRA em CUDA."],
 ["safetensors","safetensors","Formato de pesos-base e adaptadores sem pickle."]
];
function renderTechnologies(versions){
 const grid=$("training-tech");grid.replaceChildren();
 for(const [id,title,description] of trainingTechnologies){
  const card=el("div");card.append(el("strong",title),el("small",versions[id]||tr("Não detectado")),el("p",tr(description)));grid.append(card);
 }
}
function renderHardware(data){
 trainerHardware=data;renderTechnologies(data.technologies||{});
 const h=$("trainer-hardware");h.replaceChildren();
 h.append(trainerCard(tr("Ambiente"),data.environment?tr("Encontrado"):tr("Não instalado"),data.environment?tr("Dependências verificadas ao iniciar."):tr("Siga o README para instalar o ambiente da Super Skill Treinamento.")));
 h.append(trainerCard("CPU / RAM",String(data.cpu_threads||"—")+" threads",data.ram?Math.round(data.ram.available_mib/1024)+tr(" GB livres / ")+Math.round(data.ram.total_mib/1024)+" GB":tr("Memória não detectada")));
 for(const gpu of data.gpus)h.append(trainerCard("GPU NVIDIA",gpu.name,(gpu.used_mib??"—")+" / "+(gpu.total_mib??"—")+" MiB • "+(gpu.utilization??"—")+"% • "+(gpu.temperature??"—")+" °C"));
 if(!data.gpus.length)h.append(trainerCard("GPU",tr("Não detectada"),tr("nvidia-smi indisponível ou sem GPU.")));
 const sel=$("trainer-model"),previous=sel.value;sel.replaceChildren(new Option(tr("Selecione um checkpoint"),""));
 for(const model of data.models){const o=new Option(model.id+" — "+(model.ready?"local":tr("indisponível")),model.id);o.disabled=!model.ready;sel.append(o);h.append(trainerCard(model.id,model.ready?tr("Checkpoint pronto"):tr("Checkpoint ausente"),model.reason));}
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
 $("step-dataset").textContent=data.snapshots.length?tr("Exportado"):tr("Pendente");
 $("step-run").textContent=data.job?.state||tr("Não iniciado");
 $("step-evaluate").textContent=data.adapters.length?tr("Relatório disponível"):tr("Pendente");
 const snap=$("trainer-snapshot"),old=snap.value;snap.replaceChildren(new Option(tr("Selecione um snapshot"),""));
 for(const name of data.snapshots)snap.append(new Option(name,name));
 if(data.snapshots.includes(old))snap.value=old;else if(data.snapshots.length)snap.value=data.snapshots[0];
 const job=data.job,active=job&&["starting","running","cancelling"].includes(job.state);
 $("trainer-cancel").hidden=!active;
 $("trainer-start").disabled=data.busy||!trainerHardware?.environment||!data.snapshots.length;
 $("trainer-progress").hidden=!job;
 if(job){
  const labels={starting:"Preparando",running:tr("Em execução"),cancelling:"Cancelando",cancelled:tr("Cancelado"),failed:tr("Falhou"),completed:tr("Concluído")};
  $("trainer-state").textContent=labels[job.state]||job.state;$("trainer-message").textContent=job.message;$("trainer-steps").textContent=job.step+" / "+(job.total??"—");
  const bar=$("trainer-bar");if(job.total){bar.max=job.total;bar.value=job.step;}else bar.removeAttribute("value");
  const latest=job.metrics.at(-1);$("trainer-loss").textContent=latest?latest.loss.toFixed(4):"—";$("trainer-vram").textContent=latest?.vram_allocated_mib!=null?latest.vram_allocated_mib+tr(" MiB VRAM alocada"):"";
  plotLoss(job.metrics);
 }
 const results=$("trainer-results");results.replaceChildren();
 for(const adapter of data.adapters){
  if(!adapter.report)continue;const r=adapter.report,div=el("div");
  div.append(el("h3","Adapter "+adapter.id),el("p",r.model+" · "+r.method.toUpperCase()+" · "+r.train_examples+tr(" treino / ")+r.validation_examples+tr(" validação")),el("p",tr("Loss de validação: ")+r.before_loss.toFixed(4)+" → "+r.after_loss.toFixed(4)+tr(" (menor é melhor neste conjunto; não comprova qualidade geral).")));
  if(r.comparison){div.append(el("strong",tr("Pergunta de validação")),el("pre",r.comparison.question),el("strong",tr("Modelo original")),el("pre",r.comparison.before),el("strong",tr("Modelo especializado")),el("pre",r.comparison.after),el("strong",tr("Resposta de referência")),el("pre",r.comparison.reference));}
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
$("trainer-form").onsubmit=e=>{e.preventDefault();const raw=Object.fromEntries(new FormData(e.target));const fields={...raw,confirm:raw.confirm==="on"};for(const key of ["epochs","rank","max_length","accumulation","learning_rate"])fields[key]=Number(raw[key]);const sid=selected;task(tr("Iniciando treinamento local…"),async()=>{await api("trainer_start",{skill:sid,...fields});feedback(tr("Worker iniciado. Acompanhe o progresso abaixo."));}).then(()=>refreshTrainer(false));};
$("trainer-cancel").onclick=()=>{if(confirm(tr("Cancelar o treinamento em execução?")))task(tr("Cancelando…"),async()=>{await api("trainer_cancel",{skill:selected});feedback(tr("Cancelamento solicitado."));}).then(()=>refreshTrainer(false));};
setInterval(()=>refreshTrainer(false),2000);setInterval(()=>{if(trainerKnown?.busy)refreshTrainer(true);},10000);
window.ArduI18n.init();
$("ui-language").onchange=()=>{
 if(busy)return;
 const edit=$("edit-form").elements;
 const values=Object.fromEntries(["title","description","keywords","instructions"].map(k=>[k,edit[k].value]));
 const ocr=$("ocr-form").elements, enabled=ocr.enabled.checked, language=ocr.language.value, engine=$("preprocessing-form").elements.engine.value;
 window.ArduI18n.change($("ui-language").value);
 const visible=["home","create","detail","chat"].find(name=>!$(name+"-view").hidden)||"home";
 if(catalog)renderCatalog();
 if(visible==="detail"&&current){renderDetail(current);for(const [k,v] of Object.entries(values))edit[k].value=v;ocr.enabled.checked=enabled;ocr.language.value=language;$("preprocessing-form").elements.engine.value=engine;}
 view(visible,visible==="detail"?current?.skill.title:({home:tr("Visão geral"),create:tr("Nova Super Skill"),chat:tr("Chat com especialistas")})[visible]);
};
task(tr("Carregando catálogo…"),async()=>{await refreshCatalog();view("home",tr("Visão geral"));});
