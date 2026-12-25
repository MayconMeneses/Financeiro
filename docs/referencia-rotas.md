# Rotas

Gerado por `scripts/documentar.py`. Não edite: rode o comando de novo.

O sistema não tem API pública. São páginas e formulários para o navegador, com sessão.

- **Entrada:** formulários comuns (`application/x-www-form-urlencoded` ou `multipart`).
- **Resposta:** HTML. As exceções são `/saude/`, `/despesas/sugestao/` e o manifesto, em JSON, e os arquivos baixados.
- **Login:** sem ele, a rota leva a `/conta/entrar/`.
- **CSRF:** todo `POST` sem o código do formulário recebe 403.
- **Dono:** um registro de outra pessoa responde 404, como se não existisse.
- **Erros:** dados inválidos devolvem o formulário com a mensagem no campo, sem gravar. Quando a tela pede a senha, a resposta é 422; com tentativas demais, 429.
- **Repetição:** reenviar o mesmo formulário financeiro não grava duas vezes.

| Endereço | Método | Acesso | Nome |
|---|---|---|---|
| `/` | GET | Com login | `nucleo:inicio` |
| `/privacidade/` | GET | Livre | `nucleo:privacidade` |
| `/termos/` | GET | Livre | `nucleo:termos` |
| `/ajuda/` | GET | Livre | `nucleo:ajuda` |
| `/manifesto.webmanifest` | GET | Livre | `nucleo:manifesto` |
| `/servico.js` | GET | Livre | `nucleo:servico` |
| `/sistema-fechado/` | GET | Livre | `nucleo:sem_conexao` |
| `/saude/` | GET | Livre | `nucleo:saude` |
| `/readyz` | GET | Livre | `nucleo:pronto` |
| `/version` | GET | Livre | `nucleo:versao` |
| `/robots.txt` | GET | Livre | `nucleo:robots` |
| `/conta/cadastrar/` | GET, POST | Livre | `contas:cadastrar` |
| `/conta/entrar/` | GET, POST | Livre | `contas:entrar` |
| `/conta/recuperar/` | GET, POST | Livre | `contas:recuperar` |
| `/conta/recuperar/email/` | GET, POST | Livre | `contas:pedir_link` |
| `/conta/recuperar/<int:pk>/<slug:token>/` | GET, POST | Livre | `contas:nova_senha` |
| `/conta/sair/` | POST | Com login | `contas:sair` |
| `/conta/convites/` | GET, POST | Com login | `contas:convites` |
| `/conta/convites/<int:pk>/cancelar/` | POST | Com login | `contas:cancelar_convite` |
| `/conta/contas/<int:pk>/bloquear/` | POST | Com login | `contas:bloquear` |
| `/conta/contas/<int:pk>/reativar/` | POST | Com login | `contas:reativar` |
| `/conta/seguranca/` | GET | Com login | `contas:seguranca` |
| `/conta/seguranca/senha/` | POST | Com login | `contas:trocar_senha` |
| `/conta/seguranca/codigos/` | POST | Com login | `contas:gerar_codigos` |
| `/conta/seguranca/acessos/<int:pk>/encerrar/` | POST | Com login | `contas:encerrar_acesso` |
| `/saldo/` | GET, POST | Com login | `caixa:configurar` |
| `/categorias/` | GET, POST | Com login | `categorias:lista` |
| `/categorias/<int:pk>/` | GET, POST | Com login | `categorias:editar` |
| `/receitas/` | GET | Com login | `receitas:lista` |
| `/receitas/nova/` | GET, POST | Com login | `receitas:nova` |
| `/receitas/<int:pk>/` | GET | Com login | `receitas:detalhe` |
| `/receitas/<int:pk>/editar/` | GET, POST | Com login | `receitas:editar` |
| `/receitas/<int:pk>/receber/` | GET, POST | Com login | `receitas:receber` |
| `/receitas/<int:pk>/cancelar/` | GET, POST | Com login | `receitas:cancelar` |
| `/receitas/<int:pk>/excluir/` | GET, POST | Com login | `receitas:excluir` |
| `/receitas/recebimentos/<int:pk>/estornar/` | GET, POST | Com login | `receitas:estornar` |
| `/despesas/` | GET | Com login | `despesas:lista` |
| `/despesas/nova/` | GET, POST | Com login | `despesas:nova` |
| `/despesas/sugestao/` | GET | Com login | `despesas:sugestao` |
| `/despesas/<int:pk>/` | GET | Com login | `despesas:detalhe` |
| `/despesas/<int:pk>/editar/` | GET, POST | Com login | `despesas:editar` |
| `/despesas/<int:pk>/pagar/` | GET, POST | Com login | `despesas:pagar` |
| `/despesas/<int:pk>/cancelar/` | GET, POST | Com login | `despesas:cancelar` |
| `/despesas/<int:pk>/excluir/` | GET, POST | Com login | `despesas:excluir` |
| `/despesas/pagamentos/<int:pk>/estornar/` | GET, POST | Com login | `despesas:estornar` |
| `/cartoes/` | GET | Com login | `cartoes:lista` |
| `/cartoes/iniciais/` | POST | Com login | `cartoes:iniciais` |
| `/cartoes/novo/` | GET, POST | Com login | `cartoes:cartao_novo` |
| `/cartoes/<int:pk>/` | GET | Com login | `cartoes:cartao` |
| `/cartoes/<int:pk>/editar/` | GET, POST | Com login | `cartoes:cartao_editar` |
| `/cartoes/faturas/<int:pk>/` | GET | Com login | `cartoes:fatura` |
| `/cartoes/faturas/<int:pk>/pagar/` | GET, POST | Com login | `cartoes:fatura_pagar` |
| `/cartoes/faturas/<int:pk>/incluir/` | GET, POST | Com login | `cartoes:fatura_ajustar` |
| `/cartoes/pagamentos/<int:pk>/estornar/` | GET, POST | Com login | `cartoes:pagamento_estornar` |
| `/cartoes/lancamentos/<int:pk>/remover/` | GET, POST | Com login | `cartoes:ajuste_remover` |
| `/cartoes/compras/` | GET | Com login | `cartoes:compras` |
| `/cartoes/compras/nova/` | GET, POST | Com login | `cartoes:compra_nova` |
| `/cartoes/compras/<int:pk>/` | GET | Com login | `cartoes:compra` |
| `/cartoes/compras/<int:pk>/editar/` | GET, POST | Com login | `cartoes:compra_editar` |
| `/cartoes/compras/<int:pk>/cancelar/` | GET, POST | Com login | `cartoes:compra_cancelar` |
| `/cartoes/compras/<int:pk>/estornar/` | GET, POST | Com login | `cartoes:compra_estornar` |
| `/cartoes/compras/<int:pk>/antecipar/` | GET, POST | Com login | `cartoes:compra_antecipar` |
| `/cartoes/antecipacoes/<int:pk>/desfazer/` | GET, POST | Com login | `cartoes:antecipacao_desfazer` |
| `/cartoes/parcelamentos/` | GET | Com login | `cartoes:parcelamentos` |
| `/cartoes/parcelamentos/existente/` | GET, POST | Com login | `cartoes:parcelamento_existente` |
| `/familia/` | GET | Com login | `familia:painel` |
| `/familia/pessoas/nova/` | GET, POST | Com login | `familia:pessoa_nova` |
| `/familia/pessoas/<int:pk>/editar/` | GET, POST | Com login | `familia:pessoa_editar` |
| `/familia/paga-por-outra-pessoa/` | GET, POST | Com login | `familia:paga_por` |
| `/familia/despesas/<int:pk>/dividir/` | GET, POST | Com login | `familia:dividir_despesa` |
| `/familia/compras/<int:pk>/dividir/` | GET, POST | Com login | `familia:dividir_compra` |
| `/familia/divisoes/<int:pk>/` | GET | Com login | `familia:divisao` |
| `/familia/divisoes/<int:pk>/receber/` | GET, POST | Com login | `familia:receber` |
| `/familia/divisoes/<int:pk>/remover/` | GET, POST | Com login | `familia:remover` |
| `/familia/reembolsos/<int:pk>/estornar/` | GET, POST | Com login | `familia:reembolso_estornar` |
| `/orcamento/` | GET | Com login | `orcamento:quadro` |
| `/orcamento/<int:pk>/` | GET, POST | Com login | `orcamento:definir` |
| `/orcamento/<int:pk>/remanejar/` | GET, POST | Com login | `orcamento:remanejar` |
| `/planejamento/` | GET | Com login | `planejamento:recebimento` |
| `/planejamento/mes/` | GET | Com login | `planejamento:mes` |
| `/planejamento/guardar/` | GET | Com login | `planejamento:guardar` |
| `/planejamento/guardar/ajustes/<int:pk>/desfazer/` | GET, POST | Com login | `planejamento:desfazer` |
| `/planejamento/guardar/religar/` | GET, POST | Com login | `planejamento:religar` |
| `/planejamento/guardar/recalcular/` | GET, POST | Com login | `planejamento:recalcular` |
| `/reservas/` | GET | Com login | `reservas:painel` |
| `/reservas/reserva/` | GET, POST | Com login | `reservas:reserva` |
| `/reservas/distribuir/` | POST | Com login | `reservas:distribuir` |
| `/reservas/objetivos/novo/` | GET, POST | Com login | `reservas:objetivo_novo` |
| `/reservas/<int:pk>/` | GET | Com login | `reservas:detalhe` |
| `/reservas/<int:pk>/editar/` | GET, POST | Com login | `reservas:editar` |
| `/reservas/<int:pk>/guardar/` | GET, POST | Com login | `reservas:guardar` |
| `/reservas/<int:pk>/retirar/` | GET, POST | Com login | `reservas:retirar` |
| `/reservas/<int:pk>/arquivar/` | GET, POST | Com login | `reservas:arquivar` |
| `/investimentos/` | GET | Com login | `investimentos:lista` |
| `/investimentos/novo/` | GET, POST | Com login | `investimentos:novo` |
| `/investimentos/<int:pk>/` | GET | Com login | `investimentos:detalhe` |
| `/investimentos/<int:pk>/editar/` | GET, POST | Com login | `investimentos:editar` |
| `/investimentos/<int:pk>/aplicar/` | GET, POST | Com login | `investimentos:aplicar` |
| `/investimentos/<int:pk>/resgatar/` | GET, POST | Com login | `investimentos:resgatar` |
| `/investimentos/<int:pk>/rendimento/` | GET, POST | Com login | `investimentos:rendimento` |
| `/investimentos/<int:pk>/saldo/` | GET, POST | Com login | `investimentos:atualizar` |
| `/investimentos/<int:pk>/encerrar/` | GET, POST | Com login | `investimentos:encerrar` |
| `/investimentos/registros/<int:pk>/estornar/` | GET, POST | Com login | `investimentos:estornar` |
| `/sobras/` | GET | Com login | `sobras:lista` |
| `/sobras/<int:pk>/destinar/` | GET, POST | Com login | `sobras:destinar` |
| `/sobras/destinos/<int:pk>/desfazer/` | GET, POST | Com login | `sobras:desfazer` |
| `/sobras/destinos/<int:pk>/devolver/` | GET, POST | Com login | `sobras:devolver` |
| `/sobras/destinos/<int:pk>/manter/` | GET, POST | Com login | `sobras:manter` |
| `/relatorios/` | GET | Com login | `relatorios:lista` |
| `/relatorios/<slug:nome>/` | GET | Com login | `relatorios:mostrar` |
| `/relatorios/<slug:nome>/arquivo/<slug:formato>/` | GET | Com login | `relatorios:arquivo` |
| `/importar/` | GET, POST | Com login | `importacao:lista` |
| `/importar/<int:pk>/` | GET | Com login | `importacao:detalhe` |
| `/importar/<int:pk>/colunas/` | GET, POST | Com login | `importacao:colunas` |
| `/importar/<int:pk>/previa/` | GET, POST | Com login | `importacao:previa` |
| `/importar/<int:pk>/categoria/` | POST | Com login | `importacao:categoria` |
| `/importar/<int:pk>/confirmar/` | GET, POST | Com login | `importacao:confirmar` |
| `/importar/<int:pk>/descartar/` | GET, POST | Com login | `importacao:descartar` |
| `/alertas/` | GET | Com login | `alertas:lista` |
| `/alertas/configurar/` | GET, POST | Com login | `alertas:configurar` |
| `/recorrencias/` | GET | Com login | `recorrencias:lista` |
| `/recorrencias/nova/` | GET, POST | Com login | `recorrencias:nova` |
| `/recorrencias/<int:pk>/valor/` | GET, POST | Com login | `recorrencias:valor` |
| `/recorrencias/<int:pk>/encerrar/` | GET, POST | Com login | `recorrencias:encerrar` |
| `/comprovantes/enviar/` | POST | Com login | `comprovantes:enviar` |
| `/comprovantes/<int:pk>/` | GET | Com login | `comprovantes:abrir` |
| `/comprovantes/<int:pk>/remover/` | GET, POST | Com login | `comprovantes:remover` |
| `/copias/` | GET | Com login | `copias:lista` |
| `/copias/agora/` | POST | Com login | `copias:agora` |
| `/copias/chave/` | POST | Com login | `copias:chave` |
| `/copias/baixar/<str:nome>/` | GET | Com login | `copias:baixar` |
| `/conta/dados/` | GET | Com login | `dados:dados` |
| `/conta/dados/baixar/` | POST | Com login | `dados:baixar` |
| `/conta/dados/excluir/` | POST | Com login | `dados:excluir` |
| `/central/` | GET | Com login | `central:plano` |
| `/central/pagar/` | POST | Com login | `central:pagar` |
| `/central/conferir/` | POST | Com login | `central:conferir` |
| `/central/cancelar/` | GET, POST | Com login | `central:cancelar` |
| `/central/ativar/<str:codigo>/` | GET, POST | Livre | `central:ativar` |
| `/central/contas/` | POST | Livre | `central:cadastrar` |
| `/central/contas/excluir/` | POST | Livre | `central:excluir` |
| `/central/atualizar/` | POST | Livre | `central:atualizar` |
| `/assinatura/` | GET | Com login | `assinaturas:painel` |
| `/assinatura/mensal/` | POST | Com login | `assinaturas:mensal` |
| `/assinatura/anual/` | POST | Com login | `assinaturas:anual` |
| `/assinatura/conferir/` | POST | Com login | `assinaturas:conferir` |
| `/assinatura/cancelar/` | GET, POST | Com login | `assinaturas:cancelar` |
| `/assinatura/aviso/` | POST | Livre | `assinaturas:aviso` |
