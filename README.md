# Financeiro

Sistema web de gestão financeira pessoal que responde a uma pergunta: **quanto dinheiro posso gastar sem comprometer minhas contas, faturas, reservas e objetivos?**

Feito em Python (Django 5.2 LTS) e PostgreSQL 18, com interface em português, responsiva e acessível.

## O que faz

- **Dinheiro livre:** desconta do saldo as contas a vencer, as faturas, o orçamento essencial e o que está reservado, e mostra cada parte do cálculo.
- **Cartões:** compras, parcelas, faturas, parcelamentos antigos e simulação de antecipação, sem contar a mesma despesa duas vezes.
- **Planejamento:** orçamento por categoria, previsão até o próximo recebimento e alerta em vermelho quando um limite é ultrapassado.
- **Dinheiro guardado:** reserva de emergência, objetivos, investimentos informados e destino das economias.
- **Família:** divisão de contas e reembolsos.
- **Relatórios:** 14 tipos, em PDF, Excel e CSV, e importação de extratos com prévia e detecção de duplicados.

## Telas

Todos os dados das imagens são fictícios.

![Tela inicial com o valor livre para gastar, os atalhos e os totais do mês](docs/imagens/inicio.png)

O que passa do limite aparece em vermelho, com o valor escrito:

![Gráficos de receitas e despesas por mês e de despesas por categoria, com Lazer R$ 65,00 acima do limite](docs/imagens/graficos.png)

| Orçamento | Cartões |
|---|---|
| ![Orçamento do mês por categoria](docs/imagens/orcamento.png) | ![Faturas abertas e fechadas de cada cartão](docs/imagens/cartoes.png) |
| **Planejamento** | **Dinheiro guardado** |
| ![Cálculo do dinheiro livre até o próximo recebimento](docs/imagens/planejamento.png) | ![Progresso da reserva de emergência e de um objetivo](docs/imagens/reservas.png) |

No celular:

<img src="docs/imagens/celular-inicio.png" width="270" alt="Tela inicial no celular"> <img src="docs/imagens/celular-orcamento.png" width="270" alt="Orçamento no celular">

## Segurança

- Cada pessoa tem a própria conta, criada por convite, e só entra com e-mail e senha. Nenhuma tela financeira abre sem isso.
- Senhas com Argon2id, limite de tentativas, sessões que expiram e códigos de recuperação de uso único. O link de nova senha por e-mail é opcional.
- Isolamento em duas camadas: toda consulta é filtrada pelo dono, e o PostgreSQL recusa registros de outra conta mesmo se um filtro faltar. Testes tentam acessar dados de outra pessoa em todas as rotas.
- Comprovantes e cópias de segurança cifrados com AES-256-GCM. As cópias são restauradas em teste toda semana.
- No Windows, responde só no próprio computador. Em servidor, exige HTTPS e um código para criar a primeira conta. Nunca pede senha de banco, CVV ou número completo de cartão.
- **Este repositório não contém dados, senhas nem chaves.** Eles são gerados na instalação e ficam fora da pasta do código.

Detalhes em [docs/seguranca.md](docs/seguranca.md).

## Usar

Dê dois cliques em `iniciar.cmd` e abra <http://localhost:8400>. A janela precisa ficar aberta.

| Ambiente | Comando | Endereço | Dados |
|---|---|---|---|
| Real | `iniciar.cmd` | `localhost:8400` | Seus dados |
| Demonstração | `iniciar.cmd demo` | `localhost:8401` | Fictícios |
| Desenvolvimento | `iniciar.cmd dev` | `localhost:8402` | Fictícios |

Cada ambiente tem banco, senhas e contas separados. Para usar no celular, veja [como colocar em um servidor](docs/administracao.md#colocar-em-um-servidor).

## Documentos

| Assunto | Onde |
|---|---|
| Como usar | *Ajuda*, dentro do sistema, ou <http://localhost:8400/ajuda/> |
| Instalar, atualizar, configurar e resolver problemas | [docs/administracao.md](docs/administracao.md) |
| Cópias de segurança e recuperação | [docs/recuperacao.md](docs/recuperacao.md) |
| Segurança e incidentes | [docs/seguranca.md](docs/seguranca.md) |
| Estrutura do banco | [docs/referencia-banco.md](docs/referencia-banco.md) |
| Rotas | [docs/referencia-rotas.md](docs/referencia-rotas.md) |
| Regras financeiras | [docs/regras-financeiras.md](docs/regras-financeiras.md) |

## Instalar

Instale Python 3.14 e PostgreSQL 18 e abra `instalar.cmd`. O mesmo arquivo atualiza uma instalação existente.

## Desenvolver

```
.venv\Scripts\python -m pip install --require-hashes -r requisitos\dev.txt
```

| Tarefa | Comando |
|---|---|
| Rodar os testes | `.venv\Scripts\python scripts\testar.py` (cerca de 9 minutos) |
| Verificar o código | `.venv\Scripts\python -m ruff check .` e `.venv\Scripts\python -m mypy` |
| Atualizar a referência do banco e das rotas | `.venv\Scripts\python scripts\documentar.py` |
| Criar uma migração | `$env:FIN_AMBIENTE = "dev"; .venv\Scripts\python manage.py makemigrations` |
| Atualizar dependências | `.venv\Scripts\python scripts\travar_dependencias.py` |

Regras do projeto: no máximo 300 linhas por arquivo Python, valores em centavos, cálculos só em `apps/dominio` e nos serviços, e todo erro corrigido ganha um teste.

## Onde ficam os dados

`C:\FinanceiroDados`, com acesso só do seu usuário do Windows: `banco`, `copias`, `segredos` e `logs`.
**Não apague essa pasta.** Com o sistema aberto, cópias cifradas são feitas sozinhas em `copias\real`. Para recuperá-las, veja [docs/recuperacao.md](docs/recuperacao.md). **Guarde o programa, uma cópia e a chave fora deste computador.**

## Organização

| Pasta | Conteúdo |
|---|---|
| `config` | Configuração por ambiente |
| `apps/nucleo` | Base das telas, cabeçalhos de segurança e isolamento por usuário |
| `apps/contas` | Cadastro, acesso, sessões e recuperação |
| `apps/auditoria` | Histórico de operações |
| `apps/dominio` | Cálculos puros: dinheiro, datas, situações, dinheiro livre |
| `apps/caixa` | Saldo inicial, metas e movimentos (só inclusão; correção por estorno) |
| `apps/receitas`, `apps/despesas` | Lançamentos, recebimentos, pagamentos e estornos |
| `apps/cartoes` | Cartões, faturas, compras, parcelamentos e antecipação |
| `apps/reservas` | Reserva de emergência, objetivos e valores reservados no saldo |
| `apps/investimentos` | Caixinhas e investimentos informados por você |
| `apps/sobras` | Economia de contas quitadas e o destino aprovado |
| `apps/orcamento` | Limite por categoria e remanejamento |
| `apps/planejamento` | Até o próximo recebimento, visão do mês e valor a guardar |
| `apps/familia` | Pessoas, divisão de contas e reembolsos |
| `apps/relatorios` | 14 relatórios, em PDF, Excel e CSV |
| `apps/importacao` | Leitura de CSV, Excel e PDF, com prévia e confirmação |
| `apps/alertas` | Avisos calculados na hora e suas preferências |
| `apps/graficos` | Desenho dos gráficos em SVG |
| `apps/recorrencias` | Contas que se repetem, geradas 60 dias à frente |
| `apps/comprovantes` | PDF, JPG e PNG cifrados no banco |
| `apps/copias` | Cópias de segurança cifradas, restauração e teste semanal |
| `apps/privacidade` | Exportação completa e exclusão da conta |
| `apps/categorias`, `apps/painel` | Categorias e resumo da tela inicial |
| `scripts` | Banco, servidor, cópias, atualização, testes e referência |
| `tests` | Testes automatizados |
| `docs` | Manuais, regras e referência |

## Licença

Copyright (c) 2026 Maycon Meneses. Todos os direitos reservados. O código está público para consulta, como portfólio: copiar, usar ou vender depende de autorização por escrito. Veja [LICENSE](LICENSE).
