# Arquitetura
CLI -> Orchestrator -> catálogo local -> política obrigatória -> backend -> resposta.
A skill fornece instruções, não executáveis. Modelos têm manifestos separados dos pesos.
Contratos TOML versão 1: modelos exigem id, name, kind e backend; skills exigem id, title e permissions (lista vazia na v0.0.1), além de SKILL.md. Backend.generate recebe nome, instruções e prompt e retorna texto. Laya e BGE-M3 estão no catálogo, mas não integrados.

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
