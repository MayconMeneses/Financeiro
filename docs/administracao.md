# Manual de administração

Para usar o sistema no dia a dia, abra **Ajuda**, dentro dele. Este manual trata de instalar, atualizar, configurar e resolver problemas.

## Instalar

1. Instale o **Python 3.14** e o **PostgreSQL 18**, para Windows, dos sites oficiais. No PostgreSQL, a pasta padrão evita configuração extra.
2. Copie a pasta do sistema para o computador.
3. Com internet, abra `instalar.cmd` e espere a mensagem "Pronto".
4. Abra `iniciar.cmd` e acesse <http://localhost:8400>.

O `instalar.cmd` cria um banco só do sistema em `C:\FinanceiroDados`, na porta 5434, com senhas aleatórias. Outros bancos do computador não são tocados. Se já houver dados seus em outro computador, siga [recuperacao.md](recuperacao.md) antes de criar uma conta.

## Atualizar

1. Feche a janela do sistema.
2. Guarde a pasta atual com outro nome, por exemplo `Financeiro-anterior`.
3. Coloque a versão nova no lugar.
4. Abra `instalar.cmd`.

Antes de mexer no banco, ele faz uma cópia de segurança e testa a restauração. Se algo falhar, a atualização para e os dados continuam como estavam.

**Voltar à versão anterior:** feche o sistema, traga de volta a pasta antiga e abra o `restaurar.cmd` dela, escolhendo a cópia feita na atualização. O que foi lançado depois dessa cópia fica no banco guardado, fora do uso.

## Ambientes

| Ambiente | Abrir | Endereço | Dados |
|---|---|---|---|
| Real | `iniciar.cmd` | `localhost:8400` | Seus dados |
| Demonstração | `iniciar.cmd demo` | `localhost:8401` | Fictícios |
| Desenvolvimento | `iniciar.cmd dev` | `localhost:8402` | Fictícios |

Cada um tem banco, senhas e contas próprios. Para preparar os dois últimos: `instalar.cmd demo` e `instalar.cmd dev`.

## Contas

A primeira conta criada administra o sistema: convida pessoas e cuida das cópias de segurança. As outras são contas comuns, e esse papel nunca passa sozinho para elas.

**Convidar alguém:** *Mais → Contas e convites*. Envie o endereço e o código mostrados. O código aparece uma vez, vale por 7 dias e cria uma única conta.

**Bloquear alguém:** na mesma tela. A pessoa sai na hora e não entra mais, mas nada é apagado. *Reativar* devolve o acesso com a mesma senha.

Quem administra não vê os lançamentos das outras contas nas telas. Mas tem acesso ao servidor e às cópias, que guardam os dados de todos. Por isso:

- Com mais de uma conta, a chave de recuperação só aparece no terminal: `scripts/copia.py chave real`.
- Restaurar uma cópia volta **todas** as contas àquele momento.
- Enquanto houver outras contas, a de quem administra não pode ser excluída.

Cada conta guarda até 200 MB de comprovantes.

Com o e-mail configurado, *Esqueci a senha* envia um link que vale 30 minutos. Sem ele, e se a senha e os códigos de recuperação se perderem, rode no PowerShell, na pasta do sistema:

```
$env:FIN_AMBIENTE = "real"; .venv\Scripts\python manage.py redefinir_senha SEU_EMAIL
```

## Configuração

Os arquivos ficam em `C:\FinanceiroDados\segredos`: `real.env` para o sistema e `real.dono.env` para migrações e cópias. Feche o sistema antes de editar.

| Item | Para que serve | Padrão |
|---|---|---|
| `FIN_COPIAS_DIAS` | Dias com uma cópia guardada | 14 |
| `FIN_COPIAS_MESES` | Meses com uma cópia guardada | 6 |
| `FIN_COPIAS_DESTINO` | Segunda pasta das cópias. Use `copia.py destino real PASTA` | nenhuma |
| `FIN_HTTPS` | `1` liga as proteções de conexão segura. Só com hospedagem | 0 |
| `FIN_ENDERECOS` | Endereços aceitos, separados por vírgula | `localhost,127.0.0.1` |
| `FIN_CODIGO_INSTALACAO` | Código pedido para criar a primeira conta. Obrigatório com `FIN_HTTPS=1` | nenhum |
| `FIN_EMAIL_SERVIDOR`, `FIN_EMAIL_PORTA`, `FIN_EMAIL_USUARIO`, `FIN_EMAIL_SENHA`, `FIN_EMAIL_REMETENTE` | Serviço SMTP que envia o link de nova senha. Sem eles, só os códigos de recuperação funcionam | desligado, porta 465 |
| `FIN_MP_TOKEN`, `FIN_MP_SEGREDO` | Chave de acesso e segredo dos avisos do Mercado Pago. Com as duas, o sistema passa a cobrar das contas que não administram | cobrança desligada |

**Não altere** `FIN_CHAVE_SECRETA`, `FIN_CHAVE_COMPROVANTES` e `FIN_CHAVE_COPIAS`: comprovantes e cópias deixariam de abrir.

Duas opções são variáveis do Windows, e não linhas do arquivo: `FIN_PG_BIN`, se o PostgreSQL estiver em outra pasta, e `FIN_DADOS`, para usar outra pasta de dados.

## Cobrança

Desligada por padrão. Com `FIN_MP_TOKEN` e `FIN_MP_SEGREDO` preenchidos:

- cada conta que não administra o sistema ganha 7 dias de teste, contados do primeiro uso com a cobrança ligada. Isso inclui as contas antigas;
- o plano mensal é uma assinatura no cartão. O anual é um pagamento único, por Pix ou cartão;
- vencido o prazo, há 7 dias de tolerância. Depois, a conta só abre as telas de assinatura, segurança e dados. Nada é apagado;
- excluir ou bloquear uma conta cancela a assinatura mensal dela.

Preços e prazos ficam em `apps/assinaturas/planos.py`, e também aparecem nos termos, na ajuda e na criação de conta.

No painel do Mercado Pago, em *Webhooks*, use o endereço do sistema seguido de `/assinatura/aviso/` e marque *Pagamentos* e *Planos e assinaturas*. O segredo mostrado ali é o `FIN_MP_SEGREDO`. Um aviso perdido não prejudica ninguém: o sistema confere os pagamentos a cada hora.

## Comandos

Todos na pasta do sistema.

| Tarefa | Comando |
|---|---|
| Copiar agora | `.venv\Scripts\python scripts\copia.py agora real` |
| Testar a restauração | `.venv\Scripts\python scripts\copia.py testar real` |
| Voltar a uma cópia | `restaurar.cmd` |
| Iniciar, parar ou consultar o banco | `.venv\Scripts\python scripts\banco.py iniciar` (ou `parar`, `estado`) |

## Acompanhar

| Onde | O que mostra |
|---|---|
| *Alertas*, no sistema | Cópia que falhou ou atrasou, contas e limites |
| *Segurança*, no sistema | Acessos abertos e atividade recente |
| `C:\FinanceiroDados\logs\aplicacao-real.log` | Erros do sistema, com o código mostrado na tela de erro. Sem senhas nem valores |
| `C:\FinanceiroDados\logs\copias.log` | Falhas da rotina de cópias |
| `C:\FinanceiroDados\logs\postgres.log` | Banco de dados |

Uma vez por mês, leve uma cópia nova para fora do computador. A cada três meses, confira as dependências, como explica [seguranca.md](seguranca.md).

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| "O sistema está fechado" no navegador | Abra o `iniciar.cmd` e espere aparecer o endereço |
| A janela abre e fecha com erro de banco | Rode `banco.py estado` e veja o fim de `postgres.log` |
| "Configuração ausente" | Abra `instalar.cmd` |
| "O sistema está aberto", ao atualizar | Feche a outra janela do sistema |
| Tela de erro com um código | Procure o código em `aplicacao-real.log` |
| Dados errados ou sumidos | Não lance mais nada. Veja [recuperacao.md](recuperacao.md) |

## Colocar em um servidor

No Windows, o sistema só responde no próprio computador, e a porta 8400 não deve ser aberta no roteador. Para usar no celular ou fora de casa, use o `Dockerfile` em um servidor Linux, atrás de um servidor web com HTTPS.

| Variável do contêiner | Valor |
|---|---|
| `FIN_HTTPS` | `1` |
| `FIN_ENDERECOS` | O domínio, como `exemplo.com` |
| `FIN_PREFIXO` | O caminho, se o domínio for dividido com outros sites, como `/financas`. Vazio para usar a raiz |
| `FIN_CODIGO_INSTALACAO` | Um código longo e aleatório, pedido só para criar a primeira conta |

- Guarde `/dados` em um volume. Ali ficam o banco, as chaves e as cópias.
- Publique a porta 8400 só em `127.0.0.1`. O servidor web precisa enviar `X-Forwarded-For` e `X-Forwarded-Proto` e manter o caminho no endereço.
- Construa a imagem com `--build-arg VERSAO=<commit>`. Quando a versão muda, o contêiner copia os dados, testa a cópia e atualiza o banco antes de abrir.
- Para atualizar sozinho, o servidor pode consultar o repositório e trocar a imagem. Pare o contêiner e guarde o volume antes da troca. Se a versão nova cair ou não ficar saudável, devolva o volume e a imagem anteriores.
- Em domínio dividido, o HSTS fica por conta do servidor web. Um subdomínio próprio isola melhor o sistema dos outros sites.
- As cópias ficam no mesmo servidor. Baixe uma de vez em quando.
