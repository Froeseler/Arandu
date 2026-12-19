# Arandu

Ecossistema modular de inteligência artificial, local-first, com visão de rede descentralizada e especialização por skills. Versão inicial **0.0.2**.

## Executar
Python 3.11 ou superior, sem dependências externas para o núcleo.

    python main.py catalog
    python main.py ask "Olá, Arandu" --model demo
    python -m unittest discover -s tests -v

Para recriar somente a estrutura, sem alterar arquivos existentes: `python setup_structure.py`. Em uma pasta sem código, esse script cria arquivos vazios (não instala a implementação).

O modo demo testa o fluxo, não gera respostas com IA.

### IA local com Ollama
Com Ollama instalado e em execução localmente, baixe o modelo se ainda não o tiver:

    ollama pull qwen2.5:3b
    python main.py ask "O que é inteligência artificial?" --model qwen --skill general
    python main.py ask "Texto: RCP significa reanimação cardiopulmonar. Qual o significado de RCP?" --model qwen --skill documents

O catálogo inclui Llama (requer instalação de llama3.2:3b), Laya e BGE-M3. Os dois últimos ainda não têm integração funcional. Skills iniciais são instruções de prompt, não adapters treinados. Não há RAG ou leitura de PDF ainda.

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
Rede distribuída, adapters, treinamento, RAG, GUI e instalador são etapas futuras. Licença ainda não definida.

## Roteamento automático
O padrão de `ask` passou a ser `--model auto --skill auto` na v0.0.2.
O Arandu identifica a skill por palavras-chave declaradas no manifesto e consulta os modelos instalados pelo Ollama local. A preferência Qwen/Llama é configurável em `config/routing.toml`; não é um ranking de qualidade.

    python main.py plan "Analise a sigla do documento" --model demo
    python main.py plan "Analise a sigla do documento"
    python main.py ask "Explique inteligência artificial" --explain
    python main.py ask "Analise o texto" --model qwen --skill documents

O plano mostra somente identificadores e motivos, sem copiar a consulta. Não grava logs. Se não houver modelo compatível localmente, a execução automática falha explicitamente; nunca usa demo ou rede como substituto silencioso.
A seleção por palavras-chave é heurística, não classificação semântica. Use `--skill` para corrigir decisões. O modo documento não lê PDFs ou busca arquivos ainda.
`--stdin` permite ler uma consulta da entrada padrão em vez de passá-la como argumento, por exemplo com redirecionamento de arquivo local. Não elimina outros riscos de exposição do terminal ou do serviço Ollama.
