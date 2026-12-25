# Segurança

O que protege seus dados, o que não protege e o que fazer em um incidente.

## O que protege

| Camada | Proteção |
|---|---|
| Rede | Sistema e banco respondem só neste computador |
| Entrada | Senha de 12 caracteres ou mais, resumo Argon2id, limite de tentativas por conta e por endereço |
| Sessão | Expira com 30 minutos parada ou 12 horas. Trocar a senha encerra as outras |
| Páginas | Política de conteúdo sem código embutido, proteção CSRF, sem cache de páginas com dados |
| Registros | Toda consulta filtra pelo dono. Um registro de outra pessoa responde "não encontrado" |
| Contas separadas | O PostgreSQL confere o dono em cada tabela e recusa registros de outra conta, mesmo que uma consulta esqueça o filtro. Sem acesso aberto, nenhum registro aparece |
| Cadastro | Só com convite: uso único, 7 dias, guardado como resumo e com limite de tentativas |
| Banco | A aplicação usa um papel restrito, que não apaga o histórico financeiro nem a auditoria |
| Comprovantes | Tipo real conferido, até 10 MB, cifrados com AES-256-GCM |
| Cópias | Cifradas e conferidas; arquivo alterado é recusado |
| Pagamento | O cartão é digitado na página do Mercado Pago e nunca passa pelo sistema. Os avisos só valem com a assinatura conferida, e todo valor é consultado direto no Mercado Pago |
| Histórico | Entradas, falhas, alterações, exportações, cópias e exclusão ficam registradas |

O sistema nunca pede nem guarda senha de banco ou de cartão, CVV, PIN, token ou número completo de cartão.

## O que não protege

- **Quem entra no seu e-mail.** Com o link de nova senha ligado, essa pessoa consegue trocar a senha da conta. Proteja o e-mail com verificação em duas etapas.
- **Quem administra o servidor.** Essa pessoa alcança as chaves, o banco e as cópias de todas as contas. As telas não mostram os dados dos outros, mas o servidor permite.
- **Quem usa a sua conta do Windows.** Essa pessoa alcança as chaves e o banco. Use senha no Windows e bloqueie a tela.
- **O disco fora do computador.** Comprovantes e cópias são cifrados, mas o resto do banco não. Se o computador for levado, só a criptografia de disco do Windows protege. Confira em *Configurações → Privacidade e segurança → Criptografia do dispositivo*.
- **Vírus.** Os anexos não passam por antivírus dentro do sistema.
- **Arquivos exportados.** Relatórios e a exportação completa saem abertos. Guarde-os com cuidado.

## Segredos

Ficam em `C:\FinanceiroDados\segredos`, com acesso só do seu usuário do Windows. Não vão para o Git, para os registros nem para o navegador. A chave das cópias é a única que você precisa anotar.

## Dependências

As versões são fixas e conferidas por código de verificação. Para procurar falhas conhecidas, com as ferramentas de desenvolvimento instaladas:

```
.venv\Scripts\python -m pip install --require-hashes -r requisitos\dev.txt
.venv\Scripts\python -m pip_audit --require-hashes --disable-pip -r requisitos\dev.txt
```

Para atualizar as versões: `scripts\travar_dependencias.py` e depois `scripts\testar.py`. Só use a versão nova se todos os testes passarem.

**Em aberto:** `pillow` 13.0.0, CVE-2026-137940, sem correção publicada até dezembro de 2026. Ele vem junto com o gerador de PDF. O sistema não abre imagens com ele, e um teste impede que isso mude sem aviso.

## Em um incidente

1. Feche a janela do sistema. Se suspeitar de invasão, desconecte a internet.
2. Não apague nada. Copie `C:\FinanceiroDados\logs` para outro lugar.
3. Anote data, hora, o que aconteceu e o código da tela de erro, se houver.
4. Em *Segurança*, veja os acessos e a atividade recente. Encerre os que não reconhecer, troque a senha e gere novos códigos.
5. Se os dados foram alterados, volte a uma cópia anterior ao problema.
6. Se a chave de recuperação vazou, quem tiver uma cópia consegue abri-la. Apague as cópias que saíram do seu controle.
7. Se dados de bancos ou cartões estavam em arquivos exportados, avise a instituição pelos canais oficiais.

Registre o que aconteceu e o que mudou em um arquivo `docs/incidente-AAAA-MM-DD.md`.
