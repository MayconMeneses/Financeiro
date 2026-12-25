# Estrutura do banco

Gerado por `scripts/documentar.py`. Não edite: rode o comando de novo.

- **Valores:** sempre inteiros, em centavos. Nunca números com vírgula flutuante.
- **Dono:** toda tabela de dados pessoais leva a `usuario`, direta ou indiretamente.
- **Papéis:** o dono cria e altera tabelas, só durante `migrar`. A aplicação usa um papel sem poder de criar, alterar ou excluir tabelas.
- **Exclusão de conta:** feita pela função `excluir_conta`, que pertence ao dono do banco. É o único caminho para apagar tabelas de histórico.
- **Migrações:** ficam em `apps/*/migrations`, numeradas, e são aplicadas por `manage.py migrar`.
- **Do próprio Django:** `django_migrations`, `django_content_type`, `auth_permission`, `auth_group` e ligações. Não têm dados financeiros.

## ajuste_fatura

Valores da fatura que não são uma compra: juros, créditos, não detalhados.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `fatura_id` | bigint, → `fatura` |
| `tipo` | varchar(15) |
| `valor` | bigint |
| `descricao` | varchar(120) |
| `compra_id` | bigint, → `compra_cartao`, opcional |
| `antecipacao_id` | bigint, → `antecipacao`, único, opcional |
| `data` | date |
| `removido_em` | timestamp with time zone, opcional |

Restrições e índices: `ajuste_sinal_coerente`.

## ajuste_guardar

Histórico do plano. Só inclusão.

**A aplicação só pode incluir e ler.**

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `plano_id` | bigint, → `plano_guardar` |
| `anterior` | bigint |
| `novo` | bigint |
| `sobra` | bigint |
| `motivo` | varchar(15) |
| `criado_em` | timestamp with time zone |

## alocacao

Dinheiro que continua no saldo, mas deixa de ser livre. Só inclusão.

**A aplicação só pode incluir e ler.**

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `cofre_id` | bigint, → `cofre` |
| `valor` | bigint |
| `data` | date |
| `motivo` | varchar(120) |
| `criada_em` | timestamp with time zone |

Restrições e índices: `alocacao_nao_zero`.

## antecipacao

Só existe depois que o usuário confirma que antecipou no aplicativo do banco.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `compra_id` | bigint, → `compra_cartao` |
| `numeros` | jsonb |
| `nominal` | bigint |
| `valor` | bigint |
| `consultado_em` | date |
| `data` | date |
| `movimento_id` | bigint, → `movimento_caixa`, único, opcional |
| `desfeita_em` | timestamp with time zone, opcional |
| `criada_em` | timestamp with time zone |

Restrições e índices: `antecipacao_positiva`.

## assinatura

Prazo de uso da conta e a assinatura mensal no Mercado Pago. Nenhum dado de cartão.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `referencia` | varchar(60), único |
| `teste_ate` | date |
| `pago_ate` | date, opcional |
| `mensal_numero` | varchar(64) |
| `mensal_situacao` | varchar(12) |
| `autorizada_em` | date, opcional |
| `pedido_em` | timestamp with time zone, opcional |
| `conferida_em` | timestamp with time zone, opcional |

Restrições e índices: `uma_assinatura_por_conta`.

## auditoria_evento

Registro de auditoria. O papel da aplicação não pode alterar nem apagar.

**A aplicação só pode incluir e ler.**

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `momento` | timestamp with time zone |
| `usuario_id` | bigint, → `usuario`, opcional |
| `operacao` | varchar(60) |
| `objeto_tipo` | varchar(60) |
| `objeto_id` | varchar(40) |
| `antes` | jsonb, opcional |
| `depois` | jsonb, opcional |
| `endereco_ip` | inet, opcional |
| `requisicao` | varchar(12) |

Restrições e índices: `auditoria_e_usuario_c2a561_idx`.

## cartao

Nunca guarda o número do cartão.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `nome` | varchar(60) |
| `instituicao` | varchar(60) |
| `bandeira` | varchar(30) |
| `limite` | bigint, opcional |
| `limite_disponivel` | bigint, opcional |
| `dia_fechamento` | smallint |
| `dia_vencimento` | smallint |
| `arquivado` | boolean |
| `observacoes` | text |

Restrições e índices: `cartao_dias_validos`, `cartao_sem_repeticao`.

## categoria

Categorias e subcategorias, com a marca de essencial.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `nome` | varchar(60) |
| `natureza` | varchar(10) |
| `pai_id` | bigint, → `categoria`, opcional |
| `essencial` | boolean |
| `arquivada` | boolean |

Restrições e índices: `categoria_sem_repeticao`.

## chave_operacao

Impede gravar duas vezes o mesmo formulário.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `chave` | uuid |
| `criada_em` | timestamp with time zone |

Restrições e índices: `operacao_unica`.

## codigo_recuperacao

Códigos de uso único para voltar a entrar. Só o resumo é guardado.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `codigo_hash` | varchar(64) |
| `usado_em` | timestamp with time zone, opcional |

Restrições e índices: `codigo_unico`.

## cofre

Uma finalidade para o dinheiro guardado: a reserva, um objetivo ou despesas futuras.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `tipo` | varchar(10) |
| `nome` | varchar(60) |
| `meta` | bigint, opcional |
| `etapa` | smallint |
| `prazo` | date, opcional |
| `prioridade` | smallint |
| `categoria_id` | bigint, → `categoria`, opcional |
| `observacoes` | text |
| `arquivado_em` | timestamp with time zone, opcional |
| `criado_em` | timestamp with time zone |

Restrições e índices: `cofre_etapa`, `cofre_meta`, `cofre_nome_unico`, `cofre_unico_por_tipo`.

## compra_cartao

Obrigação criada na data da compra. Não altera o saldo.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `cartao_id` | bigint, → `cartao` |
| `descricao` | varchar(120) |
| `estabelecimento` | varchar(80) |
| `categoria_id` | bigint, → `categoria` |
| `responsabilidade` | varchar(10) |
| `data` | date, opcional |
| `valor_total` | bigint |
| `parcelas_total` | smallint |
| `pagas_antes` | smallint |
| `existente` | boolean |
| `custo_informado` | varchar(80) |
| `valor_financiado` | bigint, opcional |
| `condicoes` | varchar(200) |
| `cotacao_valor` | bigint, opcional |
| `cotacao_data` | date, opcional |
| `observacoes` | text |
| `recorrencia_id` | bigint, → `recorrencia`, opcional |
| `ocorrencia` | date, opcional |
| `cancelada_em` | timestamp with time zone, opcional |
| `criada_em` | timestamp with time zone |

Restrições e índices: `compra_cart_usuario_f1024c_idx`, `compra_coerente`, `compra_ocorrencia_unica`.

## comprovante

Dados de listagem. O arquivo fica em ComprovanteConteudo e só é lido ao abrir.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `despesa_id` | bigint, → `despesa`, opcional |
| `pagamento_id` | bigint, → `pagamento_despesa`, opcional |
| `receita_id` | bigint, → `receita`, opcional |
| `recebimento_id` | bigint, → `recebimento`, opcional |
| `compra_id` | bigint, → `compra_cartao`, opcional |
| `pagamento_fatura_id` | bigint, → `pagamento_fatura`, opcional |
| `antecipacao_id` | bigint, → `antecipacao`, opcional |
| `reembolso_id` | bigint, → `reembolso`, opcional |
| `nome` | varchar(120) |
| `tipo` | varchar(20) |
| `tamanho` | integer |
| `resumo` | varchar(64) |
| `enviado_em` | timestamp with time zone |

Restrições e índices: `comprovante_alvo`, `comprovante_usuario_b5a515_idx`.

## comprovante_conteudo

O arquivo do comprovante, cifrado.

| Coluna | Tipo |
|---|---|
| `usuario_id` | bigint, → `usuario` |
| `comprovante_id` | bigint, → `comprovante`, único |
| `cifrado` | bytea |

## configuracao

Saldo inicial, renda de referência e metas de cada pessoa.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `saldo_inicial` | bigint |
| `data_inicial` | date |
| `renda_referencia` | bigint |
| `meta_guardar` | bigint |
| `percentual_guardar` | smallint |

Restrições e índices: `configuracao_nao_negativa`, `configuracao_percentual`, `configuracao_unica`.

## convite

Permite criar uma conta. Consultado antes de existir acesso: por isso não tem dono.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `codigo_hash` | varchar(64), único |
| `para` | varchar(80) |
| `criado_em` | timestamp with time zone |
| `expira_em` | timestamp with time zone |
| `usado_em` | timestamp with time zone, opcional |

## despesa

Conta a pagar. Não altera o saldo.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `descricao` | varchar(120) |
| `categoria_id` | bigint, → `categoria` |
| `tipo` | varchar(10) |
| `previsto` | bigint |
| `vencimento` | date |
| `forma` | varchar(20) |
| `responsabilidade` | varchar(10) |
| `observacoes` | text |
| `recorrencia_id` | bigint, → `recorrencia`, opcional |
| `ocorrencia` | date, opcional |
| `quitada` | boolean |
| `cancelada_em` | timestamp with time zone, opcional |
| `criada_em` | timestamp with time zone |

Restrições e índices: `despesa_usuario_8ad5bb_idx`, `despesa_valor_positivo`, `ocorrencia_unica`.

## destinacao_sobra

O destino aprovado para a economia de uma despesa. A economia em si é calculada.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `despesa_id` | bigint, → `despesa` |
| `valor` | bigint |
| `alocacao_id` | bigint, → `alocacao`, único, opcional |
| `evento_id` | bigint, → `evento_investimento`, único, opcional |
| `data` | date |
| `desfeita_em` | timestamp with time zone, opcional |
| `criada_em` | timestamp with time zone |

Restrições e índices: `destinacao_positiva`, `destinacao_um_destino`, `destinacao_unica`.

## divisao_despesa

A parte de outra pessoa em uma conta. Se quem pagou foi a pessoa, a despesa ligada vale só a parte do usuário: é o que ele deve.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `pessoa_id` | bigint, → `pessoa` |
| `despesa_id` | bigint, → `despesa`, opcional |
| `compra_id` | bigint, → `compra_cartao`, opcional |
| `quem_pagou` | varchar(10) |
| `valor` | bigint |
| `criada_em` | timestamp with time zone |

Restrições e índices: `divisao_alvo`, `divisao_compra_unica`, `divisao_despesa_unica`, `divisao_valor`.

## evento_investimento

O saldo do investimento é a soma dos eventos válidos.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `investimento_id` | bigint, → `investimento` |
| `tipo` | varchar(12) |
| `valor` | bigint |
| `data` | date |
| `motivo` | varchar(120) |
| `movimento_id` | bigint, → `movimento_caixa`, único, opcional |
| `alocacao_id` | bigint, → `alocacao`, único, opcional |
| `estornado` | boolean |
| `criado_em` | timestamp with time zone |

Restrições e índices: `evento_investimento_coerente`.

## fatura

Uma por cartão e mês de fechamento. Valores e situação são sempre calculados.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `cartao_id` | bigint, → `cartao` |
| `competencia` | date |
| `fechamento` | date |
| `vencimento` | date |

Restrições e índices: `fatura_datas_coerentes`, `fatura_unica`.

## investimento

Dinheiro separado de verdade, fora do saldo. Tudo é informado pelo usuário.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `nome` | varchar(60) |
| `instituicao` | varchar(60) |
| `tipo` | varchar(15) |
| `liquidez` | varchar(12) |
| `cofre_id` | bigint, → `cofre`, opcional |
| `observacoes` | text |
| `encerrado_em` | timestamp with time zone, opcional |
| `criado_em` | timestamp with time zone |

## ligacao_central

Cliente cadastrado no painel central. Existe antes da conta: por isso não tem dono. Nenhuma tela lê esta tabela. O que o cliente vê fica em SituacaoCentral, com isolamento.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `cliente` | bigint, único |
| `nome` | varchar(80) |
| `email` | varchar(254) |
| `chave_cifrada` | bytea |
| `ativacao_hash` | varchar(64), único, opcional |
| `ativacao_ate` | timestamp with time zone, opcional |
| `conta_id` | bigint, → `usuario`, único, opcional |

## limite_tentativa

Contador por conta ou endereço. A chave é um HMAC, não o e-mail ou IP.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `chave` | varchar(64), único |
| `falhas` | integer |
| `ultima_falha` | timestamp with time zone |
| `bloqueado_ate` | timestamp with time zone, opcional |

## linha_importacao

Linhas lidas do arquivo, aguardando a confirmação.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `lote_id` | bigint, → `lote_importacao` |
| `numero` | integer |
| `celulas` | jsonb |
| `data` | date, opcional |
| `valor` | bigint, opcional |
| `descricao` | varchar(120) |
| `forma` | varchar(20) |
| `categoria_id` | bigint, → `categoria`, opcional |
| `destino` | varchar(10) |
| `alvo` | bigint, opcional |
| `impressao` | varchar(64) |
| `repetida` | varchar(200) |
| `aviso` | varchar(200) |
| `erro` | varchar(200) |
| `rota` | varchar(40) |
| `registro` | bigint, opcional |

Restrições e índices: `linha_impor_usuario_5a48d9_idx`, `linha_registro_coerente`, `linha_unica_no_lote`.

## lote_importacao

Área de espera. O arquivo original não é guardado, só o resumo dele.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `nome` | varchar(120) |
| `formato` | varchar(5) |
| `resumo` | varchar(64) |
| `cartao_id` | bigint, → `cartao`, opcional |
| `estado` | varchar(10) |
| `aviso` | varchar(300) |
| `mapa` | jsonb |
| `criado_em` | timestamp with time zone |
| `importado_em` | timestamp with time zone, opcional |

Restrições e índices: `lote_import_usuario_640471_idx`.

## movimento_caixa

Única fonte do saldo. O banco só permite incluir: correção é feita por estorno.

**A aplicação só pode incluir e ler.**

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `data` | date |
| `valor` | bigint |
| `tipo` | varchar(20) |
| `forma` | varchar(20) |
| `descricao` | varchar(120) |
| `estorna_id` | bigint, → `movimento_caixa`, único, opcional |
| `criado_em` | timestamp with time zone |

Restrições e índices: `movimento_c_usuario_0d0a5c_idx`, `movimento_sinal_coerente`.

## orcamento_versao

Só inclusão: mudar o orçamento cria uma versão, e as anteriores ficam no histórico.

**A aplicação só pode incluir e ler.**

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `categoria_id` | bigint, → `categoria` |
| `mes` | date |
| `valor` | bigint, opcional |
| `so_este_mes` | boolean |
| `criada_em` | timestamp with time zone |

Restrições e índices: `orcamento_mes_dia_1`, `orcamento_nao_negativo`, `orcamento_v_usuario_33b9ac_idx`.

## pagamento_assinatura

Pagamento da assinatura do sistema, como informado pelo Mercado Pago.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `numero` | varchar(64), único |
| `plano` | varchar(6) |
| `valor` | bigint |
| `situacao` | varchar(20) |
| `aprovado_em` | timestamp with time zone |

Restrições e índices: `pagamento_assinatura_positivo`.

## pagamento_despesa

O que foi pago de verdade.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `despesa_id` | bigint, → `despesa` |
| `movimento_id` | bigint, → `movimento_caixa`, único |
| `valor` | bigint |
| `data` | date |
| `estornado` | boolean |

Restrições e índices: `pagamento_positivo`.

## pagamento_fatura

Liquida a obrigação. Não cria despesa.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `fatura_id` | bigint, → `fatura` |
| `movimento_id` | bigint, → `movimento_caixa`, único |
| `valor` | bigint |
| `data` | date |
| `estornado` | boolean |

Restrições e índices: `pagamento_fatura_positivo`.

## parcela

Parte de uma compra em uma fatura.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `compra_id` | bigint, → `compra_cartao` |
| `fatura_id` | bigint, → `fatura` |
| `numero` | smallint |
| `valor` | bigint |
| `antecipacao_id` | bigint, → `antecipacao`, opcional |

Restrições e índices: `parcela_positiva`, `parcela_unica`.

## pedido_central

Pedidos já recebidos. O mesmo pedido assinado não vale duas vezes.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `numero` | varchar(32), único |
| `recebido_em` | timestamp with time zone |

## pessoa

Só um nome ou apelido. Não tem acesso ao sistema.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `nome` | varchar(60) |
| `arquivada` | boolean |

Restrições e índices: `pessoa_sem_repeticao`.

## plano_guardar

Valor planejado para guardar no mês. Não movimenta dinheiro.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `mes` | date |
| `valor` | bigint |
| `automatico` | boolean |

Restrições e índices: `plano_nao_negativo`, `plano_unico`.

## preferencia_alertas

Os alertas são calculados na hora. Só as escolhas ficam gravadas.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `desligados` | jsonb |
| `antecedencia` | smallint |
| `percentual_orcamento` | smallint |
| `percentual_renda` | smallint |

Restrições e índices: `preferencia_alertas_coerente`, `preferencia_alertas_unica`.

## recebimento

O que entrou de verdade.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `receita_id` | bigint, → `receita` |
| `movimento_id` | bigint, → `movimento_caixa`, único |
| `valor` | bigint |
| `data` | date |
| `estornado` | boolean |

Restrições e índices: `recebimento_positivo`.

## receita

O que se espera receber. Não altera o saldo.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `descricao` | varchar(120) |
| `origem` | varchar(80) |
| `categoria_id` | bigint, → `categoria` |
| `previsto` | bigint |
| `data_prevista` | date |
| `extraordinaria` | boolean |
| `observacoes` | text |
| `encerrada` | boolean |
| `cancelada_em` | timestamp with time zone, opcional |
| `criada_em` | timestamp with time zone |

Restrições e índices: `receita_usuario_bf3d28_idx`, `receita_valor_positivo`.

## recorrencia

Regra que cria contas e compras que se repetem.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `descricao` | varchar(120) |
| `categoria_id` | bigint, → `categoria` |
| `tipo` | varchar(10) |
| `valor` | bigint |
| `valor_estimado` | boolean |
| `forma` | varchar(20) |
| `cartao_id` | bigint, → `cartao`, opcional |
| `responsabilidade` | varchar(10) |
| `frequencia` | varchar(15) |
| `intervalo_dias` | smallint, opcional |
| `primeira` | date |
| `termina_em` | date, opcional |
| `gerado_ate` | date, opcional |
| `encerrada_em` | timestamp with time zone, opcional |

Restrições e índices: `recorrencia_forma_ou_cartao`, `recorrencia_intervalo`, `recorrencia_positiva`.

## reembolso

Entra no saldo e reduz o valor a receber. Nunca é receita.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `divisao_id` | bigint, → `divisao_despesa` |
| `movimento_id` | bigint, → `movimento_caixa`, único |
| `valor` | bigint |
| `data` | date |
| `estornado` | boolean |

Restrições e índices: `reembolso_positivo`.

## sessao

Guarda só o hash da chave: quem ler o banco não consegue usar a sessão.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `chave_hash` | varchar(64), único |
| `usuario_id` | bigint, → `usuario`, opcional |
| `dados` | text |
| `navegador` | varchar(60) |
| `criada_em` | timestamp with time zone |
| `ultima_atividade` | timestamp with time zone |
| `expira_em` | timestamp with time zone |

## situacao_central

Último resumo do plano recebido do painel central. É ele que decide o bloqueio.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `usuario_id` | bigint, → `usuario` |
| `situacao` | varchar(40) |
| `bloqueada` | boolean |
| `centavos` | integer |
| `plano` | varchar(40) |
| `vence_em` | timestamp with time zone |
| `tolerancia_ate` | timestamp with time zone, opcional |
| `renova` | boolean |
| `recebida_em` | timestamp with time zone |

Restrições e índices: `situacao_central_unica`.

## usuario

Quem entra no sistema. A senha fica só como resumo Argon2id.

| Coluna | Tipo |
|---|---|
| `id` | bigint, único |
| `password` | varchar(128) |
| `last_login` | timestamp with time zone, opcional |
| `email` | varchar(254), único |
| `nome` | varchar(80) |
| `is_active` | boolean |
| `administrador` | boolean |
| `criado_em` | timestamp with time zone |
