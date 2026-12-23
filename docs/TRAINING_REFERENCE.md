# Treinamento de modelos — referência histórica (inativo)

O treinamento LoRA/QLoRA deixou de fazer parte do catálogo, do Studio e da API local nesta reorganização. A incorporação interna será projetada futuramente. Esta documentação não disponibiliza um treinador.

## Informações preservadas

- Conhecimento, fragmentos, glossário e pares de pergunta/resposta com proveniência, fingerprint e revisão humana.
- SQLite de curadoria em `skills/<id>/state/training.sqlite3`, incluindo a distinção entre `train` (conhecimento revisado) e `validation` (excluído da recuperação). Nenhuma migração destrutiva de banco.
- Snapshots JSONL no diretório privado `skills/<id>/dataset/`, exportáveis pela Curadoria. Pesos-base e adapters já existentes continuam intocados e não são carregados automaticamente.
- Código anterior, requisitos, contratos, documentação e testes disponíveis no commit histórico [7402734b174b048f4cbbc0c316cc6b9b5cd630c9](https://github.com/Froeseler/Arandu/tree/7402734b174b048f4cbbc0c316cc6b9b5cd630c9/skills/training).

## Princípios para futura implementação

Separar pesos-base de adapters; usar checkpoints locais confiáveis e verificar a arquitetura. LoRA mantém a base congelada; QLoRA usa quantização NF4 em CUDA. Manter isolamento de treino/validação, revisão de exemplos, controle de origem e avaliação antes/depois. Um mecanismo futuro precisa de política explícita de segurança, cancelamento, limites de recursos, logs locais e validação no hardware real. Não usar os documentos privados como dados de treinamento automaticamente.

## Atualização

Encerre o Studio e qualquer treino da versão anterior antes de atualizar. A área de Curadoria permanece operacional para preparar informações, mas não há worker ativo nem endpoints de treino. Arquivos e ambientes locais legados não são removidos.
