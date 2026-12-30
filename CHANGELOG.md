# Changelog

## 2026.18.1 — editar série só muda as próximas não pagas (30/12/2026)

- Ao editar uma conta recorrente (ou uma parcela) com **"Aplicar às próximas … não pagas"** marcado, a mudança
  vale para a despesa editada e para as **próximas ainda não pagas**. As já pagas e as de meses anteriores ficam
  como estavam (antes, todas as da série eram alteradas, inclusive as pagas).

## 2026.18.0 — quadradinho aplicado em investimento do banco (30/12/2026)

- A lista "Aplicou em algum investimento?" (ao pintar um quadrado) agora mostra também os investimentos que o
  **banco informa pelo Open Finance** — os que aparecem em Investimentos › Distribuição —, marcados "(do banco)".
  - Investimento do banco: o FinFam **só anota** no quadrado onde foi aplicado. O saldo, o próprio banco atualiza
    na próxima leitura; lançar aporte aqui contaria o dinheiro duas vezes.
  - Investimento lançado à mão no FinFam: continua virando aporte, como na 2026.17.0.
  - Só aparecem os bancos que você enxerga (os seus e os que alguém da família compartilhou).

## 2026.17.1 — lista de investimentos ao pintar o quadrado (30/12/2026)

- Na janela "Depositar na meta", quando a lista "Aplicou em algum investimento?" está vazia, agora aparece o
  motivo logo abaixo: carregando, nenhum investimento de renda fixa em reais cadastrado, ou o erro ao carregar.
  Antes a lista só mostrava "Não, ficou na conta", sem explicar.

## 2026.17.0 — quadradinho aplicado em investimento (30/12/2026)

- **Ao pintar um quadrado**, a janela pergunta também "Aplicou em algum investimento?". Escolhendo um investimento
  de renda fixa em reais (ex.: CDB Nubank), o valor do quadrado entra como **aporte** nele, com o mesmo dono, tipo
  e taxa, e aparece em **Investimentos** (com o rendimento).
  - Os quadrados do mesmo mês somam num único aporte ("CDB Nubank · Viagem 2027"), para uma meta de 500 quadrados
    não encher a tela de Investimentos.
  - Desfazer o quadrado tira o valor do aporte; o aporte zerado some.
  - Cripto e investimentos em outra moeda não aparecem na lista (o quadrado é em R$).
- Segurança: dois cliques ao mesmo tempo não pintam duas vezes nem somam o aporte em dobro (atualização
  condicional no banco). Se o aporte for apagado por qualquer caminho (em Investimentos, ou ao remover o membro
  da família), o quadrado perde o vínculo e não pode mexer no investimento de mais ninguém.

## 2026.16.0 — meta em quadradinhos (30/12/2026)

- **Novo tipo de meta "Quadradinhos"** (o desafio dos quadradinhos): você escolhe quanto quer juntar e em quantos
  quadrados (50, 100, 200, 300, 365 ou 500). Cada quadrado vale um valor crescente — com 500 quadrados e
  R$ 125.250, de R$ 1 a R$ 500 —, e a soma bate exatamente com o total. Os valores ficam embaralhados na grade ou
  em ordem.
  - A cada depósito, clique no quadrado daquele valor e ele fica pintado (pode dizer de qual banco saiu). Clicar de
    novo num quadrado pintado desfaz o depósito.
  - O progresso, o prazo e os avisos funcionam como nas outras metas. No bot, o `/metas` mostra quantos quadrados
    já foram pintados.
  - Na meta em quadradinhos o tipo e o valor não mudam depois de criada (os quadrados já foram calculados); o nome e
    o prazo podem ser editados.
- As outras metas (Economizar, Limite de gastos, Quitar dívida) não mudaram.
- Tabela nova `goal_squares`, criada sozinha na atualização. Ao excluir a meta, a conta ou a família, os quadrados
  vão junto.

## 2026.15.5 — boleto paga a fatura certa quando as parcelas repetem o total (15/12/2026)

- **Anuidade em 12x (ex.: Caixa, R$ 17,25):** as faturas de dezembro e janeiro têm o mesmo total, e a regra do boleto
  exigia uma ÚNICA fatura com aquele valor. Com duas, ficava em dúvida e o "PAGAMENTO DE BOLETO" virava despesa
  (com o lançamento automático ligado). Agora escolhe a fatura em aberto que **vence mais perto do pagamento** (o
  vencimento real do banco, se informado; senão o dia de vencimento do cartão), até 25 dias de distância. Só fica em
  dúvida quando duas vencem igualmente perto (ex.: dois cartões no mesmo dia).

## 2026.15.4 — janela de editar não fecha ao selecionar o valor com o mouse (18/11/2026)

- **Editar despesa (e todas as janelas):** selecionar o valor arrastando o mouse e soltar fora da caixa contava como
  "clique no fundo" e fechava a janela, perdendo o que tinha sido digitado. Agora o clique no fundo só fecha quando
  começa e termina no fundo (`Modal` em `components/ui.tsx`).

## 2026.15.3 — sem erro 500 quando o banco de dados está ocupado (16/11/2026)

- **"database is locked":** enquanto a leitura de um banco pela Pluggy gravava, uma mensagem ao bot (ou um clique no
  site) que também precisava gravar desistia em poucos segundos e voltava erro 500.
  - O SQLite agora espera até **30 s** por uma gravação (`SQLITE_BUSY_SECONDS`) e usa o modo **WAL** (quem lê não
    espera quem grava). Ao lado do banco aparecem os arquivos `-wal` e `-shm`: são do SQLite, não apague.
  - O "visto por último" (painel do admin) não derruba mais o pedido: com o banco ocupado, fica para a próxima vez.
- O backup continua consistente (usa a cópia do próprio SQLite, que inclui o que está no `-wal`).

## 2026.15.2 — bot: "gasto de energia" procura a conta de luz, não a categoria inteira (16/11/2026)

- **Assuntos que não são categoria** (energia/luz, água, gás, internet, telefone, combustível, farmácia): a IA
  escolhia a categoria mais parecida ("energia" → Moradia, junto com aluguel e prestação). Agora o bot procura pelas
  palavras que vêm na descrição: para energia, "luz", "Enel", "Cemig", "Light", "CPFL", "Copel"… ("gasto" não é
  confundido com "gás").
- API: o filtro `search` de `GET /expenses` aceita várias palavras separadas por `|` (qualquer uma).

## 2026.15.1 — boleto que paga a fatura do cartão é reconhecido (13/11/2026)

- **"PAGAMENTO DE BOLETO" que paga a fatura de um cartão** cuja fatura o banco não informa pela Pluggy (ex.: Caixa)
  virava despesa nova e a fatura ficava pendente. Agora, se o valor é igual, ao centavo, ao total da **única**
  fatura do FinFam ainda em aberto (mês do pagamento, anterior ou seguinte), a fatura fica paga e o boleto não vira
  despesa. Com duas faturas de mesmo valor, fica para você decidir; PIX e outros textos não entram nessa regra.

## 2026.15.0 — mover compra do cartão para a próxima fatura (13/11/2026)

- **Botões ‹ e › nas compras do cartão de crédito** (na fatura em Cartões, em Despesas e em Contas a pagar):
  **›** leva para a próxima fatura, **‹** volta para a anterior. Numa compra parcelada, as parcelas seguintes vão
  junto. Avisa "Movida para a fatura de dezembro/2026".
- **Vale para compras que vieram do banco:** a mudança fica travada (`bank_transactions.bill_pinned`, migração
  automática) e a leitura seguinte do banco não devolve a compra para a fatura antiga.
- API: `POST /expenses/{id}/move-invoice` com `{"months": 1}` ou `{"months": -1}`; só compras no crédito.
- `add_months` (Open Finance) agora também volta meses atravessando o ano (jan − 1 = dez); no app ela só era usada
  para frente, mas um teste quebrava perto da virada do ano.

## 2026.14.0 — fechamento real do cartão a cada mês (10/11/2026)

- **O banco fecha a fatura num dia diferente a cada mês** (fim de semana, feriado, regra do banco). O FinFam guardava
  só o dia do último fechamento e usava esse dia fixo para todos os meses. Agora guarda a **data real de fechamento e
  de vencimento de cada fatura** que o banco informa (tabela `bank_cycles`, `services/card_cycles.py`) e usa a data
  certa de cada mês para:
  - as compras que vêm do banco sem o código da fatura (e o realinhamento das já lançadas);
  - as compras lançadas no **site e no bot** num cartão ligado ao banco;
  - a situação da fatura (aberta/fechada) e o cabeçalho da fatura: "fechou 07/11 · vence 15/11".
- Meses que o banco ainda não informou seguem o **melhor dia de compra** do cartão (o último dia que entra na fatura).
  Em Cartões → Editar, o campo explica isso quando o banco informa o fechamento.
- Antes do primeiro fechamento conhecido, só usa a data do banco quando é certo (até 26 dias antes dele).

## 2026.13.1 — fatura paga em parte diz quanto falta (10/11/2026)

- **Cartões:** quando a fatura está paga em parte, o selo dizia "Fatura fechada" (em amarelo), como se nada tivesse
  sido pago. Agora diz **"Falta pagar R$ X"**. Paga por inteiro continua "Fatura paga"; sem nada pago, a situação do
  ciclo (aberta, fechada, futura). O cabeçalho da tela da fatura usa a mesma regra.

## 2026.13.0 — Revisar importados por mês; "Ver contas" do alerta já filtrado (09/11/2026)

- **Revisar importados:**
  - **Para revisar** continua com tudo (é a fila do que falta: nada antigo some), agora com uma **divisória por mês**
    ("Novembro de 2026 · 2 · R$ 42,40") que fica presa no topo ao rolar e marca/desmarca o mês inteiro.
  - **Lançados, Já no FinFam e Ignorados** mostram **um mês por vez**, com o mesmo seletor ◀ mês ▶ de Cartões e
    Alertas (fica no endereço, `?month=&year=`). As contagens dessas abas são do mês escolhido.
  - API: `GET /pluggy/transactions` aceita `month` e `year` (pela data da compra no banco); sem eles, devolve tudo
    como antes (bot e MCP não mudam).
- **Alertas → "vencem em breve":** o botão (agora **Ver contas**) abre **Contas a pagar** já em "Próximos 3 dias"
  (`/bills?dias=3`). Antes abria Despesas do mês inteiro. O período de Contas a pagar fica no endereço e ganhou a
  opção 3 dias.
- Revisão visual-unix: a regra "estorno abate" do total em um lugar só (`sumSigned`), rótulo acessível na divisória.

## 2026.12.3 — revisão unix e de segurança da 2026.12.1 e 2026.12.2 (08/11/2026)

- **Segurança:** sem falhas. Conferidos: a nova ordenação mantém o filtro por família; o pagamento de fatura só marca
  faturas da própria família; a limpeza de 60 dias só apaga pelo prazo; regex sem risco de lentidão (ReDoS) e sem
  falso positivo nos casos comuns ("PAG FARMACIA", "PGTO FATEC", "PAG FATURAMENTO" não casam); sem XSS.
- **Engano do FinFam tem volta:** uma saída tomada por pagamento de fatura, aprovada a partir de **Ignorados**, é
  lançada como despesa (antes ficava travada).
- **Unix (sem mudar comportamento):** `_BILL_REASON` no lugar do texto repetido em 4 lugares; `approve` documentado
  como `Expense | None`; `by_purchase_date` mais legível.

## 2026.12.2 — ordem pela data da compra, "fatura de nov" e pagamento de fatura abreviado (08/11/2026)

- **Painel → Últimos lançamentos, Despesas, fatura do cartão e exportação:** ordenados pela data **real** da compra.
  No crédito, a fatura de novembro tem compras de outubro; ordenar só pelo dia punha 31/10 antes de 04/11
  (`Expense.by_purchase_date`).
- **"fatura de nov"** aparece na lista quando a compra é de outro mês (no crédito ela entra no mês da fatura), para
  ficar claro por que uma compra de outubro está em novembro.
- **Pagamento de fatura abreviado** ("PGTO FAT CARTAO C6", "PAG FAT…") não era reconhecido e podia virar despesa
  nova (contando a fatura duas vezes). Agora é ignorado e marca a fatura como paga; e aprovar um pagamento de fatura,
  à mão ou no lançamento automático, nunca cria despesa.
- Teste das parcelas do C6 deixou de depender do dia do mês.

## 2026.12.1 — revisão unix e de segurança das versões 2026.11.4 a 2026.12.0 (06/11/2026)

- **Segurança:** sem falhas. Conferidos: o histórico só mostra bancos que a pessoa enxerga (outra família e banco
  não compartilhado de outro membro ficam de fora); o webhook só grava depois de validar token, segredo e IP; renda
  prevista só da própria família; o histórico some ao desconectar o banco e ao excluir conta ou família; sem XSS.
- **LGPD:** a limpeza de 60 dias do histórico vale para todas as famílias (antes só apagava quando a mesma pessoa
  gerava um evento novo). Roda a cada evento e no cron de hora em hora (`scripts.pluggy_sync`).
- **Unix (sem mudar comportamento):** `pluggy_events.of_bank` no lugar de 4 consultas iguais, `read` montado por
  partes, `_revive` nas rotas de entradas, `item_id` único no webhook, tipos enxutos em `OpenFinanceLog.tsx`.

## 2026.12.0 — Histórico do Open Finance por família (05/11/2026)

- **Contas conectadas → Histórico** (`/bank/history`): cada família vê os avisos que a Pluggy mandou (webhook, com
  o conteúdo) e cada leitura dos bancos, com o que chegou de novo (data, valor, descrição, cartão/conta e o que o
  FinFam fez: lançado, para revisar, já estava, ignorado) e as falhas. Agrupado por dia, com filtro por banco.
- **Só o que a pessoa enxerga:** os bancos dela e os que a família compartilhou (API `GET /pluggy/events`, login do
  site). Outra família não vê nada.
- **Apagado junto:** ao desconectar o banco, ao excluir a conta ou a família (tabela `pluggy_events`, em cascata), e
  sozinho depois de 60 dias.
- A primeira leitura ao conectar (e o "Atualizar") também entra no histórico.

## 2026.11.5 — log com o conteúdo dos webhooks e das leituras da Pluggy (05/11/2026)

- O log da API (`journalctl -u finfam2026`) passa a mostrar as mensagens de nível INFO do FinFam:
  - **Webhook:** o conteúdo de cada aviso da Pluggy (`event`, `itemId`, ids de lançamentos…), até 2.000 caracteres.
  - **Leitura do banco:** uma linha por leitura ("Leitura do banco Nubank: 3 saída(s) nova(s), 1 entrada(s) nova(s)")
    e uma por lançamento novo, com tipo de conta, data, valor, descrição curta, situação no FinFam e id da Pluggy.
- Ver: `journalctl -u finfam2026 --since today | grep finfam.pluggy`

## 2026.11.4 — entrada do banco acha a renda prevista de outra pessoa da família (05/11/2026)

- **Entradas → Rendas:** a renda prevista era procurada só no nome de quem tem o banco. Um PIX do condomínio que caiu
  na conta da Greyce, com a renda prevista no nome do Tiago, virava uma renda nova em vez de marcar a prevista como
  recebida. Agora procura na família toda: de outra pessoa só com o **mesmo pagador** (nome igual ou 2+ palavras em
  comum) e valor até 15% diferente; o mesmo vale para reconhecer "já estava em Rendas".
- **Consertar o que entrou errado:** apague em Rendas a renda criada por engano; a entrada do banco volta sozinha para
  **Entradas** (para revisar) e, aprovada de novo, marca a renda prevista certa.

## 2026.11.3 — revisão unix e de segurança (05/11/2026)

- **Segurança:** auditoria das mudanças desde a 2026.10.1 sem falhas altas ou médias (isolamento entre famílias em
  "Marcar como paga", nada de quem recebeu o PIX em JSON, grupo do Telegram só com contagem e total, token de API
  barrado). Testes novos: token de API e conta de outra família em `pay-bill`.
- **Desfazer "conta paga pelo banco"** não apaga mais o que você corrigiu depois: o valor e o banco só voltam ao de
  antes se ainda estiverem como o banco deixou.
- **Unix (sem mudar comportamento):** `bill_payments` sem código repetido (`pays_bill`, `is_exact`, `_plain`), bot com
  `bill_options` e `_index`, Cartões com `moneyField`, CSS sem regra duplicada.

## 2026.11.2 — conta paga pelo banco guarda o banco que pagou (05/11/2026)

- Quando a saída do banco marca uma conta a pagar como paga (sozinha ou pelo botão "Marcar como paga"), o campo
  **Banco** da conta passa a ser o banco de onde saiu o dinheiro (o nome do banco em Contas conectadas: C6 Bank,
  Inter…). O aviso diz "Conta "Vivo" marcada como paga pelo C6 Bank."
- **Revisar de novo** devolve também o banco que a conta tinha antes (coluna `bill_prev_bank`, migração automática).

## 2026.11.1 — cores de Contas a pagar e botão do topo só no Painel (05/11/2026)

- **Contas a pagar:** cada situação tem uma cor só: **pago verde, a pagar amarelo, vencida vermelho**. Antes, "a pagar"
  usava o verde-azulado do app e se misturava com o verde de "pago". Vale para as etiquetas do calendário, a
  legenda, as bolinhas no celular, a lista do dia, o total "A pagar" e o título "Próximos dias".
- **Botão "+ Nova despesa" do topo:** agora só aparece no Painel (antes também em Contas a pagar, Cartões e Alertas).

## 2026.11.0 — saída do banco marca a conta a pagar como paga (05/11/2026)

- **Contas a pagar pagas pelo banco:** quando sai da conta um PIX, débito ou boleto, o FinFam procura uma conta a
  pagar ainda pendente da família (fora do cartão de crédito), com vencimento até 10 dias antes ou depois do
  pagamento e valor entre metade e 1,5× o lançado (`services/bill_payments.py`).
  - **Conta fixa** (internet, telefone): mesmo valor e só uma conta possível → marcada como paga sozinha.
  - **Conta variável** (luz, água): em "Revisar importados" aparece "É a conta *Conta de luz*?" com o botão
    **Marcar como paga** (ou a lista, se houver mais de uma). A conta fica paga com o valor que o banco pagou, e o
    FinFam aprende como o banco chama essa conta: o CNPJ/CPF de quem recebeu (quando o banco manda) ou as palavras
    da descrição (tabela `bill_aliases`). Nos meses seguintes ela é marcada sozinha.
  - Mais de uma conta possível: nunca escolhe sozinho, pergunta.
  - A saída que parece ser uma conta vem desmarcada em "Lançar" (lançar duplicaria a conta).
  - **Revisar de novo** (aba "Já no FinFam") desfaz: a conta volta a pendente com o valor de antes.
- **Bot:** no `/revisar`, botão "🧾 É a conta …". O aviso do banco no Telegram mostra as contas marcadas como pagas.
- Lançamentos do banco guardam quem recebeu (`payee_doc`, `payee_name`) e o valor anterior da conta
  (`bill_prev_amount`); migração automática.

## 2026.10.4 — limite do banco aparece no cadastro do cartão (04/11/2026)

- Cartão do FinFam ligado a um cartão do banco (Contas conectadas): o limite que o banco informa agora vai também
  para o cadastro do cartão. Antes ia só para o limite compartilhado do banco: os cálculos usavam, mas o campo
  **Limite** em Cartões → Editar ficava vazio (quando o cartão foi cadastrado sem limite) ou com o valor antigo.
- Em Cartões → Editar, o campo Limite mostra o valor do banco, fica travado e avisa "Vem do banco (Contas conectadas)
  e se atualiza sozinho". Cartões já ligados recebem o limite na próxima leitura do banco.

## 2026.10.3 — backup tenta de novo e aviso de "voltou ao normal" mais claro (04/11/2026)

- **Backup fora do Raspberry:** se um destino falhar (ex.: internet/DNS caiu na hora, "Temporary failure in name
  resolution"), tenta de novo depois de 1, 5 e 15 minutos antes de dar erro. Antes, uma queda de segundos às 03:30
  deixava o dia sem backup.
- **Monitor:** o aviso "✅ voltou ao normal" agora diz o que voltou ("O backup fora do Raspberry voltou a funcionar")
  e mostra o problema antigo em itálico como "Antes: …", em vez de repetir só o texto do erro (parecia um problema novo).

## 2026.10.2 — botão "Nova despesa" só onde faz sentido (31/10/2026)

- O atalho **+ Nova despesa** do topo aparece só no Painel, Contas a pagar, Cartões (e fatura) e Alertas.
  Some em Despesas (a tela já tem o botão dela), em Rendas, Investimentos e Metas (que têm a ação própria) e nas
  telas de conta e configuração (Perfil, Família, Telegram, Contas conectadas, Regras, Importar).

## 2026.10.1 — revisão de segurança e unix (31/10/2026)

- **Excluir a família** apaga também os backups dela que o admin gerou no servidor (`instance/backups`); e esses
  backups por família passam a expirar sozinhos (`BACKUP_KEEP_DAYS`, no backup diário).
- **Privacidade corrigida:** o texto prometia que as cópias de segurança expiravam em 30 dias, o que não vale para
  o Telegram (o bot não consegue apagar mensagens antigas). Agora diz o que acontece de fato. Como mudou o texto,
  cada pessoa aceita de novo no próximo acesso (`TERMS_VERSION = 2026-10-31.2`).
- **Excluir conta:** as regras (quem pode, família com outras pessoas) são conferidas antes da senha/código, para não
  gastar o código do app; se a Pluggy falhar ao desconectar um banco, a mensagem avisa para conferir no painel dela;
  a tela avisa que os bancos da família ligados à sua chave Pluggy também saem.
- **Monitor:** o texto do aviso é escapado (um "<" num erro do rclone fazia o Telegram recusar a mensagem) e, se o
  aviso não sair, tenta de novo na checagem seguinte.
- **Backup:** chave mais forte (scrypt n=2^17, guardado no arquivo; os backups de 31/10 continuam abrindo); o arquivo
  aberto pelo `--decrypt` fica legível só pelo dono; a senha pedida na tela não aparece.
- CSP: imagens só do próprio site (e da Pluggy).
- Unix: `core/state_file.py` (leitura/gravação dos JSON de estado num lugar só), `/admin/health` e a exclusão de
  conta em funções menores, Saúde do sistema em dois componentes.

## 2026.10.0 — a própria pessoa exclui a conta (31/10/2026)

- **Perfil e acesso → Excluir conta** (LGPD): pede a senha, o código do app (se a verificação em duas etapas
  estiver ligada) e a palavra EXCLUIR. Não dá para desfazer.
  - **Membro:** apaga a conta dele e tudo o que é dele (gastos, rendas, cartões, metas, investimentos, Telegram)
    e desconecta os bancos dele na Pluggy; a família continua.
  - **Quem criou a família**, sozinho nela: apaga a conta e a família.
  - **Quem criou, com outras pessoas:** remove antes as pessoas em Família, ou exclui a **família inteira**.
  - A chave Pluggy de quem sai é revogada para quem a usava (bancos conectados com ela são desconectados).
- `POST /auth/delete-account` (só com o login do site; token de API e bot não excluem). Termos e privacidade
  passam a citar o botão.

## 2026.9.1 — backup e monitor acham o seu Telegram pelo e-mail (31/10/2026)

- Backup e monitor podem usar só o **e-mail da sua conta** (`MONITOR_USER_EMAIL`, ou `BACKUP_USER_EMAIL`): vão
  para o chat **privado** que essa conta conectou ao bot — não precisa descobrir o id do chat. `BACKUP_CHAT_ID`
  continua valendo e tem prioridade.
- Mensagens claras quando não acha o destino ("nenhuma conta com o e-mail…", "a conta não conectou o Telegram")
  e quando o grupo virou supergrupo (mostra o id novo). Aspas em volta do valor no .env são ignoradas.

## 2026.9.0 — backup fora do Raspberry, monitor, termos e privacidade (31/10/2026)

- **Backup automático fora do Raspberry** (`scripts/backup_offsite.py`): cópia consistente do banco, confere a
  integridade, compacta e **criptografa** (senha em `BACKUP_PASSWORD`), e manda para um ou mais destinos:
  Telegram (`BACKUP_CHAT_ID`), nuvem pelo rclone (`BACKUP_RCLONE_REMOTE`, ex.: Google Drive) e/ou outro disco
  (`BACKUP_DIR_EXTRA`, ex.: HD USB). Guarda `BACKUP_KEEP_DAYS` dias (padrão 30). Abrir um backup:
  `python -m scripts.backup_offsite --decrypt ARQUIVO`.
- **Monitor** (`scripts/monitor.py`, cron a cada 5 min): avisa no seu Telegram quando a API não responde, um
  serviço (API ou bot) cai, bancos conectados ficam mais de 26 h sem atualizar, o backup fora do Raspberry atrasa
  (30 h) ou o disco passa de 90% — e avisa de novo quando volta ao normal. Só alerta depois de 2 checagens
  seguidas. Destino: `MONITOR_USER_EMAIL` (o Telegram que essa conta conectou) ou `MONITOR_CHAT_ID`.
- **Admin → Saúde do sistema:** situação do monitor e do último backup no painel.
- **Termos de uso e Política de privacidade** (`/termos`, `/privacidade`, LGPD): aceite obrigatório ao criar
  conta; quem já usa (e quem foi convidado) vê uma faixa "Li e aceito" no próximo acesso. Links no login, no
  cadastro e no menu. Mudou o texto: mude `TERMS_VERSION` em `backend/app/core/config.py`.
- **Segurança (itens baixos da auditoria):** cabeçalhos CSP, HSTS e Permissions-Policy no site (se o Pluggy
  Connect parar de abrir, `CSP_REPORT_ONLY=1` no .env e me avise); o MCP pede confirmação antes de marcar contas
  como pagas ou pagar fatura; a senha inicial do admin vai para `instance/admin_initial_password.txt` (não para o
  log); `deploy/finfam2026.service` passa a escutar só em 127.0.0.1 (veja abaixo).
- Banco: `users.terms_version/terms_accepted_at` (migração automática).

### Configurar no Raspberry (uma vez)

1. No `backend/.env`:
   ```
   BACKUP_PASSWORD=uma-senha-longa-guardada-fora-do-raspberry
   BACKUP_CHAT_ID=seu-chat-id            # e/ou BACKUP_RCLONE_REMOTE=gdrive:FinFamBackup / BACKUP_DIR_EXTRA=/mnt/hd/finfam
   MONITOR_USER_EMAIL=seu-email-do-finfam
   ```
2. Teste: `cd ~/finfam2026/backend && .venv/bin/python -m scripts.backup_offsite` e
   `.venv/bin/python -m scripts.monitor --test`.
3. `crontab -e` (troque o backup antigo `scripts.backup_telegram`, se tiver, por este):
   ```
   30 3 * * * cd /home/finfam/finfam2026/backend && .venv/bin/python -m scripts.backup_offsite >> /home/finfam/finfam2026_backup.log 2>&1
   */5 * * * * cd /home/finfam/finfam2026/backend && .venv/bin/python -m scripts.monitor >> /home/finfam/finfam2026_monitor.log 2>&1
   ```
4. API só em 127.0.0.1 — antes, confira que o cloudflared aponta para `localhost:8001`
   (`grep -r 8001 /etc/cloudflared ~/.cloudflared 2>/dev/null`). Se sim:
   `sudo cp deploy/finfam2026.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl restart finfam2026`.

## 2026.8.1 — auditoria de segurança completa (31/10/2026)

- **Limite de tentativas** reforçado: além de (IP, e-mail), agora também por IP (muitos e-mails) e por conta
  (de qualquer IP) no login, no login do admin, no "esqueci a senha" e no reenvio de confirmação; IPv6 conta
  por rede /64; a memória do limite é limitada (sem travar o servidor com milhares de tentativas). Senhas com
  mais de 256 caracteres são recusadas antes do cálculo do hash.
- **Corpo grande** é cortado em 12 MB mesmo sem Content-Length (`Transfer-Encoding: chunked`).
- **Família:** só quem criou a família convida, renomeia, reenvia convite e edita os dados de outra pessoa
  (cada um continua editando os próprios). A tela Família esconde esses botões para os outros.
- **Chave Pluggy da família:** agora só vira "chave da família" se quem cadastrou **deixar** (Configurações do
  Open Finance → "Deixar a família usar esta chave"; quem já compartilhava continua compartilhando). Parar de
  compartilhar, remover a chave, trocar de aplicação ou sair da família **revoga** as cópias e desconecta os
  bancos que a família conectou com ela (ficam na conta Pluggy de quem cadastrou) — antes a cópia virava dona.
- Sessão do admin dura 8 h; token sem validade (`exp`) não vale; token de API não desconecta o Telegram;
  trocar o bot próprio (token/chat legados) só pelo dono; caminho com byte nulo não dá mais erro 500.
- Organização (sem mudar comportamento): a lógica da chave da família foi para `services/pluggy_keys.py`.

## 2026.8.0 — entradas do banco viram Rendas (31/10/2026)

- **Entradas na conta corrente** (PIX recebido, salário, TED, rendimento) agora são trazidas do banco — antes
  eram descartadas — e esperam revisão em **Contas conectadas → Entradas** (`/bank/incomes`). Só vira renda o
  que você aprovar. Na primeira leitura depois de atualizar, vêm as entradas desde o início escolhido ao conectar.
- **Tipo sugerido:** Salário (renda fixa), PIX recebido, Transferência recebida, Rendimento, Estorno/reembolso
  (variável), com a fonte (o pagador que o banco informa, ou a descrição limpa). Entrada parecida com uma renda
  do mês passado (mesma fonte, valor até 20% diferente) vem como **renda fixa**.
- **Renda prevista do mês:** se já existe uma renda ainda não recebida de valor parecido (até 15%), aprovar marca
  ela como recebida com o valor do banco, em vez de criar outra. Entrada igual a uma renda já recebida fica em
  "Já em Rendas".
- **Transferência entre as suas contas:** saída e entrada do mesmo valor (até 1 dia de diferença) em contas
  correntes suas (ou compartilhadas pela família) são ignoradas dos dois lados — nem despesa, nem renda.
  Resgate de investimento também fica de fora. Dinheiro que chega com o seu próprio nome (de um banco não
  conectado) vem marcado como "Transferência sua?" e desmarcado.
- **Telegram:** o aviso "chegou do banco" mostra as entradas e tem o botão **💰 Revisar entradas**; `/entradas`
  e o menu revisam uma por vez (✅ Lançar como renda / 🔁 Fixa ou variável / 🚫 Ignorar). No grupo da família,
  só quantidade e total.
- Rendas mostra o atalho "N entrada(s) do banco para revisar" no quadro do saldo das contas.
- Tabela nova `bank_incomes` (criada sozinha); `/pluggy/incomes` (lista, próxima, aprovar, ignorar, restaurar).

## 2026.7.3 — bot: "gastos da Greyce" trazia a família toda (29/10/2026)

- A IA às vezes entendia "gastos da Greyce" como o resumo geral do mês. Com uma pessoa da família citada e
  uma palavra de gasto (gasto, despesa, conta, compra), vira a consulta de gastos dela no mês.
- O nome também vale solto na frase ("quanto a Greyce gastou?"), não só depois de de/da/do/pra.

## 2026.7.2 — bot: contas de uma pessoa da família (29/10/2026)

- "contas da Greyce no mês de outubro", "o que o Bruno gastou este mês", "contas a pagar da Greyce": o bot
  filtra pela pessoa (a IA manda o id; se não mandar, o FinFam acha o nome na frase depois de de/da/do/pra).
  Vale para gastos do mês, de vários meses, compras de um dia e contas a pagar. Id de fora da família é ignorado.
- A lista mostra a situação de cada conta: ✅ paga, ⏳ a pagar, ⚠️ vencida.

## 2026.7.1 — revisão de segurança e unix (29/10/2026)

- Banco compartilhado: no grupo do Telegram o aviso mostra só quantidade e total (sem a descrição das
  compras: o grupo pode ter gente de fora); no privado continua com os lançamentos e o botão de revisar.
  O ajuste "Compartilhar com a família" explica isso.
- Código mais enxuto, sem mudar comportamento: `telegram.family_user_ids` no lugar de 5 cópias da mesma
  consulta, `_owner_name` em pluggy.py, `update(patch)` no ConnectionCard, KeyPanel mais plano.

## 2026.7.0 — compartilhar banco conectado com a família (29/10/2026)

- Em Contas conectadas → Ajustes de cada banco: **Compartilhar com a família** (desligado por padrão). Com ele,
  as outras pessoas da família veem o banco (saldo, cartões, investimentos, conferência de fatura) e revisam o
  que chega dele — lançar ou ignorar, no site e no bot. A despesa lançada é sempre do dono do banco.
  Conectar, atualizar, desconectar e os ajustes do banco continuam só com quem conectou. Quem não tem chave
  Pluggy também vê os bancos compartilhados.
- Banco compartilhado: o aviso "chegou do banco" vai para a família (ou para o grupo do Telegram, se houver),
  com "(de <nome>)".
- `bank_connections.shared`; `PUT /pluggy/items/{id}` aceita `shared`.

## 2026.6.0 — uma chave Pluggy para a família e avisos no grupo do Telegram (29/10/2026)

- **Chave Pluggy da família:** quem ainda não tem chave vê "A família já tem uma chave Pluggy, cadastrada por
  <nome>" e toca em **Usar a chave da família** (com o consentimento). O segredo continua escondido de todos.
  Os bancos continuam por pessoa: cada um conecta os seus e só vê os seus. Os avisos (webhook) chegam pelo
  webhook da chave original. Trocar o segredo atualiza quem usa a chave; remover a chave (ou trocar de
  aplicação) passa a chave para a próxima pessoa que a usa, que ganha o webhook. Quem quiser continua podendo
  cadastrar uma chave própria. `POST /pluggy/config/family`, `pluggy_configs.shared_from`.
- **Grupo da família no Telegram:** em Telegram e IA → **Conectar um grupo** (abre o Telegram para escolher o
  grupo; o bot entra e conecta). Com o grupo, os avisos da família (lembrete diário, faturas, resumo da semana,
  metas) vão só para o grupo, e não mais para o privado de cada pessoa. Avisos do banco de cada um (o que
  chegou, conta × saldo) continuam no privado dele. No grupo o bot só avisa: consultar e lançar é no privado.
  `/telegram/group-code`, `DELETE /telegram/group`; links de pessoa e de grupo não se misturam. Só quem
  criou a família conecta/desconecta o grupo, e cada pessoa recebe no privado o aviso de que o grupo mudou.
  Se o bot for tirado do grupo, o grupo é desligado sozinho e os avisos voltam para o privado.
- Remover uma pessoa da família passa a chave Pluggy dela para quem usava a cópia (com o webhook).
- Banco: `pluggy_configs.shared_from`, `telegram_link_codes.kind`, `tenants.telegram_group_chat/title`.

## 2026.5.2 — bot: total e média nos gastos de vários meses (28/10/2026)

- A resposta de "gastos com X nos últimos meses" termina com **Total** e **Média por mês** (todos os meses do
  período) e, se algum mês ficou sem gasto, a média só dos meses com gasto.

## 2026.5.1 — bot: gastos com um lançamento nos últimos meses (28/10/2026)

- "gastos com DEBITO PRESTACAO HAB nos últimos meses" buscava a categoria Moradia só em outubro. Agora o nome
  como vem do extrato (em MAIÚSCULAS) é buscado como texto, e "últimos meses" / "últimos 3 meses" /
  "este ano" responde com o total de cada mês (sem número: 6 meses) e a média.

## 2026.5.0 — do gráfico de categorias para as despesas (28/10/2026)

- Painel → Gastos por categoria: tocar numa fatia ou numa linha da legenda abre Despesas já filtrado pela
  categoria, no mesmo mês e ano do painel (o total bate com a fatia). A legenda virou botões (teclado e
  leitor de tela). `Donut` ganhou `onSelect`.

## 2026.4.0 — bot do Telegram: revisar o banco, foto do cupom, áudio, agenda, semana e metas (28/10/2026)

- **Revisar o que chegou do banco no Telegram** (`/revisar`, ou o botão "📝 Revisar aqui no Telegram" no aviso
  do Open Finance e no `/banco`): um lançamento por vez com ✅ Lançar (categoria sugerida), 🏷️ Trocar
  categoria, 🚫 Ignorar e ⏭ Deixar para depois. Trocar a categoria ensina a regra, como no site.
  `GET /pluggy/review/next`; aprovar/ignorar aceitam o bot (`get_ctx_site_or_bot`) — token de API continua
  só consultando, e chave Pluggy/credenciais seguem só com o login do site.
- **Foto do cupom/comprovante, PDF ou áudio**: a IA da família lê valor, loja e data e monta o rascunho, que
  só grava no ✅. Áudio só com Gemini; foto com Gemini, Claude ou ChatGPT. `POST /ai/interpret-media`
  (até 8 MB, tipos fixos).
- **Lançar para outra pessoa da família**: "gastei 30 de farmácia pra Greyce" — com a IA e também sem ela.
- **Menu com botões** no `/start`, `/ajuda` e `/menu`.
- **/agenda**: contas dos próximos 7 dias, dia a dia (faturas somadas). `GET /expenses/agenda`.
- **/semana** e **resumo automático de domingo às 19h**: gasto da semana × média das 8 anteriores, 3 maiores
  gastos e a categoria que mais subiu. `GET /dashboard/week`.
- **/metas** com barra de progresso, e **aviso quando um limite de gastos passa de 80% e de 100%** (uma vez
  por nível no mês; checado a cada 15 min, das 8h às 22h).
- **No lembrete diário**: "a fatura do Nubank fecha amanhã: R$ X até agora" e "vence em 2 dias: R$ Y a pagar";
  e, só para o dono do banco conectado, "⚠️ Saldo do C6 é R$ 150 e vence conta de luz R$ 287,40 (amanhã)"
  (casa pelo campo Banco da despesa; sem banco e com uma conta só, usa essa).
- Telegram e IA: opção "Avisos automáticos" (resumo de domingo, metas, faturas e saldo), ligada por padrão.
- A API recusa corpo acima de 12 MB (413) antes de ler.
- MCP: `agenda_da_semana` e `resumo_da_semana`.
- Banco: `tenants.telegram_alerts`, `tenants.telegram_weekly_sent`, `goals.alert_sent` (migração automática).

## 2026.3.1 — texto da tela de entrar (28/10/2026)

- Frase: "Menos planilhas. Mais decisões inteligentes." e "Centralize gastos, cartões, contas e objetivos
  financeiros da sua família em um único lugar."

## 2026.3.0 — calendário de contas a pagar (28/10/2026)

- Contas a pagar ganhou a visão **Calendário** (botão Lista | Calendário, `?ver=calendario`): cada conta no
  dia em que vence; compras no crédito somadas numa linha "Fatura <banco>" no vencimento do cartão
  (cartões da mesma conta de crédito juntos). Cores: pago, a pagar, vencida; hoje marcado; totais do mês
  (pago, a pagar, vencido). Tocar num dia lista as contas dele; tocar na fatura abre a fatura do cartão,
  na despesa abre a edição. No celular, os dias mostram um ponto colorido.
- `GET /expenses/calendar?month&year` (`expense_service.calendar`), `components/BillsCalendar.tsx`.

## 2026.2.2 — tela de entrar em monitor largo (28/10/2026)

- O painel do calendário fica com no máximo 600 px: em telas largas ele não ocupa metade do monitor
  com o conteúdo pequeno num canto; o formulário fica um pouco maior.

## 2026.2.1 — telas de entrar, criar conta e esqueci a senha (28/10/2026)

- Novo visual: à esquerda, o mês da família num calendário com as contas nos dias delas (pago, vence
  logo, a pagar) e a frase "O mês da família, conta por conta."; à direita, o formulário num cartão.
  No tablet e no celular, a marca vira uma faixa no topo (antes sumia e a tela ficava vazia).
- Campo de senha com "Mostrar/Esconder" (entrar, criar conta, nova senha).
- "Criar conta da família" com os 90 dias de teste explicados. `components/AuthAside.tsx`, `PasswordInput`.

## 2026.2.0 — Open Finance via Pluggy, e-mail da conta e revisão visual (28/10/2026)

A partir desta versão o FinFam pode receber lançamentos e faturas direto dos bancos,
via Open Finance (Pluggy). É opcional: quem não usar continua lançando à mão,
pelo bot ou importando extrato, como antes. Também traz e-mail de boas-vindas com confirmação,
"esqueci minha senha", investimentos e saldo dos bancos, e uma revisão visual (admin, Contas conectadas).

**Atualizando de 2026.1.x** (no servidor, sem sudo, exceto o restart):
1. `git fetch --tags && git checkout main && git pull` — sem dependências novas de Python ou npm.
2. `.env`: `PUBLIC_URL` (endereço público do site, usado no webhook e nos links dos e-mails),
   `PLUGGY_WEBHOOK_IPS`, `PLUGGY_INCLUDE_SANDBOX` e, para e-mail, `SMTP_HOST`, `SMTP_PORT`,
   `SMTP_SECURITY`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` (ver `.env.example`). Sem SMTP, nada muda.
3. `cd frontend && npm run build`, depois `sudo systemctl restart finfam2026 finfam2026-bot`.
   As tabelas e colunas novas são criadas sozinhas; contas que já existiam ficam com o e-mail confirmado.
4. Opcional: cron de hora em hora com `scripts.pluggy_sync` (garantia caso um webhook se perca) e
   `scripts.test_email` para testar o envio.

**Etapa 1 — liberação e chave por pessoa** ✅
- Admin: coluna "Open Finance" por família (liberar/desligar + limite de bancos por pessoa).
- "Contas conectadas" (só aparece para famílias liberadas): cada PESSOA cadastra o
  Client ID / Client Secret da própria conta Pluggy, com consentimento (LGPD).
  O FinFam testa a chave e cria um webhook exclusivo na conta Pluggy da pessoa.
- `POST /api/v1/pluggy/webhook/<token>`: confere token, cabeçalho secreto e IP da Pluggy.
- Novas variáveis: `PUBLIC_URL`, `PLUGGY_WEBHOOK_IPS`.

**Etapa 2 — conectar bancos e ver contas e cartões** ✅
- Botão "Conectar banco" abre o widget Pluggy Connect (a senha do banco vai direto para a
  Pluggy). `POST /pluggy/connect-token` gera o token de 30 min com o webhook e o id da pessoa.
- `POST /pluggy/items` registra o banco conferindo na conta Pluggy da própria pessoa;
  `GET /pluggy/items` lista bancos com contas (saldo) e cartões (fatura atual e limite).
- Cada cartão do banco é ligado a um cartão do FinFam (sozinho pelos 4 últimos dígitos,
  ou escolhendo na tela): `PUT /pluggy/accounts/{id}`.
- "Atualizar agora", "Reconectar" (senha recusada) e "Desconectar" (apaga na Pluggy e aqui).
- O webhook anota a situação do banco (`item/*`) e a próxima listagem relê o que mudou.
- Remover a chave ou trocar de aplicação Pluggy desconecta os bancos.
- Limite de bancos por pessoa definido pelo admin. Tabelas novas: `bank_connections`, `bank_accounts`.
- Nova variável: `PLUGGY_INCLUDE_SANDBOX` (bancos de teste no Connect; `0` em produção real).

**Etapa 3 — lançamentos do banco e "Revisar importados"** ✅
- Ao conectar, a pessoa escolhe quanto do passado trazer: 1 (padrão), 3, 6 ou 12 meses.
- Cada saída de dinheiro vira um item em `bank_transactions`, nunca uma despesa sozinha:
  - **Para revisar**: com categoria sugerida (regras e histórico) e forma de pagamento (PIX/débito/crédito);
  - **Já no FinFam**: mesmo valor e data perto (e mesma parcela) de algo lançado à mão, pelo bot ou importado;
  - **Ignorados**: pagamento de fatura, transferência entre contas suas, aplicações;
  - entradas (salário, estornos, pagamento recebido no cartão) não entram.
- "Lançar" usa a mesma regra do site: compra parcelada lança as N parcelas no cartão ligado
  (na fatura certa); conta corrente entra como paga. Dá para editar descrição e categoria antes.
- A parcela seguinte que chega depois é reconhecida como "Já no FinFam".
- O webhook `transactions/*` avisa; a lista relê o banco ao abrir. Compra pendente que o banco troca some sozinha.
- `python -m scripts.pluggy_sync` (cron de hora em hora) relê quem ficou sem novidade há 24 h.
- Desconectar apaga os lançamentos vindos do banco; as despesas aprovadas continuam.
- Tabela nova: `bank_transactions`; colunas `bank_connections.import_from` e `tx_synced_at`.
- Lançamentos lidos pelo `GET /v2/transactions` (cursor): a Pluggy desligou o `/transactions` antigo
  (410) nas aplicações de produção. Se só os lançamentos falharem, o banco fica salvo e a leitura tenta de novo.

- "Usar o ID da conexão": registra no FinFam um banco já conectado pelo painel da Pluggy.
- Meu Pluggy: "Atualizar agora" relê contas e lançamentos (a Pluggy não aceita PATCH nesses itens;
  bancos novos adicionados no Meu Pluggy aparecem na mesma conexão).
- Meu Pluggy compartilha um banco por autorização: o FinFam não pede mais `avoidDuplicates`
  (a Pluggy recusava o 2º banco). Duplicata de verdade (mesmas contas) é recusada pelo FinFam.

- Ajustes com dados reais:
  - saída da conta só casa com despesa que não é de crédito, e compra do cartão só com despesa de crédito;
  - parcela k>1 usa a data em que entrou na fatura (a "data da compra original" do banco não é confiável)
    e casa com a mesma parcela do FinFam em até 70 dias;
  - "TOTAL DA FATURA ANTERIOR"/saldo anterior vai para Ignorados;
  - o que foi classificado sozinho é reclassificado na próxima leitura; o que você mexeu (Lançar,
    Ignorar, Revisar) fica como você deixou;
  - nome do banco por conexão (Meu Pluggy vem como "MeuPluggy"): vai nas despesas lançadas.

- **Lançar automaticamente** (por banco): o que chega vira despesa com a categoria sugerida e aparece em
  "Lançados" para corrigir. Duplicados e ignorados continuam fora. Compra pendente que o banco troca pela
  lançada (id novo) não é lançada duas vezes.
- O webhook dispara a leitura em segundo plano (avisos em rajada viram uma leitura só).
- **Admin › Dados da família** (substitui o "Recomeçar pelo banco", que saiu da tela das pessoas):
  - *Fazer backup*: tudo da família desde o início (despesas, rendas, cartões, investimentos, metas,
    bancos conectados), sem senhas nem chaves, em `.json.gz` guardado em `instance/backups` e baixável;
  - *Zerar despesas*: apaga todas as despesas da família (com parcelas, recorrências e lançamentos
    importados), faz backup antes, e os bancos conectados reimportam 1, 3, 6 ou 12 meses (ou nada);
  - *Restaurar*: troca as despesas atuais pelas do backup, exatamente como estavam (backup antes também);
  - confirmação digitando o nome da família.
- `python -m scripts.restore_expenses BACKUP.db.gz --email ... --desde ... [--aplicar]`: devolve, do backup do
  Telegram, despesas apagadas que não voltaram pelo banco (com cartão, fatura, parcelas e "pago").
- Limite do cartão vem do banco: cartão do FinFam ligado ao do banco recebe o limite a cada atualização
  (na conta de crédito, quando o limite é compartilhado). Mostra também limite disponível e os dias de
  fechamento e vencimento.
- "Criar cartão" a partir do cartão do banco: final, banco, limite, vencimento e melhor dia vêm da Pluggy.
- Fatura certa pelo banco: cada compra do cartão vai para a fatura calculada com os dias de fechamento e
  vencimento do banco (inclusive fecha num mês/vence no outro); o cartão ligado recebe do banco o
  vencimento e o melhor dia (= fechamento). Revisar importados mostra a fatura de cada compra.
- No cartão, o período escolhido conta por fatura: entram as compras das faturas que vencem a partir do
  início (a parcela de setembro que vence em outubro entra em "1 mês").
- Pagamento de fatura saindo da conta é conciliado: o FinFam acha a fatura de mesmo total (mês do
  pagamento, anterior ou seguinte) e a marca como paga; o pagamento não vira despesa.
- Faturas do banco (`GET /bills`, tabela `bank_bills`): a compra vai para a fatura que o banco diz
  (billId); a pendente, para a próxima em aberto. Funciona no Meu Pluggy, que não manda os dias de
  fechamento. O pagamento da conta liga à fatura do banco de mesmo total e vencimento próximo, e a
  conciliação é refeita depois de lançar as compras. Despesa já lançada fora da fatura certa é movida
  (se a descrição não foi editada) e volta a ficar não paga, para a conciliação refazer.
- Compra pendente sem billId vai para a fatura em aberto (não para a última fechada).
- Parcela do meio (k/n) lançada cria também k+1..n nas faturas seguintes (como compra parcelada lançada à
  mão); as parcelas que o banco lançar depois — ou outras do mesmo lote — viram "já no FinFam". Mudar de
  fatura uma parcela de série leva as seguintes junto.
- A fatura que o banco informa manda (align_to_bank): a cada leitura, toda compra do cartão lançada ou
  reconhecida vai para a fatura do seu billId, da mais antiga para a mais nova, e as parcelas seguintes
  da série se ajustam — o banco pode pular um mês (ex.: fatura de junho zerada no Santander). Lançar
  calcula a fatura na hora se as faturas do banco chegaram depois da classificação.
- Boleto que tem o total de uma fatura do banco (vencimento até 10 dias) é o pagamento dela: conciliado,
  não vira despesa (ex.: boleto de R$ 17,25 da fatura só com a anuidade).
- Sugestões: conta → PIX (boleto, débito automático, transferência) e Cartão de Débito só para compra no
  cartão de débito; categoria pela descrição e pela categoria do banco quando a família ainda não tem
  histórico/regras (prestação habitacional → Moradia, posto → Transporte, iFood → Alimentação...).
- Revisar importados: a categoria aceita uma nova (digitada), como no lançamento do site.
- Um cartão do banco com vários cartões (C6: físico, virtual e adicional chegam como um só): cada compra vai
  para o cartão do final que o banco informa (`creditCardMetadata.cardNumber`), entre os cartões de crédito
  da família do mesmo banco; compra no adicional fica no nome de quem tem o cartão.
- Dia de corte descoberto pelas compras com código de fatura (C6/Santander pelo Meu Pluggy não informam):
  vale se explica 90%+ delas; pendente sem código vai para a fatura do corte (o C6 deixou uma fatura
  fechada inteira como "pendente"). O cartão ligado recebe o melhor dia descoberto.
- Pagamento de fatura reconhecido também sem "pagamento/fatura" no texto, quando o valor bate com a fatura
  do banco e a descrição cita o banco do cartão ("C6 BANK", "BANCO SANTANDER") ou sai da conta do mesmo
  banco. Pagamento que já tinha sido lançado como despesa é desfeito (a fatura contava duas vezes).
- A mesma parcela da mesma compra é reconhecida com até R$ 0,10 de diferença (o banco põe o arredondamento
  na 1ª parcela: 166,68 + 166,66...) e fica com o valor do banco. Séries de parcelas duplicadas por isso
  (mesma loja, nº de parcelas e cartão) são juntadas na leitura, ficando as parcelas vindas do banco.
- Estornos e créditos no cartão (valor negativo que não é pagamento da fatura) chegam para revisar e entram
  como despesa negativa, abatendo a fatura; a categoria é a da compra original quando o FinFam a encontra.
- Saída da conta só casa com despesa PIX/débito (dinheiro e VR/VA não saem do banco).

**Etapa 4 — conferir fatura, aviso no Telegram e MCP** ✅
- "Conferir faturas com o banco" (Contas conectadas, por mês): para cada cartão conectado, total do banco
  (a fatura que ele informa ou a soma dos lançamentos que chegaram) × FinFam, e o que está só no banco
  (para revisar) ou só no FinFam (lançado à mão, parcela futura). `GET /pluggy/invoice-check`.
- Aviso no Telegram (bot central) quando uma leitura sozinha (webhook ou cron) traz lançamentos: quantos
  foram lançados automaticamente e quais estão para revisar, com o link. Liga/desliga por pessoa
  (`pluggy_configs.notify`, `PUT /pluggy/notify`). Quem está na página não recebe aviso.
- Bot: `/banco` e perguntas livres ("chegou algo do banco?", "o que falta revisar?", "a fatura do C6 bate
  com o banco?") — sem precisar de IA: bancos, o que falta revisar e banco × FinFam no mês.
- MCP: `importados_do_banco(situacao)` e `conferir_fatura_com_banco(mes, ano)` — leitura com token de API
  (`GET /pluggy/summary` e `/pluggy/invoice-check`); aprovar continua só pelo site.

**Depois da etapa 4**
- Investimentos dos bancos (`bank_investments`, `GET /pluggy/investments`): CDB, fundos etc. que o banco
  informa aparecem em Investimentos › "Nos bancos", com o saldo do banco, taxa e vencimento — só consulta,
  não entram na carteira lançada à mão. Resgatado some na leitura seguinte. Só quem conectou vê.
  O topo mostra o total investido (carteira + cripto + bancos) e o painel "Distribuição" separa por
  classe (Renda Fixa, Ações, Fundos...) ou por instituição, com a % de cada uma (`lib/allocation.ts`).
- C6: "DÉBITO DE CARTÃO" na conta é compra no débito (a Pluggy marca como pagamento de cartão).
- Despesas: atalho para selecionar as vencidas da página e marcar como pagas.
- Bot: `/openfinance` (igual a `/banco`), agora com saldo das contas e investimentos dos bancos; `/carteira`
  soma os investimentos dos bancos ao total. Perguntas livres "quais meus investimentos?", "saldo da conta do
  C6?" respondem sem IA; a IA ganhou as intenções `investments`, `balance` e `bank`.
- MCP: `investimentos()` (carteira + cripto + bancos, % por classe e por instituição) e `saldo_das_contas()`.
- Rendas: "Saldo nas contas" — saldo das contas correntes/poupança conectadas (`GET /pluggy/balances`, só consulta).
- Conferir faturas: "compras batem" quando as compras do banco para a fatura somam igual ao FinFam e só o
  total do banco tem crédito/ajuste (`items_match`).
- Revisão de segurança: webhook recusa segredo vazio, só confia no CF-Connecting-IP vindo da própria
  máquina, limita tentativas erradas por IP e não grava o token no log de acesso; restauração do backup só
  aceita lançamentos de contas da própria família; backup sem código de convite/chat do Telegram e com
  permissão 0600; `POST /rules/learn` só pelo site; MCP trata descrição do banco como dado.
- Conta e e-mail (SMTP, ex.: Locaweb — `SMTP_*` no .env, teste com `scripts.test_email`):
  - Cadastro manda e-mail de boas-vindas com link de confirmação (48 h); o login só entra depois de
    confirmar (`email_not_verified`, com "Reenviar"). Contas que já existiam ficam confirmadas.
  - Membro adicionado pela família recebe as boas-vindas ("Fulano adicionou você…"); trocar o e-mail
    pede confirmação de novo. Família mostra "aguardando confirmar" com reenviar; admin pode confirmar à mão e "enviar link de nova senha".
  - "Esqueci minha senha": link de 1 h e uso único (amarrado à senha atual); trocar desconecta sessões,
    Telegram e tokens. Resposta igual exista ou não a conta; limite de pedidos.
  - Revisão de segurança: links sempre com o PUBLIC_URL (e-mail só liga com ele — Host forjado não
    redireciona o link de nova senha); o link de confirmação só confirma (não entra na conta); conta nunca
    confirmada há 24 h pode ser cadastrada de novo; link de nova senha morre se o e-mail mudar; token sai da
    barra de endereço; limites por IP usam o CF-Connecting-IP atrás do cloudflared.
  - Sem SMTP configurado, nada muda (conta entra direto). `services/mailer.py`, `services/account_mail.py`,
    `users.email_verified_at`; telas `/confirmar-email`, `/esqueci-senha`, `/redefinir-senha`.
- Categoria do banco: a classificação da Pluggy (em inglês, ~100 categorias) é traduzida e encaixada na
  categoria da família que mais se aproxima (Supermercado/Restaurantes/Delivery → Alimentação, Táxi/Posto →
  Transporte…); sem parecida, vira categoria nova em português (ex.: Vestuário, Tarifas bancárias).
  Ordem da sugestão: regras → histórico → banco → descrição. `services/bank_categories.py`. Na revisão aparece
  "banco: Supermercado"; "Aplicar às despesas" também recategoriza importados antigos que ficaram em "Outros".
- Contas conectadas redesenhada: a tela fica só com o dia a dia (bancos, Atualizar agora, conferência de
  faturas); ajustes de cada banco (renomear, automático, ligar cartão, fechamento, desconectar) atrás de
  "Ajustes"; chave Pluggy, aviso no Telegram, limite e "usar o ID da conexão" em `/bank/settings`.
- Fechamento do cartão sem informação do banco: usa o "melhor dia de compra" do cartão do FinFam ligado
  (`close_source = card`). Ordem: banco → digitado nos Ajustes → calculado pelas compras → melhor dia do cartão.
- Revisão final de segurança e Unix: "enviar link de nova senha" do admin com limite (3/h por pessoa) e
  registro no log; os dias do banco só vão para cartões da mesma conta de crédito ou do mesmo dono (não
  mexe no cartão que outro membro configurou); limpeza do CSS sem uso e do padrão "campo + Salvar"
  (`open-finance/SaveField.tsx`, `useBusyAction`).
- Dias do cartão vindos do banco: o vencimento (o dia mais comum nas últimas faturas) vai para o cartão
  ligado mesmo sem fechamento informado; com fechamento (do banco, digitado ou calculado), o melhor dia
  também. Vale para os cartões da mesma fatura (mesma conta de crédito ou virtual do mesmo dono).
- "Conferir com o banco" mudou de Contas conectadas para Cartões: segue o mês da tela e só aparece com
  cartão conectado pelo Open Finance.
- Admin › Famílias e planos redesenhada: os números do topo viram filtros (Todas, Pedem atenção, Expiradas,
  Vencem em 7 dias, por plano) + busca; cada família numa linha (pessoas, plano e validade em palavras,
  pendências, Open Finance) que abre para gerenciar pessoas, plano, Open Finance, backup e exclusão.
  Ordem: o que pede ação primeiro. `pages/admin/Families.tsx`.
- Tokens de API saíram de Perfil e acesso e foram para Telegram e IA, como "Assistente de IA no computador
  (MCP)" (`components/ApiTokensPanel.tsx`): o bot do Telegram não usa token (usa a chave central do bot).
- Revisão visual geral: escolher arquivo em português (`FileInput`), "Últimos lançamentos" do painel sem
  botões de editar/excluir, Perfil e acesso em duas colunas sem buraco, "O que o bot faz" com /banco e as
  perguntas sem IA, meta de limite no painel mostra "% usado" (antes mostrava 0%).
- Tela de login: versão discreta no rodapé (`components/AppVersion.tsx`, lê `GET /health`).
- 2ª revisão: `/rules/apply` com limite de chamadas; MCP encurta e trata como dado nomes vindos do banco;
  "Saldo nas contas" em `pages/BankBalances.tsx`; prévia de regras com erro visível e valor no celular.
- Revisão Unix das telas: `OpenFinance.tsx` dividido em `pages/open-finance/*`, `ReviewRows.tsx`,
  `BankInvestments.tsx`, `Allocation.tsx`; acessibilidade e celular (360 px sem rolagem lateral).
- Regras de categoria passam a ser preenchidas: em Revisar importados, trocar a categoria sugerida cria
  (ou corrige) a regra da palavra principal (`categorizer.keyword_of`, sem prefixos como DL/IFD/cidade);
  botão "Criar pelo histórico" (`POST /rules/learn`: palavra em 3+ despesas, 80%+ na mesma categoria);
  "Usos" conta cada despesa salva com a categoria da regra. "Aplicar às despesas" (`POST /rules/apply`, com
  prévia): recategoriza as despesas já lançadas — só as em "Outros" ou todas que alguma regra cobre.
- Cartão do banco: dia de fechamento digitado (`bank_accounts.manual_close_day`, `PUT /pluggy/accounts/{id}/close-day`)
  vale enquanto o banco não informa; o do banco sempre manda. `close_source`: bank | manual | inferred.

## 2026.1.0 — versão estável antes do Open Finance

API FastAPI + site React + MCP + bot do Telegram com IA da família, 2FA, investimentos
em outras moedas, backup pelo Telegram.
