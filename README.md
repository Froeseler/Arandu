# Arandu

**Uma plataforma modular de aprendizagem e estudo, integrada à inteligência artificial.**

O Arandu reúne ferramentas educacionais e recursos de IA para transformar materiais de estudo em conhecimento utilizável. A proposta é oferecer um ambiente no qual o estudante possa praticar habilidades, organizar seus próprios conteúdos, explorar documentos e esclarecer dúvidas com especialistas de IA.

A plataforma é local por padrão, com integração opcional e autorizada a modelos de IA externos.

## O que você pode fazer hoje

| Ferramenta | Finalidade | Integração com IA |
| --- | --- | --- |
| Digitação | Praticar digitação enquanto estuda textos de qualquer matéria, com velocidade, precisão e histórico. | Independente |
| Especialistas por assunto | Criar uma base de conhecimento a partir de PDFs, TXT e Markdown. | Opcional, para identificação do assunto |
| Chat documental | Fazer perguntas sobre o acervo e consultar os trechos que fundamentam as respostas. | Ollama local ou APIs autorizadas |
| Organização de documentos | Explorar capítulos, seções, fragmentos, referências e glossários. | Extração e indexação locais |
| Perguntas e respostas | Criar e revisar pares pergunta/resposta vinculados a fontes documentais. | Sugestões opcionais com Ollama |
| Curadoria de conhecimento | Revisar informações e exportar exemplos em JSONL para uso futuro. | Não treina modelos |

### Digitação e aprendizagem

No Arandu Studio, abra **Ferramentas → Digitação**. Cole ou cadastre um texto de uma disciplina, escolha entre prática por texto ou por tempo e acompanhe o desempenho. A ferramenta oferece:

- Textos personalizados, organizados por matéria.
- Palavras por minuto, precisão e progresso.
- Teclado de apoio e temas claro e escuro.
- Histórico de práticas e exportação CSV.

A digitação funciona sem IA ou internet. Os textos e resultados ficam no navegador e não são incorporados automaticamente à base de conhecimento.

### Estudo com inteligência artificial

1. Crie um especialista para o assunto que deseja estudar.
2. Importe seus documentos PDF, TXT ou Markdown.
3. Revise a identificação do assunto e indexe o material.
4. Converse com o especialista, consulte as fontes e organize perguntas e respostas.
5. Revise as informações antes de incorporá-las à curadoria.

O Arandu utiliza RAG (geração aumentada por recuperação) para selecionar trechos relevantes do acervo. As respostas passam por verificações e revisão automatizada, mas podem conter erros. Consulte os documentos originais, especialmente em temas técnicos ou de alto risco.

## Começar

Pré-requisitos: Python 3.11 ou superior e uv. Para usar a IA local, instale e configure o Ollama com um modelo compatível (Qwen ou Llama). O modelo de demonstração permite experimentar o fluxo sem inferência real.

### Primeira instalação

```bash
git clone https://github.com/Froeseler/Arandu.git
cd Arandu
uv sync --locked
uv run --locked python main.py studio --port 8765
```

### Atualizar uma instalação existente

Dentro da pasta do projeto, encerre o Studio e verifique se não há alterações locais conflitantes.

```bash
git switch main
git pull
uv sync --locked
uv run --locked python main.py studio --port 8765
```

Abra o endereço local exibido no terminal. A porta fixa permite conservar o histórico de digitação no mesmo endereço/origem do navegador. Encerre o Studio com Ctrl+C. Não exponha o servidor local por proxy ou túnel.

## Inteligência artificial

- **Local por padrão:** Ollama com Qwen ou Llama; BGE-M3 opcional para busca híbrida.
- **APIs opcionais:** OpenAI, Anthropic Claude e Google Gemini, mediante configuração de credenciais e autorização explícita por consulta documental; sem fallback automático para a nuvem.
- **Conhecimento contextual:** RAG, memória opt-in por especialista, referências, glossário e curadoria. Esses recursos não alteram os pesos de um modelo.
- **Treinamento próprio:** fora do fluxo ativo. O conhecimento existente é preservado como base para uma futura implementação interna, que ainda será construída.

As ferramentas educacionais não precisam depender da IA para funcionar. A integração deve ser usada quando acrescentar valor ao estudo.

## Organização do projeto

```text
Arandu/
├── main.py
├── core/                      # Motores compartilhados e orquestração
├── config/                    # Configuração global
├── models/                    # Manifestos e modelos locais
├── skills/
│   ├── interface/             # Arandu Studio
│   │   └── tools/typing/       # Ferramenta de digitação
│   ├── preprocessing/         # Extração, indexação e curadoria
│   └── <especialista>/         # Criado a partir de materiais de estudo
├── docs/                      # Documentação técnica
├── tests/                     # Testes automatizados
├── pyproject.toml
└── uv.lock
```

As Super Skills continuam sendo a base modular interna dos especialistas e do processamento de conhecimento. As ferramentas de aprendizagem são apresentadas no Studio como recursos utilizáveis pelo estudante.

## Direção do projeto

O foco do Arandu é ampliar gradualmente o conjunto de ferramentas de aprendizagem e estudo, integrando-as ao conhecimento e à IA quando fizer sentido.

Possíveis evoluções (planejamento, ainda não implementadas):

- Flashcards com repetição espaçada.
- Exercícios e simulados baseados nos materiais de estudo.
- Planejamento e acompanhamento de estudos.
- Práticas de memorização e revisão ativa, incluindo comandos Git e programação.
- Integração das ferramentas educacionais às bases de conhecimento.
- Mecanismo interno próprio de treinamento de modelos, a ser construído futuramente.

## Privacidade e confiabilidade

O armazenamento e o processamento são locais por padrão. Nas consultas explicitamente autorizadas a serviços externos, partes do conteúdo, a pergunta e o histórico podem ser enviados ao provedor escolhido; não utilize documentos sigilosos nessas consultas. O funcionamento local não equivale a isolamento de sistema operacional. Os documentos, pesos, chaves, dados de estudo e exemplos privados não devem ser enviados ao Git.

## Documentação e desenvolvimento

- [Guia técnico e operacional](docs/GUIA_TECNICO.md) — configuração, importação, OCR, RAG, especialistas, APIs, migração e comandos.
- [Arquitetura](docs/ARCHITECTURE.md) — módulos, contratos e organização.
- [Segurança](docs/SECURITY.md) — limites e proteção dos dados.
- [Referência histórica de treinamento](docs/TRAINING_REFERENCE.md) — subsídios para desenvolvimento futuro.

Para executar os testes:

```bash
uv run --locked python -m unittest discover -s tests -v
```
