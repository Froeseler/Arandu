# Arandu

Ecossistema modular de inteligência artificial, local-first, com visão de rede descentralizada e especialização por skills. Versão **0.0.16**.

## Executar
Python 3.11 ou superior e uv. A instalação padrão inclui pypdf e utiliza uv.lock.

    uv sync --locked

    uv run --locked python main.py catalog
    uv run --locked python main.py ask "Olá, Arandu" --model demo
    uv run --locked python -m unittest discover -s tests -v

Para recriar somente a estrutura, sem alterar arquivos existentes: `uv run --locked python setup_structure.py`. Em uma pasta sem código, esse script cria arquivos vazios (não instala a implementação).

O modo demo testa o fluxo, não gera respostas com IA.

### IA local com Ollama
Com Ollama instalado e em execução localmente, baixe o modelo se ainda não o tiver:

    ollama pull qwen2.5:3b
    uv run --locked python main.py ask "O que é inteligência artificial?" --model qwen --skill general
    uv run --locked python main.py ask "Texto: RCP significa reanimação cardiopulmonar. Qual o significado de RCP?" --model qwen --skill documents

O catálogo inclui Llama (requer instalação de llama3.2:3b), Laya e BGE-M3. Laya segue sem integração funcional. BGE-M3 realiza roteamento semântico opcional; não é um modelo de geração. Skills iniciais são instruções de prompt, não adapters treinados. RAG lexical local disponível para TXT/Markdown e PDF com texto selecionável.

### Docker (demonstração)
    docker compose run --rm arandu
    docker compose run --rm arandu ask "Olá" --model demo
O serviço não tem acesso à rede. A inferência Ollama deve ser executada diretamente no host nesta versão.

## Organização
- core: orquestrador, catálogos, segurança mínima e backends.
- models: manifestos de modelos; pesos não versionados.
- skills: capacidades declarativas; interfaces e segurança complementar previstas aqui.
- native: futura otimização C/C++.
- data/shared: armazenamento local, não versionado por padrão.
- config/docs/tests: configuração, decisões e validação.

Veja [arquitetura](docs/ARCHITECTURE.md), [segurança](docs/SECURITY.md) e [instruções para agentes](AGENTS.md).
Rede distribuída, adapters, treinamento, GUI e instalador são etapas futuras. Licença ainda não definida.

## Roteamento automático
O padrão de `ask` passou a ser `--model auto --skill auto` na v0.0.2.
O Arandu identifica a skill por palavras-chave declaradas no manifesto e consulta os modelos instalados pelo Ollama local. A preferência Qwen/Llama é configurável em `config/routing.toml`; não é um ranking de qualidade.

    uv run --locked python main.py plan "Analise a sigla do documento" --model demo
    uv run --locked python main.py plan "Analise a sigla do documento"
    uv run --locked python main.py ask "Explique inteligência artificial" --explain
    uv run --locked python main.py ask "Analise o texto" --model qwen --skill documents

O plano mostra somente identificadores e motivos, sem copiar a consulta. Não grava logs. Se não houver modelo compatível localmente, a execução automática falha explicitamente; nunca usa demo ou rede como substituto silencioso.
A seleção por palavras-chave é heurística; desde v0.0.3, ausência de correspondência inequívoca permite uma segunda etapa semântica local. Use `--skill` para corrigir decisões. Use rag ask para pesquisar arquivos; ask normal não acessa o acervo.
`--stdin` permite ler uma consulta da entrada padrão em vez de passá-la como argumento, por exemplo com redirecionamento de arquivo local. Não elimina outros riscos de exposição do terminal ou do serviço Ollama.


## Roteamento semântico (v0.0.3)
Se não houver correspondência inequívoca por palavras-chave, o Arandu tenta classificar a consulta por similaridade de cosseno com as descrições públicas das skills declaradas em seus manifestos. Requer o BGE-M3 local no Ollama:

    ollama pull bge-m3
    uv run --locked python main.py plan "Decifre o significado dessas abreviações"
    uv run --locked python main.py ask "Decifre o significado dessas abreviações" --explain

O plano poderá indicar semantic_match, semantic_general, semantic_low_similarity, semantic_ambiguous, semantic_unavailable, semantic_profiles_unavailable ou semantic_error. A skill geral é o fallback, não uma garantia de qualidade. Uma skill manual ou uma correspondência inequívoca pula embeddings. Demo também nunca aciona embeddings.

A seção [semantic] de config/routing.toml controla o uso e os limiares de similaridade (0.55) e margem (0.05), valores heurísticos ainda não calibrados. O batch local inclui a consulta e os perfis declarados, sem persistência pelo Arandu. O servidor recebe keep_alive "0s" para solicitar a liberação do embedding após uso. BGE-M3 e Qwen não precisam ficar carregados simultaneamente. O roteamento semântico não indexa documentos; para RAG lexical, use os comandos abaixo.


## Biblioteca local por skill (v0.0.4)
O RAG é solicitado explicitamente com `rag`; `ask` normal mantém o comportamento anterior.
1. Copie arquivos .txt ou .md UTF-8 e PDFs textuais autorizados para `data/knowledge/documents/` (a primeira consulta cria a pasta se não existir).
2. Execute `rag search` ou `rag ask`: o índice é criado ou atualizado automaticamente.
3. Use `rag status` para verificar o estado ou `rag index` para forçar a reconstrução.

    uv run --locked python main.py rag index --skill documents
    uv run --locked python main.py rag search "Qual o significado de RCP?" --skill documents
    uv run --locked python main.py rag ask "Qual o significado de RCP?" --skill documents --model qwen
    uv run --locked python main.py rag ask "Qual o significado de RCP?" --skill documents --model demo

O índice SQLite FTS5 (requer Python com FTS5) é reconstruído por skill em `data/index/` e contém texto em claro; nem o acervo nem o índice entram no Git ou no contexto Docker padrão. Não aprova nem anonimiza conteúdo. Não use dados sensíveis sem revisar o ambiente local. PDF textual é suportado a partir da v0.0.6; OCR opcional de PDFs digitalizados a partir da v0.0.9; Word e imagens avulsas ainda não. Na v0.0.5 a próxima consulta atualiza documentos alterados ou removidos; enquanto não houver consulta ou indexação, índices antigos contêm instantâneos do conteúdo. Recriar o índice não garante eliminação forense.
A recuperação lexical usa palavras normalizadas e BM25; não é busca vetorial BGE-M3. Limites iniciais: 200 arquivos por skill, 2 MiB por TXT/Markdown, 32 MiB por PDF, 128 MiB de entrada total e 32 MiB de texto extraído total, até 20.000 fragmentos, até seis fontes por pergunta. Nenhum trecho encontrado significa que não será chamada a geração. `rag search` funciona sem Ollama. O RAG é executado no host nesta versão; o Compose não monta data.
A resposta JSON retorna answer, status e sources com título relativo do arquivo, faixa de linhas e texto. O código rejeita respostas sem referências [F1] ou com IDs desconhecidos, mas `cited_unverified` indica que a relação factual entre resposta e fonte ainda deve ser verificada. A sobreposição lexical não garante relevância e o modelo pode errar ou inventar afirmações. Consulte sempre os trechos recuperados.


## Atualização automática (v0.0.5)
Antes de cada pesquisa RAG, o Arandu calcula uma impressão SHA-256 dos caminhos relativos e conteúdos dos arquivos elegíveis da biblioteca solicitada. Se o índice não existir, estiver em formato anterior ou o conteúdo tiver mudado, ele é reconstruído por inteiro em arquivo temporário e substituído após sucesso. Se o conteúdo não mudou, o índice é reaproveitado. Falhas de leitura ou atualização interrompem a consulta; o índice antigo não é usado como fallback.
Não há monitor contínuo nem atualização incremental por documento; a verificação ocorre sob demanda e lê os arquivos (até 128 MiB brutos desde v0.0.6), sem GPU, sem LLM e sem envio de dados. Arquivos de versões futuras são preservados. O comando status verifica o acervo sem reconstruir:

    uv run --locked python main.py rag status --skill documents
    uv run --locked python main.py rag search "RCP" --skill documents

Estados: missing, outdated, needs_rebuild e current.

 
## Processamento de PDF textual (v0.0.6)
A instalação padrão via `uv sync --locked` já inclui pypdf. O código de TXT/Markdown ainda não requer carregar pypdf. O extra pdf é mantido como alias de compatibilidade para comandos antigos.
Copie o PDF autorizado para `data/knowledge/documents/` e consulte normalmente:

    uv run --locked python main.py rag search "RCP"
    uv run --locked python main.py rag ask "RCP" --model qwen
    uv run --locked python main.py rag status

As fontes de PDF têm page (página física de 1 em diante, não rótulo impresso) e linhas relativas ao texto extraído daquela página. Fragmentos não atravessam páginas. Em textos simples page é null. O status inclui pdf_summary e pages_without_text. Consultas avisam em stderr quando há páginas sem texto extraído; isso pode indicar digitalização ou simplesmente páginas vazias. Na v0.0.6 OCR ainda não estava disponível; PDFs criptografados não são suportados.
O limite inicial é 2000 páginas por PDF (10.000 no acervo), 32 MiB por PDF e 8 MiB de texto extraído por PDF; arquivos acima de qualquer limite devem ser reduzidos/fragmentados. Não há limite de 300 páginas. Os limites de entrada e de texto extraído não são garantias de memória: o parser pode descomprimir conteúdo antes da verificação. Use somente PDFs confiáveis. Ainda não há sandbox de parser, reconhecimento de tabelas ou garantia de ordem de leitura; não indexe PDFs externos não confiáveis. Índices anteriores são reconstruídos automaticamente na próxima consulta. Fonte: https://pypdf.readthedocs.io/en/stable/user/extract-text.html.


## Ambiente de desenvolvimento (v0.0.7)
O gerenciador oficial do Arandu é uv. pyproject.toml declara dependências e uv.lock fixa versões e hashes dos artefatos. Clone ou atualize o repositório, rode `uv sync --locked` e execute comandos com `uv run --locked python main.py`. Não é necessário ativar a .venv nem instalar pacotes globalmente.
Para mudar dependências, use uv add/remove e versionar pyproject.toml e uv.lock juntos. Não edite o lock manualmente. O Docker Compose continua sendo apenas demonstração isolada, sem instalação dessas dependências nem acesso ao acervo.

 
## Glossário contextual de siglas (v0.0.8)
Na indexação de TXT, Markdown e texto extraído de PDF, o Arandu procura definições explícitas em uma linha, por exemplo:
- RCP significa reanimação cardiopulmonar.
- Reanimação Cardiopulmonar (RCP).
- RCP — Reanimação Cardiopulmonar.

Consulte uma ou mais siglas diretamente no SQLite, sem LLM:

    uv run --locked python main.py rag glossary RCP CBMMG
    uv run --locked python main.py rag ask "Qual o significado de RCP?"

Para perguntas diretas que correspondam aos padrões de significado de sigla, o retorno é determinístico: acronym_defined, acronym_conflict ou undefined_acronym. Não consulta o Ollama nesses casos; exibe as definições da biblioteca e fontes. Definições iguais após normalização de caixa, acentos e espaços são agrupadas; até oito significados distintos por sigla são exibidos, indicando quando há mais. A falta de definição explícita não prova que a sigla não tenha um significado. Uma pergunta normal de RAG inclui até quatro siglas maiúsculas detectadas na consulta e até duas definições de cada uma no contexto do modelo, além das fontes lexicais.
O índice schema 4 é reconstruído automaticamente após a atualização. Cada definição guarda o trecho, arquivo, página física (PDF) e linhas extraídas. A extração por padrões é heurística: não interpreta semântica, não reconhece todas as formas, pode confundir rótulos e pode perder definições quebradas em várias linhas ou tabelas. Conflitos de texto não necessariamente são contradições semânticas. Consulte a fonte original, especialmente em aplicações críticas. Não há expansão por conhecimento geral para perguntas diretas reconhecidas.

## Contexto da conversa e OCR (v0.0.9)

Use o chat interativo para selecionar automaticamente uma base local usando a pergunta atual e até quatro perguntas anteriores (em memória, sem salvar conversas):

    uv run --locked python main.py rag chat --model qwen
    uv run --locked python main.py rag ask "Qual o significado de RCP?" --skill auto --model qwen --context "primeiros socorros emergencia cardiaca"

A seleção compara cobertura lexical de termos nas fontes de cada skill autorizada que possui pasta em data/knowledge/. A pergunta atual tem peso maior; o histórico ajuda a desempatar. Não compara pontuações BM25 entre bases, não usa embeddings de documentos e não tem calibração probabilística. O campo routing explica os candidatos; empates pedem esclarecimento. O modo manual continua disponível. Dentro de uma base, definições conflitantes só são selecionadas com evidência contextual lexical suficiente e única; o glossário ainda mostra os demais significados. O comando /reset limpa o contexto e sair encerra a sessão.
Para criar bases adicionais, declare uma skill com manifesto schema_version=1, id único, title, permissions=[] e SKILL.md, e coloque seus documentos em data/knowledge/<id>/. As bases documents e general já são cadastradas.

OCR é opcional. Instale Tesseract 5 localmente (veja https://tesseract-ocr.github.io/tessdoc/Installation.html), adicione o executável ao PATH e instale os idiomas português (por) e inglês (eng). Verifique:

    tesseract --version
    tesseract --list-langs
    uv sync --locked

Em config/ocr.toml, defina enabled = true, language = "por+eng" e dpi = 200. A alteração da configuração invalida o índice automaticamente. Em seguida:

    uv run --locked python main.py rag index --skill documents
    uv run --locked python main.py rag status --skill documents
    uv run --locked python main.py rag ask "Qual o significado de RCP?" --model qwen

A extração mantém o texto original de páginas textuais e usa PDFium/Pillow/Tesseract apenas nas páginas sem texto. A fonte inclui method=text ou method=ocr, página e linhas extraídas; status lista ocr_pages e pages_without_text. O OCR pode errar caracteres, não corrige automaticamente tabelas ou escrita à mão e não processa imagens inseridas em páginas com algum texto. Limites: 100 páginas OCR por acervo, 20 milhões de pixels por página e 60 segundos por chamada Tesseract. Falhas interrompem a atualização, sem reutilizar resultados antigos. Divida acervos digitalizados maiores em bases de skills distintas. Não há garantia de isolamento contra PDF malicioso.

## Busca híbrida com BGE-M3 (v0.0.10)
A busca lexical continua padrão. Para habilitar a recuperação semântica, instale o modelo local, prepare o índice vetorial de cada base autorizada e selecione explicitamente o modo híbrido:

    uv sync --locked
    ollama pull bge-m3
    uv run --locked python main.py rag embed --skill documents
    uv run --locked python main.py rag search "Como realizar massagem cardíaca?" --retrieval hybrid
    uv run --locked python main.py rag ask "Como realizar massagem cardíaca?" --model qwen --retrieval hybrid
    uv run --locked python main.py rag chat --model qwen --retrieval hybrid

rag embed gera vetores em lotes de 16 e armazena no SQLite local data/index/<skill>.vectors.sqlite3. O índice textual continua separado. A busca combina listas BM25 e cosseno com Reciprocal Rank Fusion (RRF), sem misturar escalas diretamente. A pergunta atual domina o histórico (80/20 para semântica); candidatos devem passar pelo limiar de similaridade atual 0.50, não calibrado. Perguntas diretas sobre significado de siglas continuam determinísticas pelo glossário e não usam embeddings. O roteamento automático prioriza uma escolha lexical inequívoca; quando inconclusiva, pode tentar comparar vetores das bases elegíveis, exigindo índices válidos para todas as bases comparadas e margem 0.05. Não é uma garantia de relevância.

No resultado retrieval, used=hybrid indica índice semântico consultado; semantic_state=current significa que a busca semântica funcionou, mesmo se não encontrou candidatos. Se o índice estiver ausente, desatualizado, incompatível com o digest do modelo ou se a API do Ollama falhar, a busca informa a condição e usa somente a lexical. Execute rag embed novamente após mudar documentos, configuração/extração OCR ou modelo de embeddings; a reconstrução vetorial não é automática para evitar latência inesperada. rag index atualiza apenas o índice textual. A comparação é vinculada ao conteúdo e ordem dos fragmentos e ao digest retornado pelo Ollama.

O modo híbrido usa busca exata linear sobre vetores float32, com até 20.000 fragmentos e 4096 dimensões por vetor; ainda não existe busca aproximada HNSW, indexação incremental ou benchmark de latência. A configuração de model_id da seção [semantic] identifica também o modelo vetorial. Durante a construção o Ollama pode manter o modelo por dois minutos entre lotes; ao final solicita descarregamento. O uso explícito do modo híbrido consulta embeddings locais mesmo com --model demo, que continua sem geração de texto.

O índice vetorial pode conter informação sensível derivada dos documentos. Os arquivos não entram no Git. Após excluir arquivos do acervo, reconstrua ou apague também o índice vetorial obsoleto; isso não garante eliminação forense. Não envie acervo para modelos em nuvem. A referência de cada trecho conserva arquivo, página, linhas e método de extração textual/OCR. API: https://docs.ollama.com/capabilities/embeddings.

## Skills autocontidas e memória persistente (v0.0.11 — layout histórico)
**Atenção:** a v0.0.13 simplificou os caminhos; veja a seção Layout compacto ao final. Os comandos de memória permanecem iguais.
Cada skill cadastrada passa a ser dona de seus documentos e recursos privados. Exemplo:

```text
skills/specialists/documents/
├── manifest.toml
├── SKILL.md
├── config/
│   ├── ocr.example.toml
│   └── ocr.toml                 # opcional, criado pelo usuário
├── knowledge/                   # documentos locais
├── index/
│   ├── knowledge.sqlite3        # texto, glossário, OCR
│   └── knowledge.vectors.sqlite3 # BGE-M3
├── memory/
│   └── memory.sqlite3           # notas e preferências
└── resources/                   # arquivos auxiliares privados, opcionais
```

Todas as pastas de dados são opcionais e criadas quando usadas; resources é uma pasta de organização, não executada nem automaticamente indexada. Modelos-base e infraestrutura de execução continuam comuns em models/ e core/. Skills podem possuir cópias independentes de arquivos e configuração. O catálogo não interpreta manifestos dentro de recursos de skills já cadastradas. OCR específico da skill em config/ocr.toml substitui o padrão global quando presente. Copie o arquivo ocr.example.toml da skill para ocr.toml para personalizar; o arquivo específico é ignorado pelo Git.

A versão anterior continua funcionando com data/knowledge/<skill>/ e data/index/ enquanto knowledge/ da skill não existir. Para migrar sem perda:

    uv run --locked python main.py skill resources --skill documents
    uv run --locked python main.py skill migrate --skill documents
    uv run --locked python main.py rag index --skill documents
    uv run --locked python main.py rag embed --skill documents

migrate **copia** os documentos legados; não sobrescreve destino existente, não apaga os originais e não copia índices derivados. Após conferir a cópia, remova o legado manualmente se desejar. Uma vez criada a pasta knowledge/ local, ela tem prioridade e alterações no legado deixam de ser lidas. Não remova a pasta nova sem avaliar se a antiga ainda existe, pois a compatibilidade pode reativar a base antiga. As bases novas ficam dentro da skill desde a primeira indexação.

A memória persistente é local, independente, desativada inicialmente e controlada pelo usuário:

    uv run --locked python main.py memory enable --skill documents
    uv run --locked python main.py memory add --skill documents "Preferir explicações objetivas" --kind preference
    uv run --locked python main.py memory add --skill documents "Treinamento de primeiros socorros"
    uv run --locked python main.py memory list --skill documents
    uv run --locked python main.py memory update --skill documents 1 "Utilizar respostas objetivas" --kind preference
    uv run --locked python main.py memory remove --skill documents 1
    uv run --locked python main.py memory disable --skill documents
    uv run --locked python main.py memory clear --skill documents --yes
    uv run --locked python main.py memory status --skill documents

Notas são recuperadas por sobreposição lexical; preferências podem ser usadas mesmo sem termo coincidente. Até três registros por pergunta, no máximo 1000 caracteres por registro e 1000 registros por skill. A memória não é fonte factual do RAG, não alimenta o glossário e não é utilizada para escolher entre bases. Após a seleção, apenas a memória da skill escolhida é consultada. Não há aprendizado automático de pesos ou treinamento QLoRA. Por padrão, nenhuma pergunta ou resposta é gravada. Para lembrar perguntas explicitamente:

    uv run --locked python main.py rag chat --skill documents --model qwen --remember --retrieval hybrid

--remember exige uma skill manual e memória habilitada; salva perguntas de até 1000 caracteres, não respostas geradas. A memória comum da sessão (quatro perguntas) continua em RAM, inclusive durante roteamento automático. /reset apaga apenas o histórico da sessão; memory clear --yes apaga os registros persistentes da skill, mantendo seu estado ativado/desativado. Desativar não apaga registros. A remoção SQLite usa secure_delete, mas não fornece eliminação forense. Não há criptografia nem isolamento OS; não inclua segredos sem avaliar o ambiente, e use --stdin para reduzir exposição de uma nota no histórico do terminal.

## Skills portáteis (v0.0.12)
O gerenciador local usa pacotes ZIP com extensão .arandu, formato 1 (sem assinatura) ou 2 (assinado), versão MAJOR.MINOR.PATCH, manifesto e inventário SHA-256 de arquivos. Não há distribuição pela rede nesta versão.

Crie uma skill própria e veja seu armazenamento:

    uv run --locked python main.py skill create --skill primeiros-socorros --title "Primeiros socorros"
    uv run --locked python main.py skill resources --skill primeiros-socorros
    uv run --locked python main.py skill list

As skills criadas/instaladas ficam em skills/installed/<id>/, ignoradas pelo Git e pelo Docker. Edite SKILL.md, manifest.toml e adicione seus documentos em knowledge/. O modelo-base continua separado.

Exporte um pacote:

    uv run --locked python main.py skill export --skill primeiros-socorros primeiros-socorros.arandu
    uv run --locked python main.py skill export --skill primeiros-socorros primeiros-socorros-com-acervo.arandu --package-version 1.0.0 --include-knowledge

Por padrão entram somente manifest.toml, SKILL.md e config/ocr.example.toml se existir. Revise também esses arquivos antes de compartilhar. --include-knowledge acrescenta TXT, Markdown e PDF autorizados, inclusive acervo legado se ativo; nunca inclui memória, índices, configuração ativa, resources/, adapters, datasets, pesos, scripts ou dependências. Pacotes não podem sobrescrever o destino.

Em outra instalação do Arandu, sem a mesma skill cadastrada:

    uv run --locked python main.py skill inspect primeiros-socorros.arandu
    uv run --locked python main.py skill install primeiros-socorros.arandu --trust
    uv run --locked python main.py rag index --skill primeiros-socorros

Compare o SHA-256 informado por um canal confiável, opcionalmente passando --sha256 seguido do hash esperado tanto em inspect quanto em install. O inventário valida a integridade dos arquivos, não autentica o autor. --trust confirma a decisão do usuário após inspeção, não é assinatura digital. Não instale arquivos de fontes desconhecidas. A inspeção mostra instruções, nomes, hashes e tamanhos, não garante ausência de informações sensíveis nem avalia a qualidade do conteúdo. PDFs não são abertos na instalação; ao indexá-los vale a limitação de ausência de sandbox.

    uv run --locked python main.py skill disable --skill primeiros-socorros
    uv run --locked python main.py skill enable --skill primeiros-socorros
    uv run --locked python main.py skill uninstall --skill primeiros-socorros --yes

Desativar exclui a skill do catálogo ativo, sem tocar na memória e nos documentos; a skill general obrigatória não pode ser desativada pelo CLI. Desinstalar uma skill gerenciada move a pasta inteira para data/retired_skills/<id>-.../<id>, preservando os dados locais; não apaga permanentemente. Não desinstala skills internas. Não há atualização automática, sobrescrita, restauração automática do arquivo arquivado, marketplace, execução de código externo, QLoRA ou avaliação semântica nesta etapa. Para restaurar um arquivo arquivado, preserve a pasta e faça a restauração manual somente após verificar que o ID está livre. O Docker ainda é uma demonstração isolada; skills instaladas e marcadores de desativação locais não entram na imagem.

## Layout compacto das skills (v0.0.13)
Nova estrutura das skills internas:

```text
skills/
├── documents/
│   ├── manifest.toml
│   ├── SKILL.md
│   ├── ocr.example.toml
│   ├── ocr.toml        # opcional, configuração local
│   ├── knowledge/      # documentos
│   └── state/          # memória e índices SQLite separados
├── general/
│   └── ...
└── installed/          # skills locais criadas e importadas
```

As pastas knowledge/ e state/ são criadas conforme necessário. state/ contém memory.sqlite3, knowledge.sqlite3 e knowledge.vectors.sqlite3, arquivos distintos para manter gerenciamento independente. resources/ continua opcional, não é criada automaticamente. As categorias vazias antigas foram removidas do repositório, mas categorias que contêm skills ou dados próprios não são apagadas pelo programa. O modelo-base e os motores de execução permanecem comuns.

Ao atualizar do layout anterior, git pull move arquivos rastreados, mas não move os documentos, índices e memórias ignorados pelo Git. A aplicação reconhece recursos antigos em skills/specialists/documents/ e skills/specialists/general/ e, para skills locais, seus antigos index/, memory/ e config/. O acervo antigo data/knowledge/<id>/ continua como alternativa. Para consolidar, encerre outras instâncias do Arandu e execute:

    uv run --locked python main.py skill resources --skill documents
    uv run --locked python main.py skill compact --skill documents
    uv run --locked python main.py skill resources --skill documents
    uv run --locked python main.py rag index --skill documents
    uv run --locked python main.py rag embed --skill documents

Repita para general e outras skills, se necessário. compact copia documentos, configuração OCR privada e recursos auxiliares do diretório antigo quando não existe destino, usa backup SQLite para memória e conserva os originais. Índices são reconstruídos, não copiados. Se ambas as pastas já contiverem dados, a nova tem prioridade e não se fundem nem se sobrescrevem arquivos. Depois de compactar, o marcador .compact impede reativação automática de estado legado. Compare os dados e exclua cópias antigas manualmente somente após confirmação. A compactação é repetível e não é uma transação única entre todos os arquivos; se interrompida, execute novamente. Não grave dados em duas instâncias durante a migração.

Para configurar OCR por skill, copie ocr.example.toml para ocr.toml diretamente dentro dela. A configuração global continua padrão se não existir específica. O formato legado do pacote .arandu permanece 1: o exemplo OCR ainda é serializado como config/ocr.example.toml no ZIP, e é instalado como ocr.example.toml no layout compacto. As memórias, índices, estado e OCR privado continuam fora do pacote e por padrão do Git/Docker.

## Identidade e assinatura de skills (v0.0.14)

Crie uma identidade local uma única vez e exporte a chave pública:

    uv run --locked python main.py identity init
    uv run --locked python main.py identity public meu-no.arandu.pub

A senha é solicitada interativamente, sem argumento de linha de comando. Guarde a chave privada criptografada em `data/identity.pem` e mantenha uma cópia de segurança protegida; não compartilhe esse arquivo nem a senha. A chave pública e seu fingerprint SHA-256 podem ser compartilhados. No Linux a chave privada é criada com modo 0600; no Windows também proteja o diretório pelas ACLs da conta.

Exporte uma skill existente com assinatura Ed25519, sem acervo por padrão:

    uv run --locked python main.py skill export --skill primeiros-socorros primeiros-socorros-assinado.arandu --sign
    uv run --locked python main.py skill inspect primeiros-socorros-assinado.arandu

No outro computador (onde o ID da skill não existe), confira o fingerprint completo da chave pública por um canal independente e confiável antes de registrar a confiança. Substitua FINGERPRINT pelo hash confirmado (64 caracteres hexadecimais):

    uv run --locked python main.py identity trust meu-no.arandu.pub --fingerprint FINGERPRINT --label "Autor conhecido"
    uv run --locked python main.py skill inspect primeiros-socorros-assinado.arandu
    uv run --locked python main.py skill install primeiros-socorros-assinado.arandu --trust --require-signed

`signature_valid` confirma a assinatura; `trusted_signer` confirma confiança local na chave. Uma assinatura não comprova a identidade civil, a segurança ou a qualidade das instruções e documentos. O pacote não é criptografado. Use sempre `--require-signed` ao receber pacotes que deveriam ser assinados: sem essa opção, a instalação de pacotes legados sem assinatura continua possível mediante `--trust`, inclusive se alguém remover uma assinatura e reconstruir um pacote no formato 1. 

    uv run --locked python main.py identity list
    uv run --locked python main.py identity revoke FINGERPRINT --yes

A revogação bloqueia futuras instalações assinadas pela chave nesse computador; não é propagada em rede nem desativa automaticamente skills já instaladas (use skill disable). O registro fica em `data/publishers.sqlite3`. Não há rotação/recuperação automática de chaves, rede P2P ou sandbox completa nesta etapa.

## Arandu Studio (v0.0.15)

Interface visual local para desenvolver especialistas. Execute:

    uv sync --locked
    uv run --locked python main.py studio

O navegador abre uma página em 127.0.0.1, com porta automática. Para indicar uma porta ou impedir a abertura automática, use `studio --port 8765 --no-browser`. Encerre com Ctrl+C no terminal. Não publique a porta por proxy ou Docker; a demonstração Compose permanece inalterada.

- Visão geral de skills ativas e modelos **catalogados** (não verifica instalação).
- Nova skill: nome, ID, descrição, palavras-chave e instruções. A sugestão opcional por IA usa a skill Studio e o Ollama local; o operador deve revisar/aplicar o texto antes de criar. Skills criadas localmente permitem editar instruções sem alterar pacotes instalados.
- Conhecimento: importação explícita de TXT/MD/PDF, sem sobrescrever arquivos e com limites do acervo; botão de indexação usa o RAG/OCR existentes. OCR depende da configuração e instalação locais.
- Treinamento: curadoria manual de exemplos pergunta/resposta, separados em treino e validação. Não aceita pergunta normalizada duplicada entre conjuntos; isso não evita toda contaminação semântica. Exporta snapshots JSONL de mensagens por conjunto para a pasta `dataset/` da skill. Um exemplo por conjunto é somente o mínimo para exportação, não significa dataset suficiente. Não altera pesos, não executa LoRA/QLoRA e não cria adapters ainda.
- Laboratório: teste local com modelo catalogado ou automático, usando instruções ou RAG, com fontes quando recuperadas. O modelo demo não produz inferência real.
- Configuração: instruções e controle opt-in de memória.

Os arquivos do Studio são HTML, CSS e JS locais em `skills/studio/`; o servidor e as ações autorizadas são implementados em `core/studio.py` e não importam código de skills baixadas. O Studio é explicitamente selecionado (manual_only) e não participa do roteamento automático. Versões anteriores podem rejeitar manifestos/pacotes que incluam o novo campo opcional. O código estático do Studio não entra em pacotes .arandu, assim como datasets, índices e memórias. Use o Studio em uma sessão de usuário confiável. Não há autenticação multiusuário, sandbox, descoberta P2P ou monitoramento de GPU nesta versão.

## Arandu Trainer (v0.0.16)

O Studio agora inicia um worker PEFT local para treinar adapters, sem modificar os pesos-base. A tela Treinamento apresenta seleção de snapshot, checkpoint, LoRA ou QLoRA, dispositivo, hiperparâmetros, progresso, loss, VRAM alocada pelo worker, RAM disponível e telemetria NVIDIA quando nvidia-smi está instalado. O ambiente principal continua leve; o treinador usa uma venv independente. A instalação de dependências e o download de pesos são ações explícitas do operador e podem consumir vários GB.

### Instalação opcional (NVIDIA, Windows ou Linux)

No diretório do projeto:

    uv venv --python 3.11 .trainer-venv
    uv pip install --python .trainer-venv --index-url https://download.pytorch.org/whl/cu126 torch==2.8.0
    uv pip install --python .trainer-venv -r trainer-requirements.txt

Essa é uma configuração inicial de referência CUDA 12.6. Confira o driver e a arquitetura da GPU; as bibliotecas e wheels variam por sistema. A versão do Torch acima tem wheel cu126; não é garantia de compatibilidade com sua GPU. O worker testa uma operação CUDA antes de carregar o modelo e QLoRA exige bitsandbytes funcional. Para CPU, instale a wheel CPU no lugar da CUDA usando `--index-url https://download.pytorch.org/whl/cpu`, selecione LoRA/CPU e use um modelo pequeno. As dependências opcionais do ambiente de treinamento são intervalos em trainer-requirements.txt, não estão no lock do ambiente principal; para reproduzir uma instalação, guarde também a saída de `uv pip freeze --python .trainer-venv`. O ambiente principal continua instalado por `uv sync --locked`.

### Checkpoint local

O modelo de inferência do Ollama (geralmente GGUF) não é suficiente para o treino. Coloque um checkpoint Hugging Face Instruct **confiável, não quantizado, com safetensors, arquivos de configuração e tokenizer** em `models/qwen/weights/` (Qwen2/Qwen3) ou `models/llama/weights/` (Llama). Arquivos diretamente na pasta, sem links ou código remoto. O diretório .cache de download é ignorado. Por exemplo, se você autorizar acesso externo, pode obter um checkpoint pequeno para teste inicial:

    uvx --from huggingface_hub hf download Qwen/Qwen2.5-1.5B-Instruct --include "*.safetensors" "*.json" "*.jinja" "*.txt" "*.model" --local-dir models/qwen/weights

Confirme origem e licença; mantenha checkpoint e arquivos privados fora do Git. Não há downloads automáticos durante treinamento. Referências: https://pytorch.org/get-started/previous-versions/ e https://huggingface.co/docs/bitsandbytes/main/installation .

### Treinar e avaliar

1. Abra `uv run --locked python main.py studio`, escolha uma skill especialista, adicione exemplos de treinamento e validação revisados e exporte o snapshot.
2. Verifique hardware e selecione checkpoint, snapshot e método. Comece com rank 8, 512 tokens, 1 época, acumulação 4 e taxa 0.0002. São valores iniciais, não otimizados. QLoRA usa NF4 e double quantization via bitsandbytes, FP16 em CUDA (não BF16 na Pascal); LoRA usa pesos congelados com FP16 CUDA ou FP32 CPU. O usuário precisa confirmar a operação.
3. O worker verifica a arquitetura (Llama/Qwen), formato do dataset, prefixo do chat template, limite de contexto sem truncamento, hashes dos arquivos-base e executa treino supervisionado com loss apenas nos tokens da resposta. Microbatch 1, acumulação configurável e AdamW apenas sobre parâmetros de adapter. Não garante que um modelo de 3B caiba em 11 GB; comece menor e não use outros processos intensivos em GPU durante o treino.
4. A perda de validação (média por exemplo) e a resposta determinística à primeira pergunta de validação são obtidas antes e depois. A interface exibe loss por etapa e comparação; resultados não provam precisão ou generalização. O treino pode ser cancelado e não possui retomada automática.
5. Após conclusão, a pasta `skills/<skill>/adapter/run-.../` contém adapter_config.json, adapter_model.safetensors e report.json com hashes SHA-256 dos arquivos-base/tokenizer, parâmetros, versões e comparação. O tokenizer e modelo-base não são copiados nem modificados. O adapter exige o checkpoint original compatível para ser utilizado. A v0.0.16 não carrega adapters automaticamente no orquestrador/Ollama e não os inclui em pacotes .arandu; a avaliação do worker é a primeira utilização, em memória, do adapter recém-treinado.

O treinamento executa em processo local separado e offline por configuração das bibliotecas (não é um sandbox de rede). Apenas um treinamento por projeto, com trava `data/trainer.lock`. Ao cancelar, os artefatos incompletos não são publicados; fechamento normal do Studio encerra o worker. Depois de uma interrupção abrupta, confirme no Gerenciador de Tarefas que não há processo do treinador ativo antes de remover manualmente a trava. Relatórios, staging, datasets e adapters ficam privados e em claro, fora de Git, Docker e pacotes. Não use dados pessoais ou sigilosos sem autorização, revisão e política de retenção.
