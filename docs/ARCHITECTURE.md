# Arquitetura
CLI -> Orchestrator -> catálogo local -> política obrigatória -> backend -> resposta.
A skill fornece instruções, não executáveis. Modelos têm manifestos separados dos pesos.
Contratos TOML versão 1: modelos exigem id, name, kind e backend; skills exigem id, title e permissions (lista vazia na v0.0.1), além de SKILL.md. Backend.generate recebe nome, instruções e prompt e retorna texto. Laya permanece sem integração; BGE-M3 tem integração semântica desde v0.0.3.

## Evolução
1. Núcleo local e testes.
2. RAG com citações, extração de siglas, integração validada de Laya, LoRA/QLoRA.
3. Interface em skills/interfaces; isolamento de execução e permissões granulares.
4. Descoberta P2P inspirada em Kad: DHT para metadados e provedores, não para prompts privados; preferir obter e executar artefatos localmente. Validar assinaturas, hashes, reputação e compatibilidade. A rede precisa de bootstrap e proteção contra Sybil.
5. Computação distribuída opt-in; dados sensíveis ficam locais por padrão. TEE/MPC/FHE são linhas de pesquisa, não garantias de privacidade.
6. Medição e migração seletiva C/C++.
Docker Compose organiza serviços de um único host; não é um orquestrador multi-host.

## Roteamento local v0.0.2
`core/routing.py` seleciona skills por correspondência de palavras/frases normalizadas (sem acentos, com limites de palavra). Empates ou ausência de correspondência usam general; skills com permissões são inelegíveis para seleção automática. Um manifesto de skill pode declarar `keywords` opcional, mantendo schema v1.
A ordem de modelos vem de config/routing.toml. O runtime consulta GET /api/tags no loopback e cruza os nomes com o catálogo local; modelos não generativos, pendentes, demo e indicadores conhecidos de nuvem ficam fora da seleção automática. Ver https://docs.ollama.com/api/tags.
RoutePlan é imutável e não contém prompt. O método execute reaplica autorização. Falhas locais interrompem o fluxo, sem busca remota. Futuramente um provedor de descoberta poderá oferecer metadados autorizados de skills antes de qualquer decisão de computação remota.


## Roteamento semântico v0.0.3
Manifestos de skills podem declarar description (até 4096 caracteres) para classificação, separada de SKILL.md e das palavras-chave. O schema permanece 1.
Se uma consulta real não tiver correspondência inequívoca de palavras-chave, o orquestrador verifica a presença do BGE-M3 no catálogo instalado e usa POST /api/embed no loopback para criar vetores em lote (consulta + até 64 perfis elegíveis). Ver https://docs.ollama.com/api/embed. Perfis de skills privilegiadas são excluídos. A similaridade de cosseno usa um limiar e margem configuráveis; general participa da comparação e empates/incertezas/falhas retornam a general. Os valores iniciais ainda não foram calibrados com o modelo real.
Não há armazenamento vetorial ou cache persistente; a decisão não contém texto da consulta. A classificação manual e demo não acionam embeddings. Uma correspondência inequívoca por palavras-chave evita custo adicional.


## RAG lexical v0.0.4
Fluxo explícito rag index / rag search / rag ask. core/knowledge.py fragmenta TXT/Markdown UTF-8 por linhas e limite de caracteres, grava índice FTS5 por skill sob data/index e faz busca lexical parametrizada com BM25. core/rag.py recupera fontes antes da geração, inclui consulta e trechos em JSON como dados e verifica a existência de IDs de referências na resposta. A saída cita arquivo relativo e faixa de linhas, não páginas. Os dados são explicitamente fornecidos a uma skill escolhida; não consulta outras bibliotecas, arquivos externos ou rede P2P.
O módulo não é um plugin executável, não há embeddings de documentos ainda; BGE-M3 continua usado para roteamento. A futura busca híbrida poderá combinar recuperação lexical, vetorial e reranking em uma interface substituível.


## Atualização automática v0.0.5
A consulta verifica um snapshot em memória de caminhos relativos e SHA-256 dos conteúdos UTF-8, limitado aos arquivos elegíveis. A assinatura determinística fica em index_meta no mesmo banco SQLite (schema 2). Índices v1 são reconstruídos automaticamente. O índice atual é reutilizado quando a assinatura coincide; caso contrário, reconstrução integral em arquivo temporário, troca atômica e nenhuma consulta ao índice antigo se a reconstrução falhar. rag index força reconstrução; rag status inspeciona sem alterar o índice. Não há daemon nem monitor contínuo, cache de metadados ou atualização parcial. Alterações feitas durante a verificação podem ser detectadas somente na próxima consulta; o sistema não oferece semântica transacional para alterações concorrentes de arquivos.


## PDF textual v0.0.6
core/pdf_reader.py usa pypdf opcional e produz páginas físicas numeradas e texto extraído. O snapshot guarda bytes de PDFs e SHA-256 sem extrair novamente enquanto o índice está atualizado. Na reconstrução, cada página é fragmentada independentemente, armazenando page e linhas extraídas no índice FTS5 schema 3. index_meta guarda pdf_summary (páginas totais e páginas sem texto por arquivo). Esquemas anteriores são reconstruídos; consulta avisa se o acervo contém páginas sem texto, não executa OCR. Contrato de Passage recebe page opcional, sem alterar parâmetros anteriores. A extração tem limites de arquivos, páginas, conteúdo e texto; não é isolada em processo.


## Ambiente v0.0.7
uv é o gerenciador padrão no host. pyproject.toml declara pypdf como dependência padrão, mantendo extra pdf vazio para compatibilidade com instruções anteriores. uv.lock é gerado pelo uv e versionado. O módulo PDF continua carregando pypdf sob demanda, permitindo execução apenas TXT/Markdown fora do ambiente padrão. Docker permanece demonstração sem dependências e sem rede.


## Terminologia v0.0.8
core/terminology.py reconhece padrões explícitos em uma linha (marcadores verbais, separadores e parênteses) com alinhamento heurístico de letras para padrões ambíguos; não usa LLM. core/knowledge.py grava tabela terminology no SQLite schema 4 durante a mesma reconstrução atômica do acervo, com fonte, página, linhas e trecho. Normalização agrupa variantes de caixa/espaços/acentos, consulta agrupa significados por sigla na biblioteca selecionada.
rag glossary retorna dados locais sem LLM. core/rag.py identifica intenções diretas de definição e responde deterministicamente, sinalizando conflito ou ausência. Para RAG geral, inclui glossário de siglas maiúsculas solicitadas no contexto JSON e associa IDs de fontes. Limites e heurísticas são conservadores; não são verificação semântica. OCR, definições em várias linhas, alias e desambiguação contextual avançada ainda não implementados.

## Contexto e OCR v0.0.9
core/contextual.py compara cobertura lexical da pergunta atual (peso 3) e histórico entre índices de skills autorizadas, sem comparar BM25 de bancos distintos. Relevância auxiliar considera a mesma fonte; empate retorna ambiguidade. core/rag.py usa evidência contextual para conflitos de siglas quando há pelo menos dois termos distintos de suporte e liderança única. O histórico de rag chat é limitado a quatro perguntas de até 2048 caracteres, não inclui respostas geradas e não é persistido. Apenas a base selecionada fornece fontes ao LLM.
core/ocr.py lê config/ocr.toml; OCR opcional renderiza páginas sem texto via PDFium e envia PNG em memória ao Tesseract local via subprocesso sem shell. SQLite schema 5 registra método de extração nas passagens/definições e diagnóstico de páginas OCR. A configuração participa do hash do índice; mudanças no binário ou nos dados de idioma requerem rag index explícito. Não há análise de layout avançada, busca vetorial dos documentos ou OCR de regiões em páginas mistas.

## Recuperação híbrida v0.0.10
core/hybrid.py é uma camada opcional sobre o RAG lexical: rag embed cria um SQLite vetorial separado por skill com vetores float32 normalizados, posições dos fragmentos e metadados de versão, dimensão, fingerprint do snapshot textual (inclui conteúdo efetivamente extraído) e digest do modelo local. A construção é em lotes de 16, com substituição atômica após checagem de acervo e modelo. A consulta verifica a compatibilidade e calcula similaridade de cosseno por varredura linear; não usa serviço vetorial externo. Combinação por RRF (k=20); limiar de admissão semântica 0.50 sobre pergunta atual, ponderação contextual 80/20 e margem de roteamento 0.05 são heurísticas não calibradas. Roteamento lexical inequívoco permanece prioritário, com fallback semântico apenas se inconclusivo. Índices inexistentes ou obsoletos não são reutilizados, nem reconstruídos automaticamente pelo chat; busca lexical com diagnóstico é fallback. Siglas diretas permanecem no glossário. O processamento de PDFs e OCR permanece separado. A cache é explícita e não armazena vetores de perguntas; não há garantias de concorrência transacional entre arquivos e modelo.

## Skills autocontidas e memória v0.0.11
core/skill_storage.py localiza o manifesto por id e concentra knowledge/, index/, memory/, config/ e resources/ na pasta da skill. O catálogo encerra descoberta dentro de um manifesto de skill, impedindo que documentos ou recursos internos sejam interpretados como novos manifestos. O acervo legado é usado somente enquanto a pasta knowledge local estiver ausente; migração explícita copia sem substituir nem apagar o legado, e os índices são reconstruídos. OCR específico da skill substitui configuração global. Os motores e os modelos-base continuam comuns; resources é um diretório auxiliar não executável. core/memory.py implementa armazenamento SQLite separado por skill, opt-in, operações de consulta/inclusão/edição/exclusão e desligamento. Recuperação lexical de notas e preferências limitada a três registros; memória não é fonte documental nem participa do roteamento ou definição direta de siglas. A opção chat --remember grava só perguntas da skill explicitamente escolhida. Os dados persistidos ficam fora de Git e do contexto Docker; a política obrigatória continua no core.

## Pacotes portáteis v0.0.12
core/skill_package.py define ZIP .arandu formato 1, com package.json contendo ID, versão semântica tripla e lista de SHA-256/tamanho por arquivo. O exportador trabalha com lista permitida de arquivos (manifesto, instruções, exemplo OCR e, mediante opção explícita, acervo TXT/MD/PDF), sem memória ou estado derivado. O importador lê com limites de tamanho, verifica inventário, nomes portáveis, colisões, permissões vazias e tipos ZIP; não usa extractall nem executa código. Instalação local mediante --trust em skills/installed/<id>, preparada em diretório temporário, recusa IDs existentes e cria knowledge/ mesmo vazio para não herdar acervo legado. skill create inicializa uma skill declarativa própria. Marcador local .disabled exclui a skill de load_skills; desinstalação de skills gerenciadas arquiva a pasta inteira em data/retired_skills. Skills internas e fallback general são preservados. Não há atualização automática, descoberta em rede, testes próprios executáveis do pacote ou carregamento de adapters.

## Layout compacto v0.0.13
Skills internas em skills/documents e skills/general; instâncias locais continuam em skills/installed/<id> e categorias customizadas não são removidas. Dois diretórios de dados principais: knowledge/ e state/ (SQLite separados para glossário/índice, vetores e memória). Configuração OCR na raiz da skill, recursos opcionais. core/skill_storage.py centraliza compatibilidade com caminhos antigos, inclusive dados órfãos em skills/specialists após pull. skill compact copia dados quando destino inexistente, usa backup SQLite de memória, não copia índices e cria marcador .compact para desativar fallback legado. O estado de desativação das skills internas é preservado. Sem transação global nem migração concorrente; dados originais não são removidos. O formato ZIP .arandu 1 mantém nome histórico do exemplo OCR para interoperabilidade, convertendo-o ao instalar.


## Identidade local e pacotes assinados v0.0.14

`core/identity.py` usa a biblioteca cryptography para Ed25519, sem criar uma nova árvore de módulos. Chave privada criptografada PKCS#8 PEM em data/identity.pem e registro SQLite local de confiança e revogação em data/publishers.sqlite3. O formato 2 acrescenta signer (algoritmo, chave pública raw em base64 e fingerprint SHA-256) e signature (base64) ao metadata JSON do formato 1. A assinatura cobre o prefixo de domínio Arandu skill package v2 seguido de byte NUL e JSON canônico ASCII compacto e ordenado, sem o campo signature; o inventário SHA-256 vincula todos os arquivos permitidos. O hash do ZIP inteiro continua opcional à parte. Formato 1 segue interoperável. O importador valida a assinatura, exige confiança explícita na chave e rejeita chaves revogadas; --require-signed impede a aceitação do formato 1. A confiança é local, não uma PKI ou identidade pessoal verificada. Os pacotes permanecem declarativos e o layout de cada skill não muda. Não existe propagação de revogação, validação contínua das skills instaladas ou descoberta P2P.


## Studio visual v0.0.15

A skill interna `studio` reúne manifesto, instruções de assistência à criação e ativos estáticos HTML/CSS/JS. `core/studio.py` é o adaptador web confiável: servidor de loopback com porta dinâmica, lista fixa de arquivos estáticos, API JSON de operações explícitas e serialização de ações no processo. Nenhum JS recebido em pacotes é servido. `manual_only` é um campo booleano opcional do manifesto de skill (default false), excluído da classificação automática lexical, semântica e RAG contextual/híbrida. O fallback general não pode ser manual_only. Pacotes com esse campo requerem importador atualizado.

Criação reutiliza core/skill_package.create; edição de SKILL.md somente em skills locais não importadas, com substituição atômica; acervo usa os caminhos e limites existentes; índice e laboratório reutilizam knowledge, rag, orchestrator e memory. A sugestão de instruções faz uma consulta explícita ao Studio e ao modelo local, sem gravar automaticamente. O SQLite `state/training.sqlite3` guarda exemplos revisados e conjuntos manuais, com unicidade de pergunta normalizada. A exportação em `dataset/snapshot-.../{train,validation}.jsonl` gera registros messages (system/user/assistant) e não substitui snapshots anteriores. A preparação não implica qualidade do dataset, compatibilidade com tokenizer ou execução de treinamento. Integração PEFT/QLoRA e métricas são etapas futuras. O dashboard mostra apenas contagem de skills e modelos catalogados, não métricas de hardware ou rede.
