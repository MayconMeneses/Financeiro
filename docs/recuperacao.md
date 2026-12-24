# Cópias de segurança e recuperação

## O que você precisa guardar fora do computador

1. **O programa**: o arquivo `Financeiro-programa-AAAAMMDD.zip`. Sem ele, a cópia não tem como ser aberta. Troque-o só quando atualizar o sistema.
2. **Uma cópia recente**: arquivo `financeiro-real-AAAAMMDD-HHMMSS.fincopia`.
3. **A chave de recuperação**: 32 letras e números, mostrada em *Mais → Cópias de segurança → Mostrar a chave*.

O programa e a cópia podem ficar juntos, em um pendrive ou na nuvem. **Guarde a chave em outro lugar.** Sem ela, ninguém recupera os dados. Com a cópia e a chave, qualquer pessoa os vê.

Para gerar o arquivo do programa de novo, com o Git instalado:

```
git archive --format=zip -o Financeiro-programa.zip main
```

## Como as cópias são feitas

| Item | Funcionamento |
|---|---|
| Quando | Ao abrir o sistema e, com ele aberto, no máximo uma por hora. Só se algo mudou |
| Onde | `C:\FinanceiroDados\copias\real` |
| O que contém | Todo o banco, os comprovantes e as chaves para abri-los. Os acessos abertos não vão |
| Proteção | Cifra AES-256-GCM. Arquivo cortado, alterado ou com a chave errada é recusado |
| Quais ficam | As 3 mais novas, a última de cada um dos 14 dias e de cada um dos 6 meses mais recentes com cópia |
| Conferência | Toda cópia é relida depois de gravada. Uma vez por semana, a mais nova é restaurada em um banco à parte e comparada, tabela por tabela |
| Falhas | Aparecem em *Alertas* e na tela das cópias |

Para mudar os números de dias e meses, acrescente `FIN_COPIAS_DIAS=30` ou `FIN_COPIAS_MESES=12` em `C:\FinanceiroDados\segredos\real.env`.

## Levar as cópias para fora

Escolha uma das formas:

- **Baixar** pela tela *Cópias de segurança* e guardar em um pendrive ou na nuvem.
- **Segunda pasta automática**, por exemplo em um HD externo. As próximas cópias vão para os dois lugares:

```
.venv\Scripts\python scripts\copia.py destino real E:\Copias
```

Uma pasta no mesmo disco não protege contra a perda do computador.

## Voltar a uma cópia neste computador

1. Feche a janela do sistema.
2. Abra `restaurar.cmd`, na pasta do sistema.
3. Digite o nome da cópia, como aparece na lista. Na chave, tecle Enter para usar a deste computador.
4. Digite `RESTAURAR`.

A cópia é carregada em um banco novo e comparada com o original. Só depois ela entra no lugar do banco atual. Se algo falhar, nada muda. Os dados anteriores continuam guardados em outro banco. Quando não precisar mais deles:

```
.venv\Scripts\python scripts\copia.py descartar real
```

## Recuperar em um computador novo

1. Com internet, instale o Python 3.14 e o PostgreSQL 18.
2. Extraia o arquivo do programa em uma pasta, por exemplo `C:\Financeiro`.
3. Abra `instalar.cmd` e espere a mensagem "Pronto".
4. Abra `restaurar.cmd`. Quando ele pedir a cópia, arraste o arquivo `.fincopia` para a janela.
5. Informe a chave que você anotou e digite `RESTAURAR`.
6. Abra `iniciar.cmd` e entre com o e-mail e a senha que usava na data da cópia. Os códigos de recuperação daquela data também valem, e a chave anotada continua a mesma.

## Quanto se perde e quanto demora

| Situação | Perda máxima |
|---|---|
| Erro ou dano no banco, com o disco inteiro | O que mudou desde a última cópia: até cerca de 1 h 15 min de uso |
| Perda do disco ou do computador | Tudo o que mudou desde a última cópia levada para fora |

O sistema só copia enquanto está aberto. O que você fizer nos últimos minutos antes de fechar é copiado na próxima abertura.

A restauração de um banco pequeno levou 13 segundos no ensaio. O tempo total em um computador novo depende da instalação dos programas; a meta é de até 4 horas.

## Comandos

`.venv\Scripts\python scripts\copia.py AÇÃO real`, com uma destas ações: `agora`, `testar`, `listar`, `chave`, `destino`, `restaurar`, `descartar`.
