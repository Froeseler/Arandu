# Segurança e privacidade
A v0.0.2 não implementa P2P, download de skills, execução de ferramentas, criptografia de armazenamento, anonimização ou sandbox de plugins. Não constitui uma solução de segurança para produção.
O backend Ollama usa somente 127.0.0.2:11434, sem proxy HTTP e sem redirecionamentos. Isso não garante que um serviço local modificado não encaminhe dados. Use uma instalação local confiável com modelos baixados localmente, evitando modelos de nuvem. Não envie dados sensíveis antes de avaliar o ambiente. A CLI recebe a pergunta como argumento: ela pode aparecer no histórico do terminal e na lista de processos.
Docker Compose demonstra execução sem rede e sem privilégios adicionais, mas não é uma VM e não protege do host. Nesse modo Ollama do host não fica acessível; use apenas demo/catalog.
Nunca use documentos reais como fixtures. Antes de compartilhar um adapter, avalie risco de memorização de dados. A pasta shared não significa autorização automática para publicar. Evite colocar qualquer informação privada em arquivos rastreados, mesmo com .gitignore.

O plano de roteamento contém somente IDs e códigos de decisão e não é persistido. A descoberta automática envia GET /api/tags sem conteúdo da pergunta. A filtragem de indicadores de nuvem não é prova de execução física local: configure Ollama confiável sem recursos de nuvem. O núcleo não inicia conexões P2P. `--stdin` reduz a exposição do prompt como argumento, mas não torna a entrada ou resposta confidencial por si só.


Na v0.0.3, o roteamento semântico envia a consulta e descrições declarativas de skills ao serviço de embeddings Ollama no loopback, sem proxy/redirecionamento; os vetores só são mantidos em memória pelo Arandu e não compõem o plano. Isso não comprova que um serviço Ollama modificado ou configurado para nuvem não encaminhe dados. Desative semantic.enabled em config/routing.toml ou escolha uma skill explícita para não usar embeddings. Limiares de similaridade não são controles de segurança. A política de permissões continua obrigatória.


O acervo e o índice v0.0.4 residem sob data/ e não são rastreados por padrão. A indexação exige solicitação explícita e ignora links simbólicos; não é uma sandbox contra alterações concorrentes maliciosas no sistema de arquivos. SQLite contém fragmentos de documentos em texto claro, sem criptografia. As respostas, consultas e trechos podem aparecer no terminal e no serviço Ollama. O RAG não executa ferramentas nem segue links dos documentos; o prompt instrui o LLM a tratar as fontes como dados não confiáveis, mas não garante proteção contra prompt injection. Referências verificadas sintaticamente não comprovam veracidade ou suporte factual. Na v0.0.5, a próxima consulta atualiza o índice automaticamente após excluir ou modificar fontes. Se houver necessidade de remoção imediata, execute rag index; isso não garante eliminação forense.


A atualização sob demanda percorre somente a biblioteca explicitamente selecionada e ignora links simbólicos. A impressão digital e os fragmentos ficam no mesmo índice local, sem envio desses dados ao GitHub. A verificação de hash não autentica a origem dos documentos. Uma falha de atualização interrompe a busca em vez de reutilizar dados antigos.


PDFs textuais v0.0.6 são extraídos localmente por pypdf, sem abrir links ou executar ações do PDF. O parser roda no mesmo processo e os limites após descompressão não garantem proteção contra consumo excessivo de memória, falhas de bibliotecas ou PDFs maliciosos. Aceite apenas documentos locais confiáveis enquanto o isolamento dedicado não estiver implementado. PDFs criptografados são rejeitados; páginas sem texto são sinalizadas e não submetidas a OCR. PDFs e textos extraídos ficam sob data/; a mesma política de armazenamento em claro e verificação de referências se aplica.


O glossário v0.0.8 é criado dentro do índice local e contém trechos de documentos em texto claro, com as mesmas restrições de data/. Termos e definições são dados não confiáveis; extração por padrões não autentica a definição nem garante precisão. Perguntas diretas reconhecidas usam apenas definições encontradas, sem LLM; conflitos não são resolvidos por suposição. Para outras perguntas, o glossário é enviado ao Ollama local como dados no contexto RAG. Não é controle de segurança contra prompt injection.
