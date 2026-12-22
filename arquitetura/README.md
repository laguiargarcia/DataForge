# Arquitetura (C4 em LikeC4)

Desenhos C4 do sistema, em texto, versionados aqui. Fonte do conteúdo: `docs/architecture-v2/README.md` (as quatro peças), os contratos de
`docs/architecture-v2/`, o código citado e os beads. As vistas, por arquivo de modelo:

| Vista | Arquivo | O que mostra |
| --- | --- | --- |
| `hoje-contexto`, `hoje-conteineres` | `hoje.c4` | O que roda em prod hoje. Muda quando a prod muda. |
| `hoje-componentes-dataforge`, `-ninho`, `-telas`, `-pipeline` | `componentes-<conteiner>.c4` | Os componentes de cada contêiner de hoje (nível 3), com as setas conferidas no código (abaixo). |
| `alvo-contexto`, `alvo-conteineres` | `alvo.c4` | O alvo v2 (quatro peças). As marcas `novo`, `muda` e `sai` dizem o que difere de hoje (abaixo). |
| `alvo-componentes-dataforge`, `-servidor`, `-app-celular`, `-pipeline` | `componentes-alvo.c4` | Os componentes do alvo nos contêineres que ficam: os de hoje, sem marca, e o que ainda muda, com marca (abaixo). |
| `index` | `alvo.c4` | Só os dois sistemas, hoje e alvo, como entrada. |
| `fluxo-*` | `fluxos.c4` | Os fluxos principais de hoje, passo a passo, cada um ligado ao seu teste de ponta a ponta (abaixo). |
| `implantacao` | `implantacao.c4` | Onde roda cada contêiner de hoje: o PC da casa (prod nativa no Windows, dev no WSL do mesmo PC), o CI no GitHub Actions (Ubuntu e Windows) e o celular. Fonte: docs/commands.md ("Setup"); rótulos genéricos, nenhum caminho real. As setas da vista são as da implantação (deploy, push); as dos contêineres ficam nas vistas deles. |

## Servido pela prod (df-8x0m.23.42)

A tag `#servidoPelaProd` vai nos menores elementos (não nas instâncias de implantação) que uma tela
ou a API leem e que rodam na prod do Windows, no hoje e no alvo: os componentes que servem ou leem
(API do DataForge, rotas do ninho), os componentes de front que chamam um
servidor e os bancos que uma tela mostra; não os contêineres inteiros, para que um bead da CLI ou do
motor não seja cobrado. Fechar um bead com `c4:` de um elemento marcado, de um descendente dele, ou de
um contêiner que tem um marcado dentro (o topo, `casaHoje`/`casaAlvo`, não desce) pede
`Servido pela prod:` com o comando e o status no `--reason` (hook `scripts/beads/check.py`,
`docs/bead-check.md`; regra df-p0pu do CLAUDE.md). Quem cria ou muda um elemento que uma tela ou a
API leem e roda no Windows põe a tag; ela vem junto das outras, no começo do corpo
(`#muda #servidoPelaProd`).

## Regras do desenho

1. A seta vai de quem inicia a ação para quem é chamado (C4), não no sentido do dado (decisão do
   dono, 2026-11-27, df-8x0m.23.33).
2. `-[leitura]->` marca uma relação só de leitura; ela aparece pontilhada.
3. Cada aresta de vista se lê pelo que mostra. A vista junta numa aresta só as relações entre os
   descendentes de dois nós; com títulos diferentes ela sai `[...]`, ou com um dos títulos e sem os
   outros, e com kinds diferentes sai com um deles (a `leitura` junto de setas comuns deixa a
   aresta pontilhada). Por isso as relações juntadas têm todas o mesmo título, ou o título vem de
   uma seta direta entre os dois nós (no hoje, a seta de contêiner da regra 5), ou da própria vista
   (`include pessoa -> sistema with { title '...' }`, como nas vistas de contexto); e têm todas o
   mesmo kind, que nem a seta direta nem o título da vista mudam: quando a diferença é de verdade,
   a vista exclui a relação que destoa (`exclude a.filho -> b`). Cobrada: `modelo.py conferir`
   (no CI) sai 1 com a vista e o par de cada aresta que mostra `[...]`, que mostra um só de vários
   títulos juntados ou que junta kinds diferentes (df-8x0m.23.47.12). O export não guarda as
   regras da vista, então o título dado pela vista se reconhece por não ser o de nenhuma relação
   juntada: um título da vista igual a um deles falha como se o LikeC4 o tivesse escolhido; dê um
   título próprio. Uma aresta sem rótulo que junta títulos diferentes falha também: sai sem título
   e esconde os juntados, que a mensagem cita (df-w7nk). A cor também (df-8x0m.23.47.17): uma
   aresta que junta setas de marcas diferentes (`#novo`, `#muda`, `#sai`, sem marca) tem a cor da
   seta direta entre os dois nós (sem marca, `gray`) ou, sem seta direta, uma dada pela vista. As
   regras de tag da vista, na ordem `novo`, `muda`, `sai`, dão à aresta a cor da última marca que
   alguma juntada tem; o export não guarda as regras, então a cor dada pela vista se reconhece por
   não ser essa. A cor de cada marca vem da tag em `spec.c4`, que tem de ser a mesma das regras de
   tag das vistas. Os passos de uma vista dinâmica ficam fora: cada um tem o próprio título.
4. Cada caixa, seta e rótulo tem fonte conferível: código (o arquivo em `metadata codigo`; a linha
   nas notas do bead), doc ou bead; o que ainda falta cita o bead.
5. No hoje, um par de nós da vista `hoje-conteineres` (contêiner, banco, pessoa ou sistema de fora)
   tem seta direta em `hoje.c4` só quando mais de uma seta de componente liga os descendentes dos
   dois, contando as que a vista exclui (df-8x0m.23.47.13). A seta direta é o resumo que a vista
   mostra, e o título dela diz o que todas as juntadas fazem. Com uma só seta de componente no par,
   não há seta direta: o rótulo é o título dela, que diz também o que o contêiner faz ali. Assim
   cada fato tem uma fonte, a seta de componente com o seu `codigo`, e não há um segundo título que
   fica velho quando ela muda. Mudou, acrescentou ou tirou uma seta de componente entre contêineres,
   confira o resumo do par (ou crie ou apague a seta direta). O alvo guarda as suas setas de
   contêiner: nele o nível de contêiner é o próprio plano, e as marcas `novo`, `muda` e `sai` moram ali.
   Cobrada: `modelo.py conferir` sai 1 com uma seta direta sobre uma seta de componente só, com uma
   seta direta sem seta de componente quando uma das pontas tem componentes (a seta vai do componente
   que age, ou para ele), e com um par de várias sem seta direta cuja aresta mostra o título de uma
   delas (df-8x0m.23.47.21).

## Marcas do alvo (df-8x0m.23.37)

Todo elemento ou seta de `alvo.c4` que difere de `hoje.c4` leva uma marca só, e o bead aberto da
mudança em `metadata` (um id ou uma lista):

| Marca | Quer dizer | Cor nas vistas do alvo |
| --- | --- | --- |
| `#novo` | ainda não existe | verde, borda tracejada |
| `#muda` | existe e vai mudar | âmbar |
| `#sai` | existe hoje e vai sumir; fica no alvo, marcado | vermelho, borda pontilhada |

```
servidorAlvo = conteiner 'Servidor da casa (ninho)' {
  #muda
  metadata {
    bead ['df-8x0m.23.19', 'df-8x0m.23.21']
  }
}
```

Sem marca: já roda em prod como está. Toda caixa e toda seta de hoje tem par no alvo (df-xcs17), e a que
vai sumir leva `#sai`. O que um par sem marca pode ter de diferente:

- **Pode:** a descrição de uma pessoa, do sistema, de um contêiner ou de um banco; o título e a tecnologia
  de um contêiner ou de um banco (`ninho.db` é o Banco do app); o título e o `codigo` de uma seta entre
  contêineres, bancos, pessoas e sistemas, que no hoje pode estar só nas setas de componente do par
  (Regras do desenho, 5). O alvo escreve esses textos com as palavras dos contratos. Só as palavras podem diferir: um
  fato que ainda vai mudar leva marca também ali.
- **Não pode:** o título, a descrição, a tecnologia e o `codigo` de um componente; e uma seta com ponta em
  componente (o título, o `codigo`, o kind e ela existir). Uma diferença dessas sem marca é o alvo atrasado: quem
  muda a caixa ou a seta de hoje muda a do alvo na mesma mudança.

O `marcas.py` cobra as duas coisas, o par e o que não pode diferir (df-rnomq), no pre-commit e no CI: o
commit que muda só o hoje falha, e a mensagem diz a caixa ou a seta, o arquivo do alvo, o que difere e o
texto de hoje para colar. O hook não escreve no `.c4`: quem cola é quem muda.

Com marca, um componente que existe continua preso ao de hoje, e o `codigo` é sempre o mesmo:

| Marca | Título | Descrição | Tecnologia |
| --- | --- | --- | --- |
| sem marca, `#sai` | o de hoje | a de hoje | a de hoje |
| `#muda` | o de hoje | a de hoje seguida de `Muda: ...` | começa pela de hoje; o que ela ganha vem no fim |

O `Muda:` diz só o que falta fazer, também um título novo; o que o código já faz não fica ali. Uma seta
`#sai` com ponta em componente é a de hoje, como a sem marca. Uma seta `#muda` tem título e `codigo` próprios:
uma mudança no título ou no `codigo` da seta de hoje não é percebida, e quem a faz relê a `#muda`. Quando
uma `#novo` fica pronta, a seta de hoje toma o lugar dela no alvo, sem a marca e o bead; numa caixa, a marca
sai ou vira `#muda`. A tag vem primeiro no corpo do elemento ou da seta.
Quando o bead fecha, a marca sai, ou passa para o bead que continua a mudança (um bead de decisão a
passa para os beads de implementação que criou). A conferência tem duas metades, porque o CI não tem
bd:

- `python3 scripts/arquitetura/marcas.py` (no `conferir.py`): falha num item marcado sem bead, com id
  malformado ou com duas das três marcas, e num `bead` sem marca. Falha também numa marca no modelo
  de hoje (df-8x0m.23.46): todo elemento de topo tem id terminado em `Hoje` (o que descreve hoje, em
  `hoje.c4` ou em qualquer arquivo que estende seus elementos) ou em `Alvo`; um elemento marcado sob
  um topo `...Hoje`, uma seta marcada com uma ponta lá, ou uma instância de deployment marcada de
  um elemento de lá, falha, e um elemento de topo com outro sufixo também. Uma seta entre os dois modelos
  (uma ponta sob `...Hoje`, a outra sob `...Alvo`) falha, com ou sem marca, e uma instância de
  deployment de um elemento do alvo também: a implantação descreve hoje (df-q09j). O export do LikeC4 não
  diz de que arquivo vem cada item, por isso o sufixo; só o segmento de topo conta
  (`casaAlvo.velhoHoje` é do alvo). A regra mora em `scripts/arquitetura/modelo.py` (`sistema`,
  `e_hoje`), a mesma que `componentes.py` usa. Os nós e as setas de deployment ficam fora dela: o
  id deles é do deployment, sem o sufixo de um modelo. E falha numa seta de componente do alvo (uma
  ponta é componente) sem marca ou `#sai` que não tem no hoje a gêmea: a seta entre os gêmeos das pontas (o
  último segmento do id com `Hoje` no lugar de `Alvo`, ou a exceção de `GEMEOS` em `marcas.py`),
  com o mesmo título, o mesmo `codigo` e o mesmo kind (df-8x0m.23.47.20). Assim um rebase sobre uma mudança no
  hoje não desencontra o espelho sem ninguém ver. As setas de contêiner ficam fora: pela regra 5 o
  hoje só tem a de um par de várias setas de componente, como resumo, e o alvo guarda as suas como
  o plano, com títulos que dizem o alvo. No outro sentido (df-rnomq), falha em toda caixa e toda seta do
  hoje sem par no alvo, também as de contêiner, com ou sem marca. O par de uma seta é a que liga os
  gêmeos das pontas: com ponta em componente, a de mesmo título ou uma `#muda` de título próprio (uma para
  cada seta de hoje); sem, a de qualquer título. Uma `#novo` não é par: diz que a seta ainda não existe, e a
  que hoje já tem, com o mesmo título, falha, como a caixa `#novo` com gêmeo no hoje. Falha também numa caixa
  dentro de outro pai que não o gêmeo do pai de hoje, e num componente fora da tabela acima.
- `bd close <id>` (hook `scripts/beads/check.py`): recusa fechar um bead que o
  `arquitetura/modelo.json` do origin/main ainda marca, e pede para rever o `Muda:` junto com a marca. Para conferir tudo de uma vez, com bd:
  `python3 scripts/arquitetura/marcas.py --bd`.
- pre-commit (hook `marcas-bd`, `scripts/arquitetura/marcas-bd.sh`, df-iy12): um commit que
  muda um `.c4` ou `.json` de `arquitetura/` roda `marcas.py --bd`, que pergunta ao bd por todos os
  beads das marcas numa chamada só (`bd list --id`), e o commit falha se uma marca cita um bead fechado ou que não
  existe. Sem `bd` no PATH (o CI), ou quando o bd falha ou estoura o tempo, o hook diz que pulou e
  deixa passar.

## Regras do nível de componentes (C4 nível 3, df-8x0m.23.47)

Convenções:

- Componente é o tipo `componente` do `spec.c4`. Ids com o sufixo do modelo: `<nome>Hoje` no hoje,
  `<nome>Alvo` no alvo. No hoje, um arquivo por contêiner, `componentes-<conteiner>.c4`, com
  `extend casaHoje.<conteiner> { ... }`, e uma vista por contêiner,
  `view hoje-componentes-<conteiner> of casaHoje.<conteiner>`. No nome do arquivo e da vista,
  `<conteiner>` é o nome curto, sem o sufixo `Hoje`/`Alvo`; o `extend` usa o id inteiro
  (`componentes-telas.c4` faz `extend casaHoje.telasNinhoHoje`). A seta que sai de um componente para
  outro contêiner fica no arquivo do contêiner de origem; `hoje.c4` só tem a seta de resumo do par
  quando a regra 5 das Regras do desenho pede.
- No alvo, um arquivo só, `componentes-alvo.c4`, com um `extend casaAlvo.<conteiner>` e uma vista
  `alvo-componentes-<conteiner>` por contêiner que fica. Um só porque o alvo é um plano, lido e
  revisto de uma vez, e as suas setas cruzam os contêineres (o que sai de um entra noutro); cada
  arquivo do hoje é dono do código de um contêiner, o do alvo não é cobrado pelas regras 3, 4, 7
  e 8. O alvo desenha o hoje inteiro, cada caixa e cada seta dele, mais o que `docs/architecture-v2/` ou um
  bead de decisão planeja, com marca; o que pode diferir do
  hoje sem marca está em "Marcas do alvo". Os contêineres que saem inteiros ficam só no `alvo.c4`, sem componentes. Um componente que existe tem o id de hoje
  com o sufixo `Alvo` e o mesmo `codigo`; um componente `#novo` não tem `codigo`. Exceções: dois
  ids, quando o de hoje com `Alvo` já é de um contêiner ou banco do alvo (`servidorHoje` é
  `nucleoAlvo`; `historicoHoje`, `historicoRunsAlvo`), e o re-corte da API do DataForge, para o que
  sai ser um componente inteiro: `dataforge/api/routers/tables.py` vai para `rotaTabelasAlvo`, que no
  hoje é do `apiHoje` (o gêmeo de `rotaTabelasAlvo` é o `apiHoje`). Os contêineres e o
  banco que o alvo renomeia têm o gêmeo de hoje pelo nome antigo: `historicoAlvo` é
  `dbDataforgeHoje`, `bancoAppAlvo`, `bancoNinhoHoje`, `appCelularAlvo`, `telasNinhoHoje`, e `servidorAlvo`,
  `ninhoHoje`. O
  `marcas.py` confere (df-35s5): um componente do alvo que não é `#novo` tem gêmeo no hoje (sem
  marca, `#muda` e `#sai` dizem que ele existe hoje) e o mesmo `codigo` dele, salvo o
  re-corte da API (`RECORTES`: `rotaTabelasAlvo`, gêmeo do próprio `apiHoje`), cujo `codigo` é só a
  parte do `codigo` do `apiHoje` que sai; os renomeados guardam o `codigo` de hoje; o título,
  a descrição e a tecnologia seguem a tabela de "Marcas do alvo". Um componente `#novo` não tem
  `codigo` nem gêmeo no hoje (df-kvtn).
- Nas vistas do alvo, uma aresta que junta setas de marcas diferentes pegaria a cor da regra de tag
  de uma delas: a vista dá, depois das regras de tag, a cor da seta daquele nível (`with { color }`)
  e, quando os títulos diferem, o título.
- Todo componente, e todo contêiner com código, tem `metadata { codigo [...] }`: caminhos a partir da
  raiz do repositório, arquivo ou pasta. A seta entre componentes leva `metadata { codigo [...] }`
  com os arquivos onde a chamada está, sem linha; o arquivo:linha vai nas notas do bead. A seta sem
  import entre os donos leva também `chamada` (um ou mais de `http`, `cli`, `processo`, `arquivo`,
  `carga`; regra 10).
- Arquivo de código: `.py .ts .tsx .js .jsx .mjs .cjs .sh .ps1`. Fora (sem dono, imports não lidos):
  pastas `dist`, `node_modules`, `tests`, `test`, `__tests__`, `e2e`; `test_*.py`, `*_test.py`,
  `conftest.py`, `*.test.*`, `*.spec.*`; `*.config.{ts,js,mjs,cjs}` (vite, playwright).
- Import conta também o de tipo: `import type` no TS e o import sob `if TYPE_CHECKING:` no Python
  pedem seta como os outros.

`uv run --no-project python scripts/arquitetura/componentes.py` (o Python do `.python-version`; um
mais velho recusa sintaxe nova do código, e o script sai 2 dizendo isso) roda no CI e no
pre-commit (hook `arquitetura`, pelo `conferir.py` de "Comandos")
e confere, com a numeração da docstring dele:

1. Todo caminho de `codigo`, de elemento, seta ou item de implantação, do hoje e do alvo, está em
   forma normal (sem `./`, `..` nem `/` nas pontas) e é arquivo versionado ou pasta com arquivo
   versionado (`git ls-files`, não o disco).
2. O dono de um arquivo é o elemento de caminho mais longo que o contém. Contêineres se aninham por
   caminho, não no modelo: o arquivo de `ninho/financas` é do contêiner dele, não do pipeline.
3. Cada import estático entre arquivos de donos diferentes tem seta, quando ao menos um dos donos é
   componente: origem = dono de quem importa, destino = dono do importado, exatamente (seta entre os
   pais ou entre os filhos não conta; título e kind livres). Não se cobra seta entre ancestral e
   descendente pelo id (o LikeC4 recusa seta pai-filho) nem entre dois contêineres sem componente.
   Quem acrescenta componentes a um contêiner depois re-aponta as setas que entram nele quando o
   checker pede (import) ou o contestador acha (HTTP, CLI).
4. Num contêiner com pelo menos um componente, nenhum arquivo de código tem o contêiner como dono
   direto: um componente dele (ou um contêiner aninhado por caminho) é o dono.
5. O mesmo caminho em dois elementos do mesmo sistema é erro (dono ambíguo).
6. O `codigo` de um componente fica dentro do `codigo` do ancestral mais próximo que tem `codigo`
   (o contêiner, ou o componente pai); componente com `codigo` sem ancestral com `codigo` é erro.
   Sem isso, um componente do DataForge poderia tomar arquivos de `ninho/` e passar na regra 4.
7. A seta que a regra 3 pede leva em `metadata codigo` cada arquivo que faz o import, ele mesmo ou
   uma pasta acima dele, em qualquer das setas do par (duas setas no mesmo par, com títulos
   distintos, valem juntas). Um caminho da seta que não faz import não é cobrado: pode ser o
   arquivo da chamada HTTP ou de CLI da mesma seta.
8. Todo componente do hoje tem `codigo`: sem ele o componente não é dono de nenhum arquivo, e as
   regras 3, 4 e 6 não o enxergam.
9. Todo arquivo de código versionado tem dono no hoje, salvo sob um prefixo de `EXEMPT` no script
   (hoje só `scripts/`, até o df-8x0m.23.44 desenhar o ferramental): uma pasta de produto nova fora
   do desenho falha no CI em vez de passar sem ser vista (df-hgo6).
10. Uma seta do hoje cujas duas pontas têm código (cada uma é dona de arquivo ou ancestral de um
   dono) tem import de um arquivo da origem (ou de um descendente) para um do destino (ou de um
   descendente), ou diz como chama: `-[leitura]->`, ou `metadata { chamada ... }` com um ou mais de
   `http` (pedido HTTP), `cli` (roda o comando `dataforge`), `processo` (lança outro processo
   Python), `arquivo` (lê ou grava arquivos do destino) e `carga` (carrega o código do destino em
   tempo de execução: `importlib`, `uvicorn "modulo:app"`). Sem isso uma seta sem código por trás
   passava em todas as regras (df-cdk3). A seta com `chamada` ou `-[leitura]->` também tem
   `metadata { codigo [...] }` com os arquivos onde a chamada está, conferidos no código: sem ele é
   erro (df-8ppz). Uma `chamada` fora dessa lista é erro em qualquer seta.
11. Uma seta do hoje cuja origem tem código (é dona de arquivo ou ancestral de um dono) tem
   `metadata { codigo [...] }`, qualquer que seja o destino (banco, sistema de fora): sem ele nada
   aponta o código por trás da seta (df-2rj6). Fica de fora o resumo de contêiner da regra 5 do modelo,
   acima (nenhuma ponta é componente, e outra seta liga um descendente da origem a um descendente
   do destino), salvo quando a regra 10 pede o `codigo`; e a seta do par exato de um import que a
   regra 3 pede, que recebe o erro de `codigo` da regra 7.

O import de um módulo roda antes o `__init__.py` de cada pacote acima dele, e isso conta como import
para as regras 3 e 7 (df-8x0m.23.47.9): `from dataforge import compat` roda
`dataforge/__init__.py`, então quem importa precisa de seta para o dono desse `__init__.py` (até
df-8x0m.23.18 ele registrava os tipos de task; hoje só tem a docstring). Conta porque o código roda de fato no processo de quem importa; avisar
deixaria a dependência fora do desenho, e não contar esconderia o caso que motivou a regra. Não
contam os pacotes que contêm o próprio arquivo que importa (rodaram antes dele) nem os pacotes acima
da base do import (com `app/b` no `sys.path`, `import y` é o `y` de topo). `exec` de um arquivo roda
só aquele arquivo.

Hoje e alvo são dois desenhos no mesmo `modelo.json`: 2 a 5 valem por sistema (primeira parte do
id), 6 vale nos dois, e 3, 4, 7, 8, 9 e 10 só no hoje (sistema terminado em `Hoje`), porque o alvo desenha
código que ainda não existe. O script sai 1 com uma linha `error:` por problema (na regra 3, uma por
linha e par de donos). Saem como `warning:`, sem falhar, a lista que o contestador confere à mão:
importação dinâmica, subprocesso que pode rodar Python, o DataForge ou um shell, linha de
`.sh`/`.ps1` que chama `dataforge` ou `python`, import de arquivo de código sem dono. A docstring
diz como resolve imports Python e TS. O job `arquitetura` do CI roda o script pelo `conferir.py` ("Comandos"), com o Python do
`.python-version`.

## Fluxos (vistas dinâmicas, df-8x0m.23.41)

`fluxos.c4` desenha os fluxos principais de hoje passo a passo, uma `dynamic view` por fluxo, e só
os que já têm teste de ponta a ponta: entrar no ninho, lista de compras, desejos, corrigir a
categoria no celular e aplicar.

Que teste ganha vista: uma vista por fluxo principal, isto é, um caminho que uma pessoa (ou o
agendador) percorre de ponta a ponta e que passa por um caminho diferente de contêineres ou
componentes, ligada ao teste e2e que percorre o caminho feliz dele. Variantes e casos de borda do
mesmo fluxo (senha errada, sem rede, releitura que falha, título longo, barra estreita) não ganham
vista: passam pelos mesmos passos. Um teste e2e cujo caminho usa um elemento que o modelo de hoje
não tem (o alerta por e-mail, sem SMTP desenhado) ou que não é fluxo de uma pessoa (dados
corrompidos no pipeline) também fica sem vista. Cada vista diz qual teste a exercita com um link:

```
dynamic view fluxo-lista {
  link ../ninho/telas/e2e/tela.spec.ts 'e2e: na Lista, adiciona um item, recarrega, marca como comprado, limpa, desfaz e compra de novo do histórico'
  ...
}
```

O endereço é o arquivo do teste, relativo a `arquitetura/` (onde ficam todos os `.c4`, por isso o
`../`); o título é `e2e: ` e o nome exato do teste. Link e não `metadata`, porque o LikeC4 1.61.1
recusa `metadata` numa vista; o nome vai no título porque o endereço de um link não aceita espaço.
Mais de um link `e2e:` na mesma vista vale: cada um é conferido.

`python3 scripts/arquitetura/fluxos.py` (no `conferir.py`, depois do `componentes.py`) falha numa vista
dinâmica sem link `e2e:`, com endereço fora da forma `../<caminho do repositório>`, com um arquivo
que não é teste de ponta a ponta (sem pasta `e2e/` no caminho e sem nome `*_e2e.py`), que não
existe, ou que não declara o teste do título (`def test_...` no Python, `test('...')` no
Playwright; o título de um `test.describe` não é teste), ou cujo teste nunca roda (`test.skip` ou
`test.fixme` no Playwright, `@pytest.mark.skip` ou `skipif` logo acima do `def` no Python; não vê
`test.describe.skip`/`.fixme`, `test.skip(cond)` no nível do arquivo, `describe.configure` com
`mode: 'skip'`, `test.skip()` dentro do teste, marca na classe, `from pytest import mark`, linha de
comentário entre o decorador e o `def`, `pytestmark` nem `pytest.skip()` no corpo). Falha também
numa vista sem passos ou com um passo que sai do modelo de hoje: o teste roda o código de hoje.
Renomeou um teste e2e ligado a um fluxo, troque o título do link no mesmo PR.

Cada passo é uma seta do modelo (df-8x0m.23.50): o passo `a -> b` pede, em `hoje.c4` ou num
`componentes-*.c4`, uma seta de `a` (ou de um elemento dentro de `a`) para `b` (ou um elemento
dentro de `b`), com qualquer título (o do passo diz o que acontece naquele ponto do fluxo). É a
relação implícita do LikeC4: um passo entre contêineres vale pela seta entre os componentes deles,
então o modelo pode desenhar as setas só entre componentes. Não valem uma seta só entre ancestrais
(um passo entre componentes pede a seta entre eles) nem uma seta no outro sentido: uma resposta
precisa da própria seta, porque o `modelo.json` não distingue uma resposta (`a <- b`) de um passo
`b -> a` (o LikeC4 exporta os dois iguais). Essa seta de resposta aparece também nas vistas estáticas
que mostram as duas pontas (ou elementos que as contêm), a menos que a vista a exclua. Sem a seta, o
erro nomeia a vista, o passo e a seta que falta; acrescente a seta ao modelo ou corrija o passo.
Blocos `parallel` viram passos simples no `modelo.json`.

## Doc de cada elemento (df-8x0m.23.39.1)

O modelo é o índice dos docs: todo elemento, em todos os níveis (pessoas, sistemas, sistemas
externos, contêineres, bancos e componentes, do hoje e do alvo), tem um link para um doc de `docs/`,
logo depois das marcas no corpo dele:

```
motorHoje = componente 'Motor de execução' {
  link ../docs/subsystems/engine.md 'doc'
  ...
}
```

O título do link é `doc`; o endereço é relativo a `arquitetura/`, como nos fluxos. Link e não
`metadata`, porque o link chega ao `modelo.json` e abre o doc na prévia. Vários elementos podem
dividir um doc: a caixa do hoje e a do alvo da mesma peça, ou um doc de referência que cobre mais de
uma caixa. O doc abre com o front matter de `docs/documentation.md` (topic, read_when, code,
status), e o `code:` dele cobre o `codigo` de cada elemento que aponta para ele.

Elemento novo: `python3 scripts/arquitetura/docs.py esbocar`, que gera o `modelo.json` a partir do
`.c4`, escreve o link no `.c4` e um esboço `docs/caixas/<id sem Hoje/Alvo>.md` (status `esboço`), só
com o que o modelo diz, e gera o `modelo.json` de novo quando escreveu um link. Ele não reescreve doc
nem link que já existem. Quando o elemento tem doc de
referência, troque o endereço do link por ele e acrescente o `codigo` ao `code:` do doc.
`python3 scripts/arquitetura/docs.py conferir` (no `conferir.py`, depois do `marcas.py`) falha, com o id do
elemento, num elemento sem link `doc` ou com dois, num endereço fora de `../docs/<caminho>.md`, num
doc que não existe, sem front matter ou com front matter incompleto, num `code:` que não cobre o
`codigo` ou que nomeia um caminho que não existe, e num arquivo de `docs/caixas/` que nenhum
elemento liga. A docstring do script dá a API que os outros scripts usam (`docs_por_elemento`,
`ler_front_matter`).

`spec.c4` define os tipos de elemento, os de nó de implantação e as tags. Nada é instalado no repositório: o LikeC4 roda por
`npx` com a versão fixa.

## Sintaxe do LikeC4 1.61.1 que já pegou

- A tag vem primeiro no corpo do elemento ou da seta (`{ #novo ... }`); depois dela, o resto.
- Um valor de `metadata` pode ser lista: `bead ['df-a', 'df-b']`, `codigo [...]`.
- A cor de uma seta é da vista, não da seta: `include * -> * where tag is #muda with { color amber }`
  pinta as setas marcadas que a vista já mostra e não traz nó novo. A de um elemento também:
  `style element.tag = #sai { color red; border dotted; opacity 40% }`. Exemplo completo: a vista
  `alvo-componentes-dataforge` em `componentes-alvo.c4`.
- Vista não leva `metadata` (``Expecting token of type '}' but found `metadata` ``): só `tags` e
  `link` (por isso os links `e2e:` dos fluxos, acima).

Para testar um `.c4` avulso sem tocar no repositório: uma pasta scratch com o arquivo, e o
`validate` de "Comandos" (abaixo) com essa pasta no lugar de `arquitetura`; para ver o `modelo.json` que ele daria, um
script que importe `scripts/arquitetura/modelo.py` e chame
`modelo.gerar(Path('<pasta>'), Path('<saida>.json'))`. A CLI do `modelo.py` não aceita caminhos
(df-8x0m.23.43, por causa do Sonar S8705/S8707: `docs/testing.md`).

## Comandos (a partir da raiz do repositório)

```bash
npx likec4@1.61.1 start arquitetura        # prévia no navegador
npx likec4@1.61.1 validate --max-warnings 0 arquitetura   # sintaxe e semântica; aviso também falha
npx likec4@1.61.1 build arquitetura --output-single-file -o /tmp/likec4-out   # HTML único
python3 scripts/arquitetura/modelo.py html  # valida e gera o HTML único em arquitetura/dist/index.html
```

Cada deploy roda o `modelo.py html` do commit implantado e copia a página para
`arquitetura.html` na pasta de prod do Windows (`docs/commands.md`, "Updating prod"; df-oa3j). Na
vista `index`, as duas caixas dizem qual é o sistema de hoje (atual) e qual é o alvo.

`arquitetura/dist/` é ignorado pelo git, se preferir gerar a saída ali.

O job `arquitetura` do CI (`.github/workflows/ci.yml`) roda o `validate` e depois um comando só,
`scripts/arquitetura/conferir.py`, que tem a lista dos outros passos (df-ktv7a); o check
obrigatório `tests` depende dele: um `.c4` quebrado barra o merge.

```bash
npx likec4@1.61.1 validate --max-warnings 0 arquitetura   # sintaxe e semântica
uv run --no-project python scripts/arquitetura/conferir.py [--gerar]
#   modelo       modelo.py conferir: modelo.json é o export dos .c4; arestas das vistas
#   marcas       marcas.py: marcas do alvo, e o alvo em dia com o hoje
#   docs         docs.py conferir: doc de cada elemento
#   indice       indice_docs.py conferir: docs/INDEX.md é o gerado
#   componentes  componentes.py: componentes contra o código
#   fluxos       fluxos.py: fluxos e seus testes e2e
```

Ele roda todos os passos, mesmo depois de uma falha, e diz embaixo de cada falha o que a conserta.
O hook de pre-commit `arquitetura` roda o mesmo comando com `--gerar` quando o commit toca arquivo
de código, `arquitetura/*.c4|json`, `.md`, `.yaml` ou `.toml`: antes de conferir, ele reescreve o `modelo.json`
(quando um `.c4` está no commit) e o `docs/INDEX.md` e põe os dois no commit. Sem `.c4` nem
`modelo.json` no commit, ele pula o passo `modelo`, o único que chama o `npx`.

`modelo.json` é o modelo exportado, enxuto e ordenado, que os scripts em Python leem
(`scripts/arquitetura/modelo.py`, cuja docstring dá a API e o formato). Mudou um `.c4`: o pre-commit
regenera o `modelo.json` e o põe no commit, e o job do CI falha quando ele não é o export dos `.c4`. Duas setas com a mesma origem, o mesmo destino e o mesmo
título (duas sem título também, mesmo com kind ou tags diferentes) param o `gerar` e o CI: dê a elas
títulos distintos.

Um PR que muda o `modelo.json` ganha um comentário do CI (job `report`) com o que mudou no desenho:
elementos, setas e vistas novos, removidos ou alterados (`scripts/arquitetura/diff.py`). O comentário
é editado a cada push e apagado quando o PR deixa de mudar o desenho. Para ver o mesmo texto antes do
PR: `git show origin/main:arquitetura/modelo.json | python3 scripts/arquitetura/diff.py`.

Ao trocar a versão do LikeC4, troque aqui, no `LIKEC4_VERSION` do job do CI e em `LIKEC4` de
`modelo.py` (um teste confere os três).

Repositório público: sem nomes reais de pessoas ("Dono da casa", "Outra pessoa da casa"), sem dados.
