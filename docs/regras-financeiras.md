# Regras financeiras

Como o sistema calcula cada valor. Todos os exemplos são fictícios.

## Regras principais

### A. Dinheiro livre

> Dinheiro livre = saldo − contas atrasadas e a vencer até o próximo recebimento − faturas em aberto − orçamento essencial ainda não usado − reservas e objetivos

- As faturas incluem o que já foi comprado na fatura atual, mesmo que ela vença depois do próximo recebimento.
- Parcelas de faturas futuras aparecem separadas e entram nas projeções.
- Receita prevista e reembolso pendente nunca são somados.
- Sem data de recebimento prevista, o cálculo cobre os próximos 30 dias.
- No orçamento essencial, contas já lançadas, compras essenciais feitas no cartão e economias identificadas são abatidas, para nada ser descontado duas vezes.

Exemplo fictício:

| Item | Valor |
|---|---:|
| Saldo | R$ 2.800,00 |
| Contas até o próximo recebimento | − R$ 350,00 |
| Fatura fechada (R$ 300,00) e fatura atual (R$ 150,00) | − R$ 450,00 |
| Restante do orçamento de alimentação | − R$ 400,00 |
| Reserva (R$ 500,00) e objetivo (R$ 200,00) | − R$ 700,00 |
| **Dinheiro livre** | **R$ 900,00** |

### B. Pagamento menor que o previsto

Pagar R$ 120 de R$ 200 deve deixar R$ 80 pendentes, mas pagar R$ 175 de R$ 200 deve gerar R$ 25 de economia. O valor sozinho não diferencia os casos.

Por isso, quando o valor for menor, a tela pergunta **"Ainda falta pagar o restante"** ou **"A conta foi quitada por este valor"**. Só a segunda opção gera economia.

### C. Compra parcelada em orçamento e relatórios

Uma compra de R$ 1.200 em 12 vezes conta R$ 100 por mês no orçamento, a partir do mês da compra. O total de R$ 1.200 aparece como compromisso desde o primeiro dia.

### D. Forma de pagar a antecipação

- **Paga na hora:** o saldo cai ao confirmar.
- **Lançada na fatura atual:** o saldo só cai quando a fatura for paga.

Você escolhe ao confirmar. Parcelas em faturas já fechadas não podem ser antecipadas.

### E. Reserva virtual e dinheiro separado

- **Virtual:** o dinheiro continua no saldo, mas sai do dinheiro livre.
- **Separado de verdade** (caixinha ou investimento): sai do saldo e aparece no patrimônio.

Passar de virtual para separado faz as duas alterações juntas, para o valor não ser descontado duas vezes.

### F. Limite estourado

Aviso em vermelho:

- Fica vermelho, nos gráficos, no painel e nas listas, o que passar do limite: categoria acima do orçamento, contas maiores que o dinheiro disponível e dinheiro livre negativo.
- A cor vem sempre com texto, como "R$ 80,00 acima do limite", para não depender só dela. Vermelho não é usado para mais nada além de erro e atraso.

Ajuste do valor a guardar:

1. Quando as despesas passarem do que você pode gastar, o sistema reduz o valor **planejado para guardar no mês** em emergência e investimento.
2. O mínimo é uma **meta flexível** de R$ 50,00 no total, editável. Quando sobra, o valor a guardar sobe. Quando falta para as contas, ele pode cair até zero.
3. O sistema sempre mostra o **valor exato** a cortar ou adiar para voltar a sobrar e para atingir a meta.
4. O ajuste é automático, avisado na tela, registrado no histórico e pode ser desfeito.
5. **Dinheiro já guardado não é retirado sem a sua aprovação.**

Exemplo fictício: você planejava guardar R$ 300,00 e as despesas passaram R$ 180,00 do limite. O valor a guardar cai para R$ 120,00 e a falta é coberta. Se passassem R$ 400,00, ele cairia para zero, cobriria R$ 300,00 e o sistema mostraria que faltam R$ 100,00 para fechar as contas e R$ 150,00 para guardar a meta.

Metade da sobra é planejada para guardar, com percentual editável e meta mínima de R$ 50,00 quando couber. O resto continua livre. Gastar a parte livre não reduz o plano; ele só diminui quando a sobra não o cobre.

O que você guarda no mês cumpre o plano, então não é descontado de novo. Retirar de uma reserva antiga libera o dinheiro sem aumentar o plano.

## Demais regras

1. **Saldo inicial** tem data. Movimentos anteriores a ela, inclusive importados, ficam no histórico sem alterar o saldo.
2. **Compra no cartão** cria obrigação, sem mexer no saldo. Pagar a fatura reduz o saldo e a obrigação, sem criar despesa.
3. **Vencimento da fatura:** se o dia de vencimento for menor ou igual ao de fechamento, ele cai no mês seguinte. Exemplos: fechamento dia 24 e vencimento dia 1 caem em meses seguidos; fechamento dia 1 e vencimento dia 7, no mesmo mês.
4. **Compra no dia do fechamento** vai para a próxima fatura, com opção de mudar em cada compra.
5. **Dias 29, 30 e 31** viram o último dia nos meses mais curtos.
6. **Mudar o fechamento** do cartão só afeta faturas ainda abertas.
7. **Arredondamento:** a soma das parcelas é sempre igual ao total, e os centavos que sobram vão para a primeira. R$ 100,00 em 3 vezes: R$ 33,34, R$ 33,33 e R$ 33,33.
8. **Parcelamento antigo:** se parcela × quantidade não bater com o valor original, o sistema avisa e mantém o que você informou. Parcelas já pagas não movimentam o saldo.
9. **Fatura já em andamento:** aceita um valor inicial para compras não detalhadas.
10. **Fatura paga em parte:** o restante continua na fatura original. Juros só entram se você informar.
11. **Estorno após o pagamento** vira crédito na próxima fatura.
12. **Sobra** já está no saldo. Destiná-la é uma alocação, nunca uma soma, limitada ao dinheiro livre atual.
13. **Editar uma despesa cuja sobra já foi destinada** ajusta a sobra. Se ela ficar menor que o valor destinado, o sistema mostra a diferença e pede sua decisão.
14. **Família:** se você pagou, há um valor a receber. Se outra pessoa pagou, há um valor que você deve e seu saldo não muda. Relatórios de consumo contam só a sua parte.
15. **Desconto na antecipação** é redução de custo, não receita.
16. **"Atrasada"** é calculada pela data de Brasília, sem depender de rotina noturna.
17. **Fins de semana e feriados** não mudam o vencimento. O alerta avisa quando a data cair em um deles.
