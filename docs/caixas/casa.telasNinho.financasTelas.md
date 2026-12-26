---
topic: "Tela de finanças"
read_when: "When changing the Finanças screen of the ninho: the transactions and their filters, correcting a subcategory, the pending-edits notice, or applying and following the run"
code:
  - ninho/telas/src/financas
status: pronto
---

# Tela de finanças

## What it does, and what not

- The module shell (`src/financas/Financas.tsx::Financas`) holds the title, the switch between the parts
  (`::PARTES`: Resumo, Investimentos, Transações, Categorias, Conferência, Extratos, Bancos and O que mudou)
  and the month switcher, which shows only where the month changes what is seen: the Resumo (`::DO_MES`, df-j54dc;
  the Transações show every month since df-65be2), where it holds a period of months, which the Resumo adds up
  (df-ynlyt). The row of parts has only the daily ones,
  Resumo, Investimentos and Transações (`::NA_LINHA`; Investimentos before Transações since df-xl7pq), which fit without scrolling from the 375 px
  iPhone up; sliding the finger sideways on the content moves between them ([Comum às telas](casa.telasNinho.comumTelas.md),
  "The parts of a screen"); Categorias, Conferência, Extratos, Bancos and O que mudou (`::DOS_AJUSTES`) open from the shell's Ajustes
  (df-kzeez, [Casca](casa.telasNinho.casca.md), "Ajustes"), and show "‹ Ajustes" above
  the title in place of the row; that button and the phone's back return to the Ajustes. Finanças always opens on the
  Resumo (`::PARTE_INICIAL`) of today's month (Lucas, 2026-12-14; df-ys7ut): neither the part nor the month is in the
  address, since the phone reopens the app on its last address and an old month stayed stuck there. Finanças drops a
  `?mes=` or `?parte=` that an older version wrote. Leaving Finanças for another module forgets both too (Lucas, 2026-12-14;
  df-0pqkt: `escolhida`, from the shell): coming back, or reloading, shows the Resumo of today, and so does tapping
  "Resumo" in the row with the Resumo open (df-ynlyt). The Ajustes open on top
  of the screen and are not another module: closing them returns the part and the month as they were. Neither enters the history, so the phone's back never walks through parts
  or months ([Casca](casa.telasNinho.casca.md), "The phone's back"). The
  Transações stay mounted while the Resumo shows, with only the list hidden: an apply in progress and the
  pending edits survive, and the apply notices (pending edits, progress, failure) show in every part
  (`src/financas/Transacoes.tsx::Transacoes`, `visivel`).
- "De quem" (df-8x0m.23.6.8.10): only the admin (`admin` of `/api/eu`) chooses it, in the
  [Ajustes](casa.telasNinho.casca.md) ("Ver as finanças de", the last row of their Finanças section; df-hncv6, asked by Lucas on
  2026-12-14: the selector made no sense on the screen for anyone else). The choice belongs to the shell
  (`src/financas/deQuem.ts::useDeQuem`, called by `src/App.tsx::App`) and reaches the screen through `src/financas/deQuem.ts::VistaDaCasca`. The Finanças
  screen shows nothing with his own data and, with someone else's, a card at the top of the content of every part, outside
  the sticky header, with the read-only notice (df-j54dc) and "Voltar para as suas", which goes back to his own
  (`Financas.tsx::Financas`; rules in `src/financas/deQuem.ts`). The selector offers himself
  ("<name> (você)", the default), every person of `GET /api/pessoas` (`src/pessoas.ts::lerPessoas`) and "Sem dono"; the choice holds for every
  part and stays in the address as `?pessoa=<id>` or `?pessoa=sem-dono` (himself: no parameter). The list offers
  everyone of the house, not only who has the finance module: no route says who has it, and an account can be
  marked to anyone in the Bancos part. The six reads send it (`src/financas/api.ts::comPessoa`: `transacoes`,
  `meses`, `resumo`, `edicoes`, `investimentos`, `conferencia`); no write ever does. A `?pessoa=` of someone who
  is not admin is dropped from the address and never sent (`src/financas/deQuem.ts::deQuemInicial`); one the house does not have falls
  back to himself once `/api/pessoas` answers, and nothing is read before (`src/financas/deQuem.ts::deQuemValido`). Each change mounts the
  content again, so nothing of one person stays on the other's screen; the month list of a choice already left is
  discarded when it arrives late (`Financas.tsx::Financas`).
- Read-only while the admin looks at another person or at "Sem dono" (the server refuses every write carrying
  `?pessoa=` of someone else, his too). The card says so in words (`src/financas/deQuem.ts::avisoSoLeitura`), and no
  write control is offered: the transactions do not open (`Linha.tsx::Linha`, `soLeitura`), "Aplicar" does not show
  (her pending edits still say "Há edições não aplicadas"), the admin's own apply is neither followed nor shown (no
  "Aplicando…", no failure, no "Tentar de novo": it is his, and it is followed again when he goes back to his own
  data; `src/financas/Transacoes.tsx::Transacoes`), the holdings do not open,
  the Categorias show the two lists, each in its tab, without forms or "Adicionar", the Conferência shows an explanation but not
  "Marcar como explicado" or "Desfazer", and the Extratos part shows a sentence instead of the upload and the list
  (`GET /extratos` is only one's own; `src/financas/deQuem.ts::extratosSoLeitura`). "Sem dono" has no edits (`/edicoes` answers 422):
  the screen does not ask for them, and the Categorias say the unowned accounts have none.
- Reviewing in the list (df-8ghce.6, df-uyqru): nothing on a row or in the notices says it is not reviewed (Lucas on
  2026-12-19: no dot, no count, no queue). The filter "Só não revisadas" in the Filtros panel
  (`src/financas/filtro.ts::filtrar`, over `revisado` of each row of `GET /transacoes`; not offered in "Sem dono",
  which has no marks) is the only way to them. (The day titles carry the year whenever the rows listed are of more than one year,
  `src/financas/filtro.ts::maisDeUmAno`.) An open not-reviewed row offers
  "Revisado", and the selection bar (df-66255) offers "Revisado" for the selected ones that are not yet (`PUT
  /api/financas/revisoes`, ids in the body). The list changes as soon as the server answers, with no re-read (with the
  filter on, the marked row leaves the list); an answer the server read before the mark, still on its way, does not undo
  it: the list is asked for again (`src/financas/leitura.ts::useLeitura`, `alterar`; df-1xv0d); and the
  "Lote" notice (the same one of the category batch, which also moves the focus to it each time) says "N transações
  revisadas." with "Desfazer" (`DELETE /revisoes`). A refused mark stays on the row (alert) or in the notice. It is not
  `src/desfazer.tsx::useDesfazer`: that notice is an always-mounted `<output>`, a `role="status"` the part must not
  have. With another person's data the filter works but there is no control: no "Revisado", no selection.
- The pipeline's notice (`src/financas/Avisos.tsx::Avisos`): what the last run left pending
  (`GET /api/financas/avisos`), above everything in every part, as "N avisos do pipeline" and one line each
  (`src/financas/avisosLogica.ts::textoAviso`: a data notice says the check, the rule, the count and the run day; a failed
  run's says "A rodada de 16/06 falhou: fetch, transform"; another kind shows its key). Nothing pending shows nothing. The screen clears nothing: the pipeline does, on the next
  good run. It reads when the screen opens, when the page becomes visible again (an app left open sees the morning run's notice) and when an apply or a statement job ends; a read that fails says
  "Não foi possível ler os avisos do pipeline" and the rest of the screen goes on.
- How old the data is (same component; the quiet line goes to the end of the content, the alert stays on top, df-j54dc; `src/financas/avisosLogica.ts::idadeDoDado`, df-8x0m.23.69): from
  `ultima_rodada_boa` of the same answer, a quiet line "Atualizado em 15/01 às 06:03." (day and time on the
  device, `src/quando.ts::diaEHora`; df-xca50); from 30 hours (`HORAS_PARA_VELHO`: the daily run's day plus 6 h for a
  late one; df-8x0m.23.72, left to the session by Lucas on 2026-12-02) an alert in the notice's colours, "Atualizado em
  15/01 às 06:03: os dados podem estar velhos." (the time of the last good run). So the day the 06:00 run did not happen alerts from about
  noon. This is the only sign of a run that never started. With no good run recorded it says "Ainda sem registro de
  uma rodada boa do pipeline." without alarm: before the first good run after df-8x0m.23.69, or if `data/avisos/` is
  lost, which no backup holds, a run that never starts still passes with only that grey line (df-8x0m.23.73).
- The fetch check when the screen opens (df-7p0bm.4; `src/financas/coleta.ts::Checagem`, started by
  `src/financas/Financas.tsx::Financas`): when Finanças becomes the module on screen, and each time the page becomes
  visible again, the screen asks `POST /api/financas/coleta` with `{"origem": "tela"}`, in the background, whoever's data
  the admin is looking at (the fetch is the house's). With a run to follow it follows it by
  `GET /api/financas/aplicar/{run_id}` with the apply's follower (nothing kept on the device) and shows "Atualizando…",
  small, on the same line as the age of the data (an `<output>` beside it; under the alert when the data is old).
  `recente` shows nothing; when it names a run, the screen asks its state once and follows it only if it has not ended
  (a page reloaded in the middle of it). `ocupado` with a run (a fetch holds the pipeline) follows that one; with none it
  says "Atualiza na próxima coleta." on that same line. A check that fails shows nothing. When a followed run ends,
  well or not, every part re-reads keeping what is on screen (no skeleton): the Transações and the edits (`coletas`), and
  the rest by the same count an apply moves (`aplicados`), which re-reads the same quiet way after an apply too
  (`src/financas/leitura.ts::useLeitura`). That background re-read, which nobody asked
  for, fails in silence and leaves what was on screen (df-f3rxy); the one after a write, and the Transações' own after
  the Aplicar, shows the error. One check at a time:
  a second one while the first lives asks nothing, and leaving Finanças for another module does not stop the follow (the
  screen stays mounted; only leaving the app's session does). A detail of the Resumo open on a category the re-read no longer
  brings closes. No "Atualizar agora" here: that button is the Bancos part's (`src/financas/AtualizarBanco.tsx`, df-qrc49.13).
- Transações: every transaction of the person, of all months, read in one request (`GET /api/financas/transacoes`,
  about 300 bytes a row; df-65be2) (`src/financas/Transacoes.tsx::Transacoes`), in groups by day, newest first:
  each day has a header with the weekday, the day and the sum of its rows that the filters show
  (`src/financas/lote.ts::porDia`, `src/financas/formato.ts::rotuloDia`), so a row no longer repeats the date. `Linha`
  opens one row to correct or undo its subcategory (`src/financas/Linha.tsx::Linha`). Only the first days are drawn, whole
  days until at least 40 rows (`src/financas/lote.ts::primeirosDias`, `Transacoes.tsx::PASSO`); a "Mostrar mais" button at
  the end of the list draws 40 more, and is pressed by itself when it comes within 800 px of the screen while the
  person scrolls (an `IntersectionObserver`, `::ANTES_DO_FIM`). A new filter goes back to the first 40.
- Several at once (df-66255): holding the finger still on a row for half a second (`src/segurar.ts::useSegurar`; a
  finger that moves more than 10 px is scrolling and selects nothing; Android's long-press, which arrives as the
  context menu, counts as the hold and the menu does not open) turns the selection on; there is no button for it (df-uyqru). Then a
  tap marks or unmarks a row instead of opening it, and a bar floats above the bar of modules: "N selecionadas",
  "Cancelar", the select "Nova categoria" and "Mudar". There is no "Todas": with every month on the list it would
  reach years of rows the person never saw (Lucas, 2026-12-15; df-ifc8e), so each row is marked by its own tap. The phone's back turns the selection off, like "Cancelar". Only marked rows that the
  filters show count. "Mudar" writes one correction per row through the same `PUT /correcoes` of a single row, one at
  a time (there is no batch route: df-y9pkz), skipping a row already in that category, by its
  correction or, with none, by the rules, like "Salvar" of one row (`src/financas/lote.ts::passosPara`,
  `::gravarLote`), and stops at the first refusal. Leaving or reloading the page halfway keeps what was written, with no notice. The notice that takes the bar's place says "N transações mudadas
  para X." or, stopped halfway, "K de N mudadas para X: <the server's text>" (`::textoDoLote`), with "Desfazer", which
  gives each written row back the correction it had before (none: `DELETE`; another: `PUT` of that one), and
  "Fechar". An undo that fails keeps the notice with what is left to undo. The notice goes away with "Fechar", a new
  selection or a single row saved. The notice takes the focus when it shows, so a screen reader says it; when the bar or the notice goes
  away with the button that had the focus, the focus goes to the list. Nothing of this exists on another person's data.
  Each day has its title above and its rows in a card.
- Resumo: what is left in the month, or in the period of months the switcher holds (df-ynlyt: the texts then say
  "período", and the three strips are the balances of its last month), what came in and went out, the strips "Na conta", "Investido" and
  "Próxima fatura" ("Na conta" says under it when it is the balance calculated from the transactions, because
  the bank's contradicted itself: `NOTA_SALDO_CALCULADO`, df-27rx1; and, without changing the number, when a
  balance does not close with the transactions: `NOTA_SALDO_NAO_FECHA`, df-19vnu), and "Para onde foi", the categories biggest first; tapping one opens its detail (its
  cash transactions, its share of what went out) and "Resumo do mês" goes back
  (`src/financas/Resumo.tsx::Resumo`). The server does the arithmetic (`GET /api/financas/resumo`); the screen
  only formats. A figure that is null shows "—"; a month with no data shows "Nada saiu neste mês."; `parcela`
  null hides the share; the bar's `largura` (0 to 1, floor 0) gets a minimum visible width of 3 %
  (`src/financas/formato.ts::larguraDaBarra`, `::percentual`). Moving to another month reloads it and closes the detail, and so does the end of an apply (`aplicados`). The detail opens scrolled to the top with the focus on "Resumo do mês".
- Investimentos (df-jppv.6): the Investido on top and every active holding below (the server sends only the ones
  that count in the Investido and are worth more than zero, df-5tb8h), larger value first
  (`src/financas/Investimentos.tsx::Investimentos`, `src/financas/api.ts::lerInvestimentos`).
  A row shows the name (the person's alias, else the published name), the institution, the type and the
  due date the holding has, and its value
  (`src/financas/investimentosLogica.ts::titulo`, `::detalhe`). Tapping a row opens the alias: "Salvar"
  (`src/financas/api.ts::apelidar`; disabled while the text is empty or over 80 characters, `src/financas/investimentosLogica.ts::apelidoValido`) and, for a holding
  that has one, "Tirar apelido" (`src/financas/api.ts::tirarApelido`). The holding goes in the body of the request, never in the
  address. A saved alias shows at once with "vale depois do Aplicar" until an apply publishes it as the name
  (`src/financas/investimentosLogica.ts::esperaAplicar`), and the open form shows "Nome publicado: ..." meanwhile. A refusal of the server shows in
  the form with the text kept. A write calls `aoGravar` like the Categorias, so "Há edições não aplicadas"
  shows without reloading; the list re-reads after each write and when an apply ends, like the
  Categorias (`src/financas/leitura.ts::useLeitura`). No active holding shows
  "Nenhum investimento ativo."; a failed read offers "Tentar de novo".
- Categorias: the person's rules (pattern in the description to subcategory) and dictionary (subcategory,
  category, type), one list at a time behind two tabs at the top, each with its count (df-hncv6: "Categorias"
  first and open by default, then "Regras", so nobody scrolls through the rules to reach the categories;
  `src/financas/Categorias.tsx::DaPessoa`). Tapping a row opens its form; "Adicionar categoria" / "Adicionar regra", above
  the list, opens an empty one right under it. Create, change and delete (`src/financas/api.ts::salvarCategoria`, `::apagarCategoria`,
  `::salvarRegra`, `::apagarRegra`); delete does not ask: the row hides and the
  [Desfazer](casa.telasNinho.comumTelas.md) notice ("Regra apagada: <padrão>") brings it back; the request goes when the notice
  ends (df-d0b9v; the hidden rows live above the sections, `src/financas/Categorias.tsx::useApagarDepois`, so a re-read after an
  Aplicar does not show them again), and a refusal then brings the row back with "Não foi possível apagar: …" in its section. A refusal of the server (422, 409, 404) shows in the form with the
  row kept. Saving a rule shows what it does to the published transactions
  (`src/financas/efeito.ts::textoEfeito`); null effect (no published table) shows nothing. An empty list
  is the normal state of a new person ("Nenhuma categoria ainda.", "Nenhuma regra ainda."). A write
  changes the edits' version, so `Categorias` calls `aoGravar` and `Transacoes` re-reads
  the edits (`gravacoes`): "Há edições não aplicadas" shows without reloading. The lists re-read after
  each write and when an apply ends (`src/financas/Categorias.tsx::Categorias`, `::Secao`).
- Bancos: the bank connections of who is in (`src/financas/Bancos.tsx::Bancos`, df-qrc49.9; the routes are
  `GET /api/financas/bancos`, `PUT …/{numero}/parado`, `PUT …/{numero}/conexao`, `GET …/{numero}/pluggy` and `DELETE …/{numero}`, `docs/architecture-v2/published-tables.md`).
  One card per connection: the bank (or "Banco novo" while no fetch brought its accounts), the state in words
  (`src/financas/bancosLogica.ts::rotuloDoEstado`: "Atualizado", "Parado há N dias", "Precisa reconectar", "Esperando a
  primeira coleta"), when it last brought data and its accounts. Who connected it has "Sei que está parado" on a
  stopped one (`::ofereceParado`; the mark silences the notice and the dot) and "Desconectar", two taps
  ([Comum às telas](casa.telasNinho.comumTelas.md), "Two taps"): the server deletes the connection at Pluggy and it leaves the
  fetch. The admin sees everybody's, each with whose it is, and says whose each account is (df-qrc49.11, only he:
  `GET` and `PUT /api/admin/contas`, `src/financas/api.ts::lerDonos`, `::marcarDono`, the account in the body, never in
  the path): a select of the people of the house on each account of a bank, where choosing who connected the bank takes
  the mark away, and a card "Contas sem banco" with the published accounts no connection brought
  (`src/financas/bancosLogica.ts::semBanco`): the select of one whose bank somebody connected and then disconnected works the
  same way (`pessoa_do_item`), and only an account nobody connected also has "Sem dono". When that read fails (503 while
  `dim_account` is not published) the part stays up without the selects and says so: Conectar um banco does not depend on it. The change is an edit: while the route says
  `pendente`, the part says "Há trocas de dono não aplicadas." (the notice comes from the route, so it survives a
  reload or another device; contract: [edits](../architecture-v2/edits.md), "The owner of each account"). Anyone else reads "De <name>" on an account of
  theirs that the admin gave to another person, and never asks that route. Each write re-reads the list; a
  refusal stays on the bank's card. No connection: one sentence. Nothing here goes through the Aplicar, and the
  "Ver as finanças de" choice does not change it, so the card that says whose data is on screen is not shown there
  (`Financas.tsx::Financas`, `comCartaoDeQuem`). A write the server refuses re-reads the list too: a bank disconnected on another device leaves it. The dot of the Ajustes is the server's `atencao`, read by the
  module shell on mount, after an apply and on leaving the part, and by the part itself while open
  (`Financas.tsx::Financas`, like the Conferência's). Tests: `src/financas/Bancos.test.tsx`, `bancosLogica.test.ts`
  and `e2e/bancos.spec.ts` (a fake route: the `finance_demo` has no connection).
  Under the list, "Conectar um banco" (`src/financas/ConectarBanco.tsx::ConectarBanco`, rules in `src/financas/conectar.ts`, df-qrc49.10):
  the tap asks `POST /api/financas/bancos/token` and opens Pluggy Connect with the Meu Pluggy connector alone
  (`::abrirConnect`; the package `pluggy-connect-sdk` is its own chunk, fetched at the first tap). The id of the connection
  Connect created goes to `POST /api/financas/bancos` (`::registrar`: a 425 waits and asks again, up to `TENTATIVAS`), the
  list is re-read, and the run the server asked for is followed by the apply's follower (`aplicar.ts::Aplicador`, nothing kept on the
  device) until it ends, when the list is re-read again and the other parts are told (`aoColetar`). The words: "Guardando o
  banco…", "Banco conectado. Buscando os dados…", "Banco conectado." ("reconectado" when the server swapped an old
  connection of the same accounts: reconnecting is this same button), "Os dados entram na próxima coleta." when no run
  was asked or it failed; a refusal of the server in its own words. A bank the server still does not take after every try (425) keeps its id in memory
  and the button becomes "Tentar de novo", so no second connection is made at Pluggy. Closing Connect without connecting changes
  nothing, and leaving the part while the bank is being kept follows no run.
  **On a phone the bank's login leaves the page and comes back to it reloaded, with `?itemId=` in the address**, and Connect
  says nothing (seen live, df-qrc49.1): the token carries the address to come back to (`conectar.ts::enderecoDeRetorno`, HTTPS only), the
  shell sees the return on load (`conectar.ts::voltouDoBanco`), opens Finanças on Bancos and takes the id out of the address
  (`src/App.tsx::App`), and the part registers it once (`conectar.ts::tomarItemDaVolta`). What is not a UUID there is ignored. The id
  lives only in memory until the request: never shown, never kept by the screen. That address is asked to the server, which cuts
  the id out of its access log ([Núcleo do servidor](casa.ninho.servidor.md)); whether the browser's own history keeps it was not checked. Not checked: an Android WebView, where the
  return may open the browser, and a PC over HTTPS, where the token also carries the address to come back to. Tests: `ConectarBanco.test.tsx` (a fake Connect), `conectar.test.ts`, and the return in `e2e/bancos.spec.ts`.
  Each bank of the person has "Atualizar agora" (`src/financas/AtualizarBanco.tsx::AtualizarBanco`, df-qrc49.13): a link that opens, in
  another tab, the server's address for the bank's page at Meu Pluggy, where she refreshes it. Meanwhile the screen asks for the
  conditional fetch every 20 s for up to 5 minutes (`src/financas/atualizar.ts::Espera`, `PAUSA`, `PRAZO`) and ends when the bank says an
  update that is not the one from before the tap: "Atualizado.", "Nada novo chegou.", "Atualiza na próxima coleta." (the pipeline
  was busy to the end) or "A coleta falhou.". Under it, "Colar o link do Meu Pluggy": the link of this bank's page there, pasted
  once and kept by the server (the screen only knows whether there is one); without it the button opens Meu Pluggy's start.
  Tests: `atualizar.test.ts`, `Bancos.test.tsx`, `e2e/bancos.spec.ts`. Not checked: the real page of Meu Pluggy opened from prod.
- Conferência: the balance check (`src/financas/Conferencia.tsx::Conferencia`, rules in
  `src/financas/conferenciaLogica.ts::montarConferencia`, ported from the PC app's, deleted in df-8x0m.23.61). The summary (each account's accumulated difference, the suspects
  outside any interval) sits beside the list of intervals between collections, the ones that do not close
  first; opening one shows its difference, variation, sum of entries, suspects and the explanation of the
  difference, which can be marked (the reason) or undone for an interval that does not close
  (`src/financas/api.ts::Explicacao`, `::lerConferencia`, `::explicar`, `::desfazerExplicacao`). The person's
  marks come from the server (`explicacoes`) and win over the table's `explicacao`; what the next Aplicar
  does to a mark is `src/financas/conferenciaLogica.ts::faltaDaMarca`: `aplicar` ("Vale depois do Aplicar."), `desfeita` (undone while the
  table still says explicado: it stops counting after the Aplicar) and `mudou` (the interval's difference is
  no longer the mark's, beyond the pipeline's 0.005, so it is not accepted: undo and mark again). A write
  calls `aoGravar` like the Categorias, so "Há edições não aplicadas" shows without reloading, and focus goes
  to the explanation block. Each missing table has its own message (`src/financas/conferenciaLogica.ts::SEM_CONFERENCIA`, `::SEM_SUSPEITOS`);
  no interval at all says "Nenhum intervalo ainda.". Reads are numbered: an older answer arriving late does not
  win; a failed read offers "Tentar de novo".
- The accumulated difference (df-fjyxz, Lucas 2026-12-14) is the sum of the account's intervals minus the
  `explicado` ones, to the cent (`src/financas/conferenciaLogica.ts::contasAtuais`); the table's
  `diferenca_acumulada` sums them all and is not used. Beyond `::TOLERANCIA` (R$ 1,00, the pipeline's
  `conferencia_saldo.py::TOLERANCIA`: the intervals that close add a few cents of yield, so at the cent it would
  never be zero) the number is in the error colour, and the module tells the shell (`alertar('conferencia', …)`
  from `src/financas/Financas.tsx::Financas`, through `src/financas/conferenciaLogica.ts::temDiferenca`) so the gear and the Conferência entry of the
  Ajustes get the red dot ([Casca](casa.telasNinho.casca.md), "Ajustes"). That read is always of who is in, not of
  the admin's "De quem": Finanças reads it on mount, on leaving the Conferência and when an apply ends; while the
  Conferência is open it says it itself after each of its reads (`aoLer`, only with the data of who is in), so the
  route is not read twice. A failed read lights nothing.
- Layout of the Conferência: the content uses `max-w-[1100px]` (the other parts `480px`,
  `Financas.tsx::LARGURA`) and two columns from `lg` (1024 px), the open interval (sticky, under the header)
  beside the list; the header stays at 480 px in every part, so nothing in it moves when the part changes.
  The open interval stops just under the sticky header, whose height changes with the part (`--cabecalho`,
  df-j54dc), and its height leaves out the card that says whose data it is, when there is one (`--de-quem`); both are measured heights set by
  `Financas.tsx::Financas`, so with the page at the top it still ends above the bar of modules.
  On a phone it is one column: the open interval takes the list's place (page back to the top, focus on
  "Conferência"), and going back puts the focus on that interval in the list. On the wide layout opening an
  interval neither scrolls the page nor takes the focus out of the list.
- O que mudou (df-1jt6e): every change of the person's categories, corrections and account owners, newest first,
  one sentence each from the before to the after, with the day, the time and who made it
  (`src/financas/Historico.tsx::Historico`, texts in `src/financas/historicoLogica.ts::frase`, `::autorDe`); nothing in it is
  edited. The rows nobody owns get a sentence instead (they have no edits). Tests: `src/financas/Historico.test.tsx`,
  `historicoLogica.test.ts` and the end of `e2e/tela.spec.ts` "nas Categorias, cria, muda e apaga…" (the real server).
- Extratos: the person sends the PDF of the current-account statement, sees the ones sent and the progress of
  the `refazer` job, the apply's (`src/financas/Extratos.tsx::Extratos`, texts and rules in
  `src/financas/extratosLogica.ts::enviarExtrato`, `::jobDe`, `::textoJob`). The file picker is the system's
  (`input type=file`, `accept="application/pdf"`) opened by a 44 px button, "Escolher PDF". The PDF goes raw
  (`src/financas/api.ts::enviarPdf`: body the PDF, `Content-Type: application/pdf`, the file name in `?nome=`,
  no multipart; `src/pedido.ts::pedir` sends a `Blob` as it is). While it goes the button is disabled
  ("Enviando…") and a second pick is ignored. Each refusal shows the server's text: 409, 413, 415 and 422 as
  "Extrato recusado: …", a 502 as the server's text (the PDF is kept, the job was not asked), anything else
  as "Não foi possível enviar o extrato: …". An accepted upload (201) always has `execucao`, the run to follow; after
  the 502 the screen shows "Pedir o job" (`POST /extratos/job`), and a refusal of that one its text beside it. The list of
  what was sent (newest first, the person's own) shows the PDF's period, the file name, the size and when it
  went (Brasília time), and re-reads when the job ends; the job ending calls `aoTerminar`, so the Conferência
  re-reads.
- Part switch: the row of the daily parts (`src/partes.tsx::LinhaDePartes`) scrolls sideways when it does not
  fit (320 px), without a visible scrollbar, each target 44 px high, the open part scrolled into view when
  the screen opens or the part changes. The header stays sticky on the phone, three rows as before.
- The month switcher of the Resumo (`src/financas/Mes.tsx::SeletorDeMes`, df-ynlyt): two arrows and, between them, a button with
  the month ("junho de 2026") or the period ("mar – jun 2026", `src/financas/formato.ts::rotuloPeriodo`). The button
  opens a grid of months by year, newest year first, where only the months `GET /api/financas/meses` returns can be
  tapped. The first tap only marks one month and the second picks the period between the two, in either
  order, and closes the grid (the same month twice, or closing the grid after the first tap, picks one month, and
  the Resumo is read once, for the choice). The button again,
  or the phone's back, closes the grid, and the focus goes back to the button. Going back to today's month (above)
  mounts the switcher again, closed. An
  arrow, or a finger sliding sideways over the row (`src/financas/Mes.tsx::sentidoDoGesto`: 40 px, flatter than tall; to the left is the
  next month), takes one step (`src/financas/filtro.ts::andar`): one month moves to the neighbour that exists
  (`::vizinho`), and a period only grows, backwards by its first month and forwards by its last. If the read of the
  months fails there is no grid and a step is one calendar month.
- The filters of the Transações are applied on the device over all the rows loaded, and all sit in the panel the
  "Filtros" button opens (df-65be2, asked by Lucas on 2026-12-14): the search (description, ignoring case and accents),
  the period "De" and "Até" (both ends included, either one alone), Categoria, Banco (the `banco` of each row, the
  `institution` of its account; a row with none is "(sem banco)") Tipo de conta and, last, the checkbox "Só não revisadas", each the full width so its text is
  never cut. The button counts the chosen ones, the period as one ("Filtros (2)"; `src/financas/filtro.ts::escolhidosEm`),
  and "Limpar filtros" shows in the panel while one is chosen. Beside the button, "N transações" counts what the filters
  show (`src/financas/filtro.ts::filtrar`, `::categoriasDe`, `::bancosDe`, `::contasDe`).
- "Há edições não aplicadas" shows while the edits are pending, nothing is applying and no apply error
  shows (`src/financas/Transacoes.tsx::Transacoes`).
- "Aplicar" asks the server for the job and follows it until it ends (`src/financas/aplicar.ts::Aplicador`). Behind
  another run (a fetch), it waits in the engine's queue starts by itself when that run ends, and the notice says it is waiting
  (`::textoAndamento`, df-1ngo6).
- Client of `/api/financas`: `src/financas/api.ts`, `::lerTransacoes`, `::lerMeses`, `::lerResumo` to `::andamento`. Money arrives in reais as a JSON number
  and is rounded only on screen (`src/financas/api.ts::Transacao`, `::Resumo`, `src/financas/formato.ts`).
- It has its own loading, not `useDados`; it uses `pedir`, `Logo` and `Esqueleto` from
  [Comum às telas](casa.telasNinho.comumTelas.md). It covers what the PC Finanças app (deleted, df-8x0m.23.61) did
  (df-8x0m.23.19).
- **Without a network each part shows its local copy** (df-4x4ht.15, [Cópia local e fila](casa.appCelular.copiaLocal.md);
  contract: [mobile-client](../architecture-v2/mobile-client.md), "What each screen does without a network"). Every
  read that fills a part goes through `src/financas/leitura.ts::lerGuardando` (the wait for new data after "Atualizar
  agora", in `src/financas/AtualizarBanco.tsx`, asks the server alone): what the server answers is kept on the
  device, in the store of who logged in (`src/financas/leitura.ts::DonoDaCopia`, given by `src/financas/Financas.tsx::Financas`), and when the
  server does not answer (no network, a 5xx, or 4 s of silence once there is a copy) the read returns the copy. An
  answer that comes after the 4 s still goes to the copy, dated when its request left, unless the copy is newer than
  that or the screen changed it meanwhile. Then a part that reads with `useLeitura`, and the list of
  statements, show it in place of the copy (also when the device could not write it), if no other read nor change of the screen came first (`lerGuardando`'s
  `tardia`, df-4x4ht.16): on a slow network the part does not stay on the copy. The other readers (the pipeline
  notices, the months, the dots) show it at the next opening. The
  parts that read with `src/financas/leitura.ts::useLeitura` say where the read is kept (`src/financas/api.ts::COPIA`) and get back `daCopia`
  and `lidaEm`: that the value on screen is the device's, and when it left the server. The pipeline notices
  (`src/financas/Avisos.tsx::Avisos`), the list of statements (`src/financas/Extratos.tsx::Extratos`) and the months
  and the two dots of the Ajustes (`src/financas/Financas.tsx::Financas`) call `lerGuardando` themselves. A part never
  opened on this device has no copy and shows the error it always showed, with "Tentar de novo"; a refusal of the
  server (a 403, a 422) never falls to the copy. Nothing of Finanças enters the queue. In a browser that keeps nothing
  (`src/guarda/leitura.ts::podeGuardar`) the reads go only to the server.
- **Without a network a part only reads, and says so** (df-4x4ht.16). A part is on the copy when one of its reads
  came from the copy (`daCopia`) or the shell knows the server is not answering (`src/guarda/rede.ts::useSemRede`,
  the "Sem rede" of the header): `src/financas/leitura.ts::useLeitura` gives the two as `soCopia`, and the list of
  statements, which reads by itself, works it out the same way (`src/financas/Extratos.tsx::Extratos`). The part then
  shows, above what it read, `src/financas/AvisoDaCopia.tsx::AvisoDaCopia`: "O ninho não respondeu: você vê o que este
  aparelho leu em DD/MM às HH:MM. Mudar, enviar e aplicar pedem rede." (`src/financas/deQuem.ts::avisoDaCopia`; a
  part with two reads says the older time), with "Tentar de novo", which asks its reads again and leaves the part on
  screen with what the person has open (`useLeitura`'s `reler`; the button is off until the read ends: an answer or,
  with a copy, the 4 s). What writes is off
  the way the admin's read-only view already had it: the rows of Transações and Investimentos are not buttons, and
  "Aplicar", the retry of a failed apply, the forms of Categorias, the explanations and decisions of the Conferência
  and the nickname of a holding are not offered. The band of pending edits says why it has no button: "Há edições
  não aplicadas. Aplicar pede rede.". Nothing new opens, and what the person had open stays open (the open row of
  Transações and the selection, the nickname of a holding, a form of Categorias, the reason of an explanation): the
  request with no answer that lights "Sem rede" is often that editor's own save, and it is there that the failure
  shows, with what was typed. What has no read-only
  form is disabled: "Desfazer" of a batch, "Escolher PDF" and "Pedir o job" in Extratos, and in Bancos the owner of
  an account, the switch, the removal, "Conectar um banco", "Atualizar agora" (a disabled button in place of the
  link to MeuPluggy) and the form of its link. An apply already running keeps being followed: it only reads. The
  fetch check (`POST /coleta`) is not asked while the shell knows there is no network, at the opening or when the
  app comes back to the front: the request would hang, and hold back the check of the return. When the
  shell's notice goes off (`src/financas/leitura.ts::useRede`, its `voltas`), the check is asked and every mounted
  part, the months, the dots and the pipeline notices read again in the background: everything turns back on with
  no tap. A return less than 10 s after the last counted one does not count (`src/financas/leitura.ts::ENTRE_VOLTAS`):
  the re-read of a return can itself light and clear the notice (below, "Known traps"), and each return would ask
  for the next. In the Conferência side by side (PC) the notice sits above the list, so the open interval, which
  follows the scroll, starts at the top and fits above the bar.

## Rules and invariants

- After a write, the part does not show the copy, which is from before the write, until the server answers a read:
  with no answer the re-read is a failed one, and the part shows the error it showed before the copy existed, on
  "Tentar de novo" too (`useLeitura`'s `carregar(true)`, and the list of `src/financas/Extratos.tsx::Extratos`
  after a send or a job). A background re-read with no write pending, after an apply or a collect, shows the copy;
  so does the part opened again.
- The key of a copy is the route with what the read asks for, whose data and which period
  (`src/financas/api.ts::COPIA`): what the admin read looking at another person's data stays under another key, in
  the admin's own store, and never shows as his; each period of the Resumo is its own copy.
- The copy holds what the server answered as it came: the Conferência assembles its view from it
  (`src/financas/Conferencia.tsx::Conferencia`), and the Conferência dot of the Ajustes reads and writes the same copy
  (`COPIA.conferencia`). The Bancos part reads three routes in one go and keeps them as one value
  (`COPIA.bancos`), and the Bancos dot reads and writes that same value (`src/financas/Bancos.tsx::lerDeQuemEntrou`):
  without a network the dot and the part say the same.
- A change the screen makes to a read value without re-reading (the "Revisado" mark, `useLeitura`'s `alterar`) is
  made on the copy too, which keeps the read time it had.

- One apply never becomes two: `iniciar` and `retomar` return `null` while one is running
  (`src/financas/aplicar.ts::Aplicador`), and a follow error retries the same id (its `aoFalhar`,
  called by `seguir`). A screen that leaves with the request of `iniciar` still on its way is not followed: the
  id is kept for the `retomar` of the next one (df-4x4ht.16).
- A request whose answer was lost does not become two either: "Tentar de novo" asks again and the
  server answers the run already going when it gives the same, or the one it queued while that has not
  started, which the screen follows ([Finanças no ninho](casa.ninho.financasNinho.md), df-8x0m.23.57, df-6p3iu).
- The run id is kept in `localStorage` (`ninho.aplicar.run_id`) until the end, so a reloaded page
  resumes it (`src/financas/Transacoes.tsx::Transacoes`, `src/financas/aplicar.ts::guardaLocal`).
- The `refazer` job the upload asks for is followed like the apply, by the same class: the upload hands the run it got to
  `Aplicador.seguirPedida` (no second request), "Pedir o job" uses `iniciar`, and the id is kept in
  `localStorage` (`ninho.extrato.run_id`), so a reloaded page resumes it (`src/financas/Extratos.tsx::Extratos`).
  Leaving the part stops following (the run goes on on the server); coming back resumes.
- A 401 stops following (no retry without a session); a 404 or 422 forgets the id
  (`src/financas/aplicar.ts::desconhecida`, `::semSessao`). Switching to another module does not stop it: the screen stays
  mounted (`src/App.tsx::App`). Logging out or losing the session stops following; the id stays,
  and the run goes on on the server (`src/financas/Transacoes.tsx::Transacoes`, `src/financas/aplicar.ts::Fim`).

## How to run and test

`npm test` runs `src/financas/{api,aplicar,avisos,coleta,conferencia,deQuem,efeito,extratos,filtro,formato}.test.ts` and the
component tests `src/financas/{Linha,Transacoes,Resumo,Conferencia,leitura}.test.tsx` (`leitura.test.tsx` has the local copy, over a
fake IndexedDB: the read with no answer shows the copy and says from when, another person's or another period's
copy never shows, no copy is the old error, a read answered in time rewrites the copy and a late one only an older
copy the screen did not change, and then takes the copy's place on screen, the return of the network that re-reads
once and not again within `ENTRE_VOLTAS`, the re-read after a write that gets no answer shows the error; `Bancos.test.tsx` and
`Extratos.test.tsx` have that last case on the screen; save, refused save and undo of a row; the three exclusive
apply notices, the failed run, the apply that never started, resuming the kept run id, the read-only person; the day
headers and their sums, the held finger, the finger that scrolls, Android's context menu, the batch,
its undo, the batch and the undo that stop halfway; all months drawn 40 at a time as the list nears the end, and the
panel with search, period, bank and the count), with
`src/financas/lote.test.ts` for the rules; browser tests
`e2e/tela.spec.ts` from "abre sempre no Resumo do mês de hoje…" to "o seletor de mês só oferece…" (all months and the scroll, Resumo and its detail, empty month, share, retry and stale answer, the filters' panel, month switcher) and "corrige a categoria de uma transação…" (correct, apply, see the new category), "nas Transações, cada dia tem a sua soma…" (the first day's sum against the route, a held mouse button turns the selection on, two rows change and the undo leaves the server's corrections as they were) and `e2e/entrar.spec.ts`
"depois de sair com um aplicar em curso…" (after Sair nothing asks about the run); the fetch check is `e2e/financas.spec.ts` (the request and the run served with `page.route`: the run followed and the Resumo re-read with its card still in the page, the module switched in the middle, the floor with no run, the old data with the word under the alert, the busy pipeline; the other specs hit the real route, where the demo has no bank and the run ends skipped in a second, except the two that count the follow requests, which serve it with `e2e/financas.ts::semColeta`); the notice ones are `e2e/tela.spec.ts` "…aviso do pipeline…", "os avisos do pipeline que não leem…" and "sem rodada boa há mais de um dia…" (the real route after `finance_demo`, which leaves nothing pending, and `page.route` for a pending one); the Extratos ones are `e2e/tela.spec.ts` "nos Extratos…": the first sends a made-up PDF (made in the test, with the agency and account of the demo's bank account) to the real server, sees its row and the job `refazer` finish, and sends it again to see the 409; the others serve a run queued behind another and the 502 with `page.route`. What stays unproven until prod: the real statement layout, the size limit and the system file picker on the phone. The Conferência ones are `e2e/tela.spec.ts` "na Conferência…" and "as três partes de uso diário ficam…" (finance_demo publishes no intervals, so they serve the tables with `page.route`, except the empty-table one, which uses the real routes). "De quem" is `e2e/dequem.spec.ts`: the admin picks another person and the Transações and the Resumo become hers
(in the skeleton she has no account, so both are empty, and every read carries her id), reloading keeps the choice,
"Sem dono", an id nobody has, the read-only parts (her reads served with `page.route` so there are rows to show, and
no request other than a GET and the fetch check; each part shows data only her reads have, and the admin's failed apply kept in
`localStorage` is not asked about until he goes back to himself), a late month list of a person already left, and
someone who is not admin (`/api/eu` served without the mark) with `?pessoa=`
typed in the address. Without a network, with the service worker on: `npm run build && npx playwright test
e2e/semrede-financas.spec.ts` opens the eight parts, cuts the network, reloads, and each part shows what it showed
under the notice of the copy, less what only a network offers; a month of the Resumo never opened shows the error;
the months of the grid and the two dots of the Ajustes come back from the copy too; and, with an edit waiting to be
applied, no "Aplicar", no row to tap, no "Adicionar categoria", "Escolher PDF" and "Conectar um banco" disabled and
no fetch check asked, until the network returns and all of it is back without a reload (the contract's "Check");
a nickname and a new category whose save drops with the network stay open with the error and what was typed; and a
route that breaks with a bare 500 at every request does not make the screen re-read without end. Commands: [commands.md, "The ninho screen"](../commands.md).

## Known traps

- The browser test applies on a scratch copy after `finance_demo` (`playwright.config.ts:51-53`);
  never against prod data.
- A read that was on its way when the person marked rows "Revisado" writes the server's older answer to the local
  copy; the read is asked again (df-1xv0d) and its answer corrects the copy. When the network drops between the two,
  the copy, and the screen that then shows it, lack the mark until the next answered read; the server has it.
- The copy of the Bancos part is what its three reads answered last, and the Bancos dot rewrites it at every
  opening of Finanças: when the owners' read fails there (`/api/admin/contas`, a 503 while the table is not
  published), the copy loses the owners it had, and without a network the admin sees "Não foi possível carregar de
  quem é cada conta", as the part with a network would show at that moment.
- The part opened again after a write whose re-read got no answer shows the copy from before the write, with no
  error: only the notice that it is a copy says so (`src/financas/AvisoDaCopia.tsx::AvisoDaCopia`).
- The parts turn read-only with the shell's "Sem rede", which any request of ninho with no answer lights, a bare
  500 of another screen's route included ([Cópia local e fila](casa.appCelular.copiaLocal.md), "Known traps"), and
  which only an answered request turns off: with Tailscale back on and ninho in front, no event says so, and
  "Tentar de novo" in the notice is the way out.
- A Finanças route that breaks with a bare 500 at every request, answered before the others, lights "Sem rede" at
  each read and the next answer clears it. `ENTRE_VOLTAS` keeps that from becoming an endless re-read (one re-read
  and one more `POST /coleta`, then nothing), and the price is the network that drops and returns twice within
  10 s: the second return re-reads nothing, and a part that fell to the copy in between stays on it until "Tentar
  de novo" or the next background re-read.
- Nothing removes a copy: each period of the Resumo ever opened, and each person the admin looked at, stays in the
  store of who logged in.

## Who it talks to

| Arrow | Contract |
| --- | --- |
| [Casca](casa.telasNinho.casca.md) → Finanças: mounts the screen (`arquitetura/componentes-telas.c4::cascaHoje->financasTelasHoje`) | none; TS import |
| Finanças → [Finanças no ninho](casa.ninho.financasNinho.md) (`/api/financas`), the router the [ninho server](casa.ninho.servidor.md) mounts (`arquitetura/componentes-telas.c4::financasTelasHoje->financasNinhoHoje`) | [server-modules](../architecture-v2/server-modules.md); corrections: [edits](../architecture-v2/edits.md); the run: [engine-interface](../architecture-v2/engine-interface.md) |
| Finanças → Comum às telas (TS import) | none |
| Finanças → [Cópia local e fila](casa.appCelular.copiaLocal.md): each read keeps and reads its copy (`src/financas/leitura.ts::lerGuardando`), and a part asks whether there is a network to turn off what writes (`src/financas/leitura.ts::useRede`; `arquitetura/componentes-telas.c4::financasTelasHoje->copiaLocalHoje`) | [mobile-client](../architecture-v2/mobile-client.md) |

Target (`financasTelasAlvo`): the same arrow to the finance module
(`arquitetura/componentes-alvo.c4::financasTelasAlvo->financasNinhoAlvo`); it covers what the deleted PC Finanças app had (df-8x0m.23.19).
