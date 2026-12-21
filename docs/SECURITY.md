# Segurança

Arandu executa localmente por padrão. A política obrigatória permanece em core/security.py; skills com privilégios são recusadas. Nenhum código de especialista criado pelo usuário é carregado automaticamente. Somente módulos internos fixos da interface, do pré-processamento e do treinamento são executados. Ollama usa loopback, sem proxy, sem redirecionamento e sem modelos explicitamente identificados como remotos.

O servidor HTTP usa 127.0.0.1, valida Host, Origin e token de sessão, serve arquivos estáticos permitidos e aplica CSP. Não é um servidor multiusuário: não publique a porta nem exponha por túnel. A proteção não abrange processos maliciosos locais.

Documentos, memória SQLite, índices, exemplos, estado de treino, adapters e relatórios ficam isolados por diretório, em claro e ignorados pelo Git. Não há anonimização automática, criptografia de dados em repouso ou isolamento de SO. Não use dados pessoais/sigilosos sem autorização e revisão. PDF/OCR não são executados em sandbox.

O worker usa checkpoints locais confiáveis safetensors, trust_remote_code=False e local_files_only, flags offline e telemetria HF desabilitada. O supervisor limita parâmetros e exige confirmação; cancelar não promove saída incompleta. As flags offline não substituem firewall. Hashes antes/depois identificam o checkpoint e tokenizer; o carregamento automático do adapter não existe. Arquivos e snapshots anteriores podem conter dados sensíveis.

A migração de layout requer backup, treino e Studio encerrados; não sobrescreve destinos nem mescla bases automaticamente. Arquivos antigos mantidos em data/legacy_skills e demais diretórios privados devem ser revisados localmente antes de restaurar ou descartar.

Docling opcional usa um ambiente virtual exclusivo e artefatos locais baixados explicitamente pelo operador; serviços remotos, plugins externos e telemetria HF desabilitados, sem isolamento de rede do SO. A conversão em lotes usa arquivo temporário privado, removido no encerramento normal. Sugestões documentais exibem o trecho e exigem aprovação explícita; o servidor revalida índice e definição antes da inclusão. Proveniência pode conter dados pessoais; revisar antes do treino.

Respostas documentais naturais usam fontes selecionadas, checagem local de números e expansões detectáveis e revisão em outra chamada local do mesmo modelo. Não constituem verificação independente nem proteção infalível contra alucinação ou prompt injection. Dados e referências devem ser conferidos.

APIs OpenAI, Anthropic e Gemini são opcionais, com HTTPS para endpoints fixos, sem proxy ou redirecionamento. A chave vem apenas do ambiente. Somente chat RAG com especialista explícito e consentimento por pergunta pode chamar APIs. Pergunta, histórico, trechos e glossário podem sair da máquina, inclusive dados pessoais presentes nesses textos. A revisão pode envolver nova chamada. Não envie material sigiloso; não há anonimização, garantia de retenção zero ou fallback remoto automático. Descoberta por CLI local expõe metadados de especialistas ativos, e consultas podem devolver trechos; execute apenas com agentes locais confiáveis.

Pares pergunta/resposta e referências bibliográficas são locais, privados e sujeitos a revisão humana. A geração de pares usa somente Ollama local; referências e respostas revisadas não são enviadas a provedores externos como metadados ou dataset. A seleção de pares próximos ajuda a recuperar o texto original; não equivale a prova semântica.

A recuperação adicional respeita a mesma autorização por pergunta para APIs externas; somente pergunta, histórico, trechos sanitizados e glossário seguem para essas chamadas. Consultas sugeridas pela IA são termos de busca local, não comandos. Rascunhos rejeitados e fontes não confirmadas não são publicados como respostas. A revisão não é prova independente da correção.
