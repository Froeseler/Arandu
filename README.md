# Arandu

**v0.0.21 — Respostas documentais extrativas**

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
│   └── training/          # Super Skill base: curadoria e treinamento
├── data/                  # Arquivo local, somente quando necessário
├── docs/
└── tests/
```

As duas Super Skills iniciais são:

- **interface:** servidor HTTP local, HTML/CSS/JS, importação de materiais, geração de RAG e arquivos de contexto, chat com seleção de especialistas.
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

Pastas de recursos são criadas quando necessárias. Cada Super Skill é declarativa, salvo os dois módulos internos confiáveis, que o programa importa por caminhos fixos. O catálogo não executa código de especialistas criados localmente nem procura manifestos dentro de recursos.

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

## Especialistas por conhecimento e PDFs grandes

1. No Studio, clique em **Novo especialista** e selecione um ou vários PDFs, TXT ou Markdown. Os arquivos são enviados uma vez para uma prévia temporária privada. A LLM instalada no Ollama identifica o assunto por amostragem e preenche nome, identificador, descrição, palavras-chave e instruções. Revise e edite os campos; clique em **Aceitar informações** ou **Rejeitar e preencher manualmente**. Só a ação **Criar especialista e indexar** efetiva a criação. É possível analisar novamente com outro modelo. Se a LLM/OCR estiver indisponível ou a resposta não for válida, preencha manualmente sem perder os arquivos já importados. A prévia analisa até oito arquivos, até quatro páginas distribuídas por PDF (OCR seletivo), com orçamento total de 8.000 caracteres de texto. Não substitui a indexação integral. Todos os arquivos selecionados são preservados para a indexação. Prévia descartada ao cancelar/navegar ou encerrar o Studio normalmente; após falha abrupta, podem restar pastas privadas `data/.preview-*` que podem ser removidas com o Studio fechado.
2. O Arandu importa por fluxo binário, calcula o hash SHA-256, extrai texto por página, identifica siglas e indexa fragmentos com referências físicas. O OCR é ativado por padrão para novos especialistas; páginas sem texto útil ou com imagem direta e pouco texto são candidatas.
3. A importação pelo Studio prepara o índice SQLite FTS5 e o arquivo local `skills/<nome>/state/context.jsonl`. Cada registro JSONL traz texto, arquivo, página, linhas e método de extração. Esse arquivo é um snapshot de contexto, não um dataset supervisionado, e não é enviado inteiro ao LLM.
4. Adicione mais documentos ao mesmo especialista ou crie especialistas diferentes.
5. Abra **Chat com especialistas** e selecione Automático (padrão) ou um especialista específico. O chat compara evidências no acervo e contexto das perguntas anteriores; se a seleção for ambígua ou não houver evidência, não inventa resposta. Mostra o especialista e as referências. A consulta usa apenas os trechos relevantes, não o PDF completo. O buscador prioriza cobertura dos termos e tenta corrigir erros simples de digitação usando o vocabulário local, sem alterar a pergunta nem corrigir siglas. O padrão é RAG extrativo: o Ollama recebe um esquema JSON restrito aos IDs de fragmentos permitidos, com até duas tentativas. O código não publica prosa redigida pelo modelo; reproduz os fragmentos integrais do índice escolhidos pelo modelo e monta um glossário de definições explicitamente registradas no acervo (até oito siglas, priorizando a pergunta). Siglas pedidas não definidas são declaradas desconhecidas; conflitos não são resolvidos por adivinhação. A fidelidade é ao texto extraído, não garantia de pertinência, exatidão do OCR ou validade do protocolo. Confira a página inteira, condições e documento original antes de aplicar procedimentos. Se a seleção falhar, o chat mostra os trechos recuperados para conferência. O modo de laboratório somente instruções e o comando ask sem RAG não têm essa proteção.

O novo limite de proteção é **2 GiB por PDF** (antes 32 MiB), 2 MiB por TXT/MD e até 2.000 documentos por especialista. Não há teto fixo cumulativo de páginas, páginas OCR, texto extraído, fragmentos ou tamanho total do acervo. Tamanho real depende do disco, RAM, complexidade e tempo. Mantemos proteções por página de 8 MiB de conteúdo/texto e 20 milhões de pixels para OCR, com redução adaptativa de resolução e timeout por página. A biblioteca PDF pode manter caches internos; não há isolamento rígido de memória nem garantia para PDF arbitrário. PDFs protegidos por senha ou corrompidos são rejeitados. A reconstrução publica o índice somente após sucesso e reaproveita extração/OCR de arquivos inalterados. Por segurança, os hashes são verificados a cada consulta; bibliotecas muito grandes podem ter latência. A indexação inicial longa precisa permanecer aberta; ainda não há retomada após interrupção.

OCR usa Tesseract instalado localmente, com idiomas `por` e `eng` disponíveis no PATH (`tesseract --list-langs`). Para especialistas antigos, habilite OCR no painel Conhecimento; para novos, mantenha a caixa OCR marcada. Se o idioma faltar, a indexação informa a dependência necessária. Páginas mistas complexas, tabelas e OCR podem conter lacunas ou erros: confira a fonte. Os documentos originais permanecem preservados.

A busca textual funciona sem embeddings. Para habilitar busca híbrida, instale BGE-M3 no Ollama local e execute `uv run python main.py rag embed --skill primeiros-socorros` após indexar. Os vetores são construídos em lotes, e a busca compara vetores por fluxo; não há teto de 20.000 fragmentos. Refaça o índice vetorial após alterações; se ausente ou desatualizado, usa busca textual. A opção híbrida utiliza o índice vetorial existente, não o cria automaticamente.

```bash
uv run python main.py rag chat --model qwen --skill auto
```

O comando `ask` sem RAG permanece disponível para consultas gerais; use o chat ou `rag ask --skill auto` para consultas fundamentadas. Memória persistente opt-in, isolada por especialista. A Super Skill training é usada somente quando explicitamente selecionada. RAG especializa pelo conhecimento em tempo de consulta; não modifica os pesos do modelo. Dados e instruções locais não são enviados para serviços externos pelo Arandu.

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
1. Selecione o especialista e adicione exemplos revisados de treino e validação.
2. Gere um snapshot JSONL local.
3. Verifique hardware, selecione checkpoint e configure LoRA/QLoRA.
4. Acompanhe loss e progresso; compare a validação antes/depois.
5. O adapter concluído fica em adapter/run-... dentro do especialista, junto ao report.json.

O carregamento persistente de adapters no orquestrador ainda não está implementado. Treinamento real e compatibilidade da GPU precisam ser validados no hardware do operador.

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
