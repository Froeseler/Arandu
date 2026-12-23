# Arandu

**v0.0.26 — Segunda rodada de recuperação e resposta documental**

Ambiente local de inteligência artificial modular, com interface visual, recuperação de conhecimento (RAG) e treinamento de especialistas LoRA/QLoRA. O Arandu organiza cada especialista como uma **Super Skill**: instruções, conhecimento, memória, treinamento e adapter próprios, com modelos-base separados e reutilizáveis.

## Estrutura

```text
Arandu/
├── main.py
├── pyproject.toml
├── uv.lock
├── core/                  # Orquestração, catálogo, segurança e motores comuns
├── config/                # Configuração global
├── models/                # Manifestos e checkpoints locais
├── skills/
│   ├── interface/         # Super Skill base: interface visual e comunicação
│   ├── preprocessing/     # Super Skill base: extração e fragmentação
│   └── training/          # Super Skill base: curadoria e treinamento
├── data/                  # Arquivo local, somente quando necessário
├── docs/
└── tests/
```

As três Super Skills internas são:

- **interface:** servidor HTTP local, HTML/CSS/JS, importação de materiais, geração de RAG e arquivos de contexto, chat com seleção de especialistas.
- **preprocessing:** extração textual opcional, fragmentação conservadora e preparação de conhecimento com referências.
- **training:** criação assistida, curadoria de exemplos, preparação de snapshots, supervisão e execução do treinamento PEFT, avaliação e relatórios.

Novos especialistas são criados diretamente em `skills/<nome>/`. Não há categorias intermediárias. Exemplo:

```text
skills/primeiros-socorros/
├── manifest.toml
├── SKILL.md
├── knowledge/             # Documentos TXT/MD/PDF
├── state/                 # Índice, memória, exemplos e estado local
├── dataset/               # Snapshots de treino e validação
└── adapter/               # Adapters e relatórios de treino
```

Pastas de recursos são criadas quando necessárias. Cada Super Skill é declarativa, salvo os três módulos internos confiáveis, que o programa importa por caminhos fixos. O catálogo não executa código de especialistas criados localmente nem procura manifestos dentro de recursos.

## Executar

Pré-requisitos: Python 3.11 ou superior e uv. Para inferência real, Ollama local com Qwen ou Llama; BGE-M3 é opcional para busca híbrida. O demo testa o fluxo sem IA. Laya permanece catalogado, mas ainda sem backend implementado.

```bash
uv sync --locked
uv run python main.py studio
```

O Studio abre em um endereço IPv4 de loopback, 127.0.0.1. Feche com Ctrl+C no terminal. Não exponha o servidor por proxy ou túnel.

```bash
uv run python main.py catalog
uv run python main.py ask "Olá" --model demo
uv run python main.py skill create --skill primeiros-socorros --title "Primeiros socorros"
uv run python main.py rag index --skill primeiros-socorros
uv run python main.py rag ask "Qual o significado de RCP?" --skill primeiros-socorros --model qwen
```

## Ferramenta de digitação
No Studio, abra **Ferramentas → Digitação**. A ferramenta local permite treinar com textos personalizados por matéria, corrigir caracteres, medir palavras por minuto e precisão, usar teclado de apoio, alternar temas e exportar o histórico em CSV. Funciona sem LLM, sem indexação e sem conexão externa. O conteúdo e os resultados permanecem no navegador: para manter o histórico entre reinícios, use o mesmo endereço e porta (por exemplo, `uv run --locked python main.py studio --port 8765`). Os textos não entram automaticamente no RAG nem são arquivos de treinamento.

## Especialistas por conhecimento e PDFs grandes

1. No Studio, clique em **Novo especialista** e selecione um ou vários PDFs, TXT ou Markdown. Os arquivos são enviados uma vez para uma prévia temporária privada. A LLM instalada no Ollama identifica o assunto por amostragem e preenche nome, identificador, descrição, palavras-chave e instruções. Revise e edite os campos; clique em **Aceitar informações** ou **Rejeitar e preencher manualmente**. Só a ação **Criar especialista e indexar** efetiva a criação. É possível analisar novamente com outro modelo. Se a LLM/OCR estiver indisponível ou a resposta não for válida, preencha manualmente sem perder os arquivos já importados. A prévia analisa até oito arquivos, até quatro páginas distribuídas por PDF (OCR seletivo), com orçamento total de 8.000 caracteres de texto. Não substitui a indexação integral. Todos os arquivos selecionados são preservados para a indexação. Prévia descartada ao cancelar/navegar ou encerrar o Studio normalmente; após falha abrupta, podem restar pastas privadas `data/.preview-*` que podem ser removidas com o Studio fechado.
2. O Arandu importa por fluxo binário, calcula o hash SHA-256, extrai texto por página, identifica siglas e indexa fragmentos com referências físicas. O OCR é ativado por padrão para novos especialistas; páginas sem texto útil ou com imagem direta e pouco texto são candidatas.
3. A importação pelo Studio prepara o índice SQLite FTS5 e o arquivo local `skills/<nome>/state/context.jsonl`. Cada registro JSONL traz texto, arquivo, página, linhas e método de extração. Esse arquivo é um snapshot de contexto, não um dataset supervisionado, e não é enviado inteiro ao LLM.
4. Adicione mais documentos ao mesmo especialista ou crie especialistas diferentes.
5. No especialista, clique em **Conversar com este especialista** e pergunte sobre o acervo, por exemplo: “O que o documento diz sobre o assunto?”. O chat usa RAG com trechos relevantes, não precisa de LoRA/QLoRA nem envia o PDF inteiro ao modelo. A resposta natural proposta pelo Ollama traz IDs de fontes permitidos, passa por checagens locais (números novos e expansões de siglas detectáveis) e uma segunda chamada do mesmo modelo para revisão de fidelidade e relevância. Só a síntese aprovada é publicada, com referências; se não for confirmada, o chat exibe os trechos, sem publicar o rascunho. Essa revisão é falível: não garante ausência de alucinações, especialmente em protocolos, condições e exceções. Confira o conteúdo e a página original. Siglas pedidas diretamente continuam sendo consultadas no glossário determinístico, sem inferir expansões ausentes ou conflitantes. Pedidos gerais como “Resuma o documento”, com especialista selecionado, usam uma amostra distribuída do acervo, não uma leitura integral. Também é possível selecionar Automático no chat, que compara evidências e contexto entre especialistas. O modo de laboratório somente instruções e ask sem RAG não têm essa proteção.

O novo limite de proteção é **2 GiB por PDF** (antes 32 MiB), 2 MiB por TXT/MD e até 2.000 documentos por especialista. Não há teto fixo cumulativo de páginas, páginas OCR, texto extraído, fragmentos ou tamanho total do acervo. Tamanho real depende do disco, RAM, complexidade e tempo. Mantemos proteções por página de 8 MiB de conteúdo/texto e 20 milhões de pixels para OCR, com redução adaptativa de resolução e timeout por página. A biblioteca PDF pode manter caches internos; não há isolamento rígido de memória nem garantia para PDF arbitrário. PDFs protegidos por senha ou corrompidos são rejeitados. A reconstrução publica o índice somente após sucesso e reaproveita extração/OCR de arquivos inalterados. Por segurança, os hashes são verificados a cada consulta; bibliotecas muito grandes podem ter latência. A indexação inicial longa precisa permanecer aberta; ainda não há retomada após interrupção.

OCR usa Tesseract instalado localmente, com idiomas `por` e `eng` disponíveis no PATH (`tesseract --list-langs`). Para especialistas antigos, habilite OCR no painel Conhecimento; para novos, mantenha a caixa OCR marcada. Se o idioma faltar, a indexação informa a dependência necessária. Páginas mistas complexas, tabelas e OCR podem conter lacunas ou erros: confira a fonte. Os documentos originais permanecem preservados.

A busca textual funciona sem embeddings. Para habilitar busca híbrida, instale BGE-M3 no Ollama local e execute `uv run python main.py rag embed --skill primeiros-socorros` após indexar. Os vetores são construídos em lotes, e a busca compara vetores por fluxo; não há teto de 20.000 fragmentos. Refaça o índice vetorial após alterações; se ausente ou desatualizado, usa busca textual. A opção híbrida utiliza o índice vetorial existente, não o cria automaticamente.

```bash
uv run python main.py rag chat --model qwen --skill auto
```

O comando `ask` sem RAG permanece disponível para consultas gerais; use o chat ou `rag ask --skill auto` para consultas fundamentadas. Memória persistente opt-in, isolada por especialista. As Super Skills training e preprocessing são excluídas do roteamento automático. RAG especializa pelo conhecimento em tempo de consulta; não modifica os pesos do modelo. Dados e instruções locais não são enviados para serviços externos pelo Arandu.

## Super Skill de pré-processamento

O objetivo desta fase é conversar naturalmente sobre o texto de um documento. No especialista, abra **Conhecimento → Motor de pré-processamento**. O modo **Leve** é o padrão (pypdf e OCR seletivo via Tesseract), sem novas dependências. A fragmentação mantém as linhas extraídas e páginas, preserva títulos explícitos e prefere finais de frases para dividir linhas extensas.

O modo **Texto — Docling** permanece opcional e extrai somente itens textuais com página inequívoca, em lotes de até 16 páginas na CPU. Não reconstrói tabelas, não interpreta figuras, não gera imagens nem exporta Markdown estruturado. Se não houver texto ou a proveniência for ambígua, usa o texto nativo da página; o OCR seletivo existente continua lendo páginas digitalizadas quando necessário. Palavras presentes em tabelas ou figuras podem aparecer na extração/OCR bruto, sem interpretação de linhas, colunas ou relações visuais. Falhas do worker não publicam um índice parcial. Confira o documento original. Tabelas e figuras serão tratadas separadamente em futuras skills.

Instalação opcional no Windows (Git Bash), com internet **somente nesta preparação**:

```bash
uv venv --python 3.11 skills/preprocessing/.venv
uv pip install --python skills/preprocessing/.venv -r skills/preprocessing/requirements.txt
skills/preprocessing/.venv/Scripts/docling-tools.exe models download --output-dir skills/preprocessing/models
```

Linux/macOS: os dois primeiros comandos são iguais; execute o último com `skills/preprocessing/.venv/bin/docling-tools` no lugar de `Scripts/docling-tools.exe`. O Docling e seus modelos ficam separados das dependências do Studio e do treinamento, fora do Git. A versão principal está fixada, mas as dependências transitivas desse ambiente opcional não estão no uv.lock do Arandu. O modo Docling deve ser validado com seus PDFs reais; a suíte padrão testa o contrato por conversões simuladas, sem baixar modelos.

Selecione o modo no Studio e clique em **Atualizar índice**; alternativamente:

```bash
uv run python main.py preprocess --skill primeiros-socorros --engine docling
uv run python main.py rag index --skill primeiros-socorros
```

A atualização para v0.0.23 invalida os índices antigos e embeddings para remover a extração estrutural anterior. Reindexe os documentos; o acervo original e datasets existentes são preservados. Exemplos documentais com fingerprint antigo precisam de nova revisão antes de exportar outro dataset. Trocar o motor também invalida o índice e os embeddings antigos. Para forçar nova extração após alterar manualmente o ambiente/modelos Docling, troque para native e reconstrua antes de voltar a docling. O número de páginas não tem teto fixo, mas processamento, memória e disco são limitados pelo hardware. PDFs não confiáveis não estão isolados em sandbox. O worker usa artefatos locais, flags offline e serviços remotos desativados; não é uma barreira de rede do sistema operacional.

### Sugestões para LoRA/QLoRA

Na aba **Treinamento → Gerar sugestões**, são propostos até 30 pares pergunta/resposta de definições explícitas de siglas, sem usar LLM para inventar significados. Siglas com expansões conflitantes e perguntas já presentes são omitidas. Confira a página, trecho e método de extração, remova dados sensíveis e aprove individualmente para treino ou validação. A origem (documento, hash, trecho, página e fingerprint do índice) fica registrada no exemplo e no JSONL; só as mensagens entram no treinamento. O acervo alterado invalida sugestões abertas e bloqueia nova exportação de exemplos documentais antigos até que sejam removidos/revisados. Snapshots já exportados não são apagados ou atualizados automaticamente. Mantenha treino e avaliação independentes por assunto/documento; a divisão manual não garante independência.

Ainda não há geração de perguntas abertas ou casos complexos, OCR estrutural de imagens, GLiNER, reranker cross-encoder, grafo de conhecimento, nem validação real de treinamento/inferência de adapters nesta versão. As sugestões não são certificação da veracidade do material.

## Idioma da interface e edição de especialistas

O seletor no cabeçalho alterna entre português e inglês; a preferência é armazenada no navegador. Textos de documentos, nomes e descrições de especialistas, resultados de OCR/LLM e mensagens do servidor continuam no idioma de origem. Em **Configuração**, especialistas criados localmente permitem editar nome, descrição, palavras-chave e instruções. O ID e os recursos existentes são preservados; os módulos internos de base são protegidos.

## Treinamento local

O ambiente de treinamento é opcional e fica dentro da Super Skill training. Instale PyTorch e dependências de acordo com seu sistema. Exemplo de configuração inicial NVIDIA CUDA 12.6 (não garante compatibilidade com toda GPU):

```bash
uv venv --python 3.11 skills/training/.venv
uv pip install --python skills/training/.venv --index-url https://download.pytorch.org/whl/cu126 torch==2.8.0
uv pip install --python skills/training/.venv -r skills/training/requirements.txt
```

A instalação existente em .trainer-venv continua reconhecida se o novo ambiente estiver ausente. As dependências opcionais não fazem parte do lock principal. Consulte o driver, arquitetura GPU e documentação do PyTorch/bitsandbytes. Para CPU, selecione LoRA e instale wheel CPU; QLoRA requer CUDA.

Coloque um checkpoint Instruct local confiável e não quantizado (safetensors, configuração e tokenizer) em models/qwen/weights ou models/llama/weights. O GGUF do Ollama não serve como checkpoint de treino. Não há download automático. O modelo-base não é alterado.

Na aba treinamento do Studio:
1. Prepare e revise o material: extração de texto (Docling opcional), OCR seletivo, fragmentação, índice e contexto JSONL; confira páginas sem texto, arquivos sem fragmentos e siglas conflitantes.
2. Adicione ou aprove exemplos revisados; separe treino de validação.
3. Gere um snapshot JSONL local.
4. Confira as tecnologias e versões detectadas (PyTorch, Transformers, PEFT, Accelerate, bitsandbytes, safetensors), hardware e checkpoint; configure LoRA/QLoRA e acompanhe loss e progresso.
5. Compare a validação antes/depois. O adapter concluído fica em adapter/run-... dentro do especialista, junto ao report.json.

A busca documental acrescenta até dois fragmentos adjacentes do mesmo documento aos melhores resultados (sem atravessar lacunas de página), quando há espaço no limite de contexto. A síntese deve responder diretamente, organizar o contexto, separar condições/exceções e manter referências. O relatório é diagnóstico, não uma garantia de correção semântica ou de OCR.

O carregamento persistente de adapters no orquestrador ainda não está implementado. Treinamento real e compatibilidade da GPU precisam ser validados no hardware do operador.

## Organização por capítulos e perguntas e respostas

Na nova aba **Perguntas e respostas**, carregue a estrutura documental. O Arandu mantém títulos explícitos, capítulos, seções numeradas, artigos e hierarquia Markdown; o Docling opcional preserva marcadores de títulos detectados. A hierarquia heurística permanece entre páginas do mesmo arquivo, sem cruzar arquivos. Trechos sem título ficam identificados como tal; títulos podem ser reconhecidos incorretamente, especialmente em OCR, sumários e listas. O documento original nunca é modificado.

1. Escolha uma seção, visualize seus fragmentos e selecione a fonte de uma pergunta.
2. Escreva pergunta/resposta ou gere uma sugestão com o Ollama local. A IA propõe um par por fragmento e revisa sua fidelidade em outra chamada. Confira e edite antes de aprovar.
3. Aprove para treino e busca, ou para validação (excluída da busca). Cada par guarda fingerprint, arquivo, seção, página física do PDF, linhas do texto extraído, método e evidência. Pares antigos são ignorados na busca depois de mudanças no índice. Uma pergunta de treino exatamente igual pode usar a resposta humana revisada diretamente; correspondências lexicais próximas apenas ajudam a localizar o fragmento e orientar a síntese local, sem substituir a evidência original. A revisão humana é indispensável; os pares podem ser removidos.
4. Em Referência bibliográfica, confirme os metadados do original (autor, autor de citação, título, edição, local, editora, ano). O formato básico é inspirado nas práticas das NBR 6023, 10520 e 6024. Não certifica conformidade ABNT para todos os tipos documentais. Sem metadados confirmados, cite arquivo, seção, página física e linhas; sem inventar autoria, data ou página impressa. Se o PDF mudar, a referência antiga não é usada. O JSONL de contexto também preserva seção e referência disponível.

A v0.0.25 altera o esquema e o fingerprint do índice; após atualizar, reindexe o acervo, regenere context.jsonl e os embeddings opcionais. Os documentos e exemplos anteriores permanecem intactos. Sugestões vinculadas a fingerprints antigos precisam de nova revisão antes de exportar novo dataset.

## Segunda rodada de recuperação documental

Quando a primeira síntese não é confirmada (seleção inválida, números/siglas sem suporte, resposta vazia ou revisão negativa), o Arandu faz uma rodada adicional limitada:
1. Uma chamada ao modelo analisa a pergunta, os trechos e o motivo da falha; propõe até três consultas curtas e IDs de fontes pertinentes.
2. A busca lexical local pesquisa novamente no mesmo especialista, usando essas variantes, expansões confirmadas das siglas perguntadas e a consulta original. Novos fragmentos recebem espaço no contexto. A decisão do modelo é uma dica de busca, não evidência.
3. Uma nova chamada redige uma resposta diretamente da evidência recuperada; o rascunho rejeitado não é reenviado. Outra chamada revisa as afirmações e sua pertinência à situação, população/objeto e medida original; as checagens locais continuam obrigatórias.
4. Sem confirmação, o chat mostra uma mensagem de insuficiência, com trechos não confirmados separados nas referências. O glossário exibido concentra-se nas siglas perguntadas. Não confundir transcrição de trecho com orientação operacional.

O limite é de uma rodada de recuperação por pergunta (até seis chamadas ao modelo no total, incluindo o retry de JSON e revisões). Quando as chamadas iniciais falham por transporte ou a revisão fica indisponível, não insiste na recuperação. A segunda rodada usa pesquisa lexical, inclusive se a primeira foi híbrida; não modifica arquivos, índice ou pesos. Funciona no Ollama local e nos provedores autorizados explicitamente, que podem cobrar por chamadas adicionais. A verificação é feita pelo próprio modelo, não garante correção e não substitui conferência das fontes originais. A versão 0.0.26 não exige reconstrução do índice da 0.0.25.

## Integração com agentes locais

Execute a partir da raiz do projeto:

```bash
uv run --locked python main.py agent discover
printf '%s' 'Qual o assunto deste documento?' | uv run --locked python main.py rag ask --skill primeiros-socorros --stdin
```

O catálogo JSON lista apenas especialistas ativos e autorizados, com ID, descrição, palavras-chave e contrato CLI. Não inclui documentos, memória ou instruções. O agente deve ter acesso local autorizado ao projeto e executar o comando com o ID desejado; a resposta JSON pode incluir trechos privados. Ainda não há servidor MCP ou acesso remoto.

## APIs de LLM opcionais

O modo automático continua exclusivamente no Ollama local. Para usar APIs no chat documental, escolha um especialista explicitamente e autorize cada consulta. São enviadas a pergunta, histórico e apenas os trechos/glossário necessários para a síntese e revisão, sem incluir caminhos, metadados de arquivos, memória ou instruções privadas do especialista. Os próprios trechos podem conter informações sensíveis; não use materiais sigilosos. As chamadas podem ser cobradas e ficam sujeitas às políticas do provedor. Não há fallback automático para a nuvem.

| Provedor | Chave no ambiente | Modelo no ambiente |
|---|---|---|
| OpenAI | OPENAI_API_KEY | ARANDU_OPENAI_MODEL |
| Anthropic Claude | ANTHROPIC_API_KEY | ARANDU_ANTHROPIC_MODEL |
| Google Gemini | GEMINI_API_KEY | ARANDU_GEMINI_MODEL |

Exemplo no Git Bash (substitua ID_DO_MODELO por um identificador habilitado na sua conta, compatível com a API de texto):

```bash
read -rsp 'OpenAI API key: ' OPENAI_API_KEY; export OPENAI_API_KEY; echo
export ARANDU_OPENAI_MODEL='ID_DO_MODELO'
uv run --locked python main.py rag ask 'Qual o assunto do documento?' --skill primeiros-socorros --model openai --allow-remote
```

Inicie o Studio na mesma janela para habilitar o provedor no seletor. Use `anthropic` ou `gemini` para os demais. O catálogo só informa se chave e modelo estão configurados, não valida credenciais. As APIs são de inferência, não treinamento LoRA. Nenhuma chave deve entrar no Git.

## Atualização da v0.0.16

Faça backup de seus dados e encerre o Studio e o treinamento antes de atualizar. Depois de git pull, execute:

```bash
uv sync --locked
uv run python main.py skill migrate-layout --yes
```

O comando move especialistas anteriormente em skills/installed/ ou skills/specialists/ para skills/<nome>/, sem sobrescrever destinos. As pastas remanescentes das antigas skills internas general, documents e studio, e categorias antigas, são arquivadas em data/legacy_skills/layout-.../. Não há fusão automática dos conhecimentos, memórias ou datasets antigos com as novas Super Skills: revise e restaure o que desejar no especialista correspondente. Dados ainda mais antigos em data/knowledge e data/index permanecem intactos, mas não são usados automaticamente. A migração não é uma transação global; faça backup primeiro.

Os recursos de compartilhamento, assinatura/identidade, pacotes portáteis e Docker foram retirados. Arquivos privados antigos não são apagados automaticamente. Não é necessário executar script de criação de pastas.

## Desenvolvimento

```bash
uv run --locked python -m unittest discover -s tests -v
```

Política local: somente código interno confiável é executado; pesos, adapters, documentos, exemplos, chaves antigas e dados privados são ignorados no Git. A operação local não equivale a isolamento de sistema operacional. Consulte docs/SECURITY.md.
