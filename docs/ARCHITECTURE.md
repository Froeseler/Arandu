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
