# Arandu

**v0.0.17 — Super Skills**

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

- **interface:** servidor HTTP local, HTML/CSS/JS, conversação e gestão visual das Super Skills.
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

Importe documentos pela interface ou copie para knowledge/; o índice é reconstruído quando o conteúdo muda. OCR opcional usa Tesseract local (config/ocr.toml ou ocr.toml na Super Skill). Memória persistente opt-in, isolada por Super Skill. A interface é o fallback de roteamento; a Super Skill training é usada somente quando explicitamente selecionada. Dados e instruções locais não são enviados para serviços externos pelo Arandu.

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
