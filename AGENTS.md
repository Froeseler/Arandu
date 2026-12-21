# Instruções de desenvolvimento
- Arandu é local por padrão; API externa opcional somente para RAG com especialista explícito e autorização por pergunta. Não envie dados ou consultas a serviços externos sem autorização explícita.
- Estrutura plana: skills/interface, skills/preprocessing e skills/training são módulos internos confiáveis; novas Super Skills ficam diretamente em skills/<id> e são declarativas. Nunca execute código descoberto em recursos ou especialistas.
- Política obrigatória em core/security.py. Mantenha os motores reutilizáveis no core e as funções específicas dentro da Super Skill responsável.
- Não comite pesos, adapters privados, chaves, documentos, datasets, logs ou Super Skills pessoais. Não reintroduza compartilhamento, assinatura de pacotes, Docker ou gerador de estrutura.
- Mantenha pesos-base separados de adapters; valide compatibilidade antes de carregar.
- Python primeiro; C++ somente após medição. Preserve contratos de manifesto e backend; alterações incompatíveis exigem versionamento.
- Leia docs/ARCHITECTURE.md antes de alterar. Crie branches por responsabilidade. Rode uv sync --locked e uv run --locked python -m unittest discover -s tests -v.
- Utilize uv e versione uv.lock. Testes usam dados sintéticos. Não afirme funções futuras implementadas.
