# Instruções de desenvolvimento
- Arandu é local-first. Não envie dados/consultas pela rede externa sem autorização explícita.
- O núcleo é independente das skills. Segurança obrigatória em core/security.py; skills de segurança apenas complementam a política.
- Skills são declarativas nesta versão; não execute código baixado nem monte o socket Docker.
- Não comite pesos, adapters privados, chaves, documentos, datasets ou logs.
- Mantenha os pesos-base separados dos adapters. Valide compatibilidade de arquitetura, versão e tokenizer antes de carregar LoRA.
- Preserve os contratos de manifesto e de backend. Alterações incompatíveis exigem versionamento.
- Python primeiro; C++ somente após medição do gargalo. Treinamento pode permanecer em Python.
- Antes de cada mudança, leia docs/ARCHITECTURE.md. Rode python -m unittest discover -s tests -v.
- Crie branches por responsabilidade. Não afirme que funções futuras estão implementadas. Testes usam dados sintéticos.
