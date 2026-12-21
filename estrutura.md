# Estrutura do Aquawoman

Documento de referência do sistema. Atualizado no mesmo PR sempre que um pedido mudar regra de negócio, modelo de dados, módulo ou estrutura de pastas.

## 1. O que o sistema faz
E-commerce de uma loja física de produtos de limpeza, descartáveis e piscina. O cliente navega pelo catálogo, monta o carrinho, escolhe entrega ou retirada na loja, escolhe a forma de pagamento (Pix agora, ou Pix, cartão e dinheiro na entrega), envia o pedido pronto pelo WhatsApp e acompanha o status do pedido. A loja recebe um e-mail a cada pedido novo e gerencia os pedidos num painel próprio.

## 2. Stack
- Python + Django 6.0; banco SQLite local e PostgreSQL em produção (dj-database-url).
- Templates HTML + HTMX + JavaScript; Tailwind CSS 3 compilado pelo Tailwind CLI (o CSS gerado vai no Git; o CI confere que está em dia); Leaflet/OpenStreetMap nos mapas do checkout e do painel. Sistema visual (direção B, pedido R1a): fonte Nunito hospedada em `static/fonts/`; componentes reutilizáveis definidos só em `static/src/input.css` (`.btn` + `-primario/-secundario/-claro/-zap`, `.rotulo`, `.campo` (+ `.campo-erro`, `.texto-erro`), `.cartao`, `.cartao-produto`, `.alerta-ok/-erro/-info/-aviso`, do checkout `.opcao`, `.passo`, `.titulo-etapa`, `.link-acao`, `.barra-acao`, do carrinho `.qtd-botao`, `.link-remover`, `.barra-carrinho` e do mapa `.mapa`, `.selo-local`, `.dica-mapa`) e tokens no `tailwind.config.js` (`fundo`, `agua`, `borda`, `campo`, `cartao`, `suave`). Telas novas usam esses componentes, não classes soltas. htmx e ícones Tabler vêm de CDN com versão fixa e SRI (o navegador recusa o arquivo se o conteúdo mudar). O Leaflet 1.9.4 (licença BSD-2, em `static/vendor/leaflet/LICENSE`) é hospedado no próprio site, byte a byte igual ao do pacote npm (um teste guarda os hashes) e carregado só no checkout e no painel. JavaScript só em `static/js/` (pedido R1b): `main.js` (comum: menu, contador do carrinho, aviso curto `mostrarAviso()`, menu "Mais" das categorias, mensagens, `csrfToken()` lido da `<meta name="csrf-token">`), `busca.js` (teclado e acessibilidade da busca com sugestões; carregado em toda página da loja, menos no painel e no checkout), `produto.js` (seletor de quantidade), `produtos-lista.js`, `checkout.js` (etapas e mapa), `confirmacao.js` (copiar o Pix) e `painel.js`; o HTML chama por `data-acao`, sem `<script>` inline nem `onclick`.
- Pix sem intermediário (QR Code com a biblioteca segno), Resend (e-mail da loja), Cloudinary (fotos de produto).
- Gunicorn + WhiteNoise; deploy no Railway direto da main.
- Testes e qualidade: pytest + pytest-django, ruff e pip-audit; CI ativo no GitHub Actions (job `lint-e-testes`: ruff, check do Django, migrações em dia, pytest com PostgreSQL, CSS do Tailwind em dia e pip-audit, que avisa nos PRs comuns, bloqueia o PR que muda `requirements*.txt` e roda toda segunda-feira por agenda no workflow `auditoria-semanal.yml`).

## 3. Regras de negócio (estado atual; as marcadas com * mudam na auditoria)
- Catálogo: produto pertence a uma categoria; só produtos e categorias ativos aparecem no site. A lista (`/produtos/`) é uma grade plana com filtros combináveis no endereço (categoria repetida, `busca`, `estoque=1`, `ordem`, `pagina`), 24 produtos por vez ("Mostrar mais"). Regra de busca (lista e sugestões): todas as palavras do texto precisam aparecer no nome (sem diferenciar maiúscula); texto só com número procura também o código exato; não ignora acento (exigiria extensão do PostgreSQL). Cada produto ativo tem página própria (`/produtos/<slug>/`); inativo ou inexistente dá 404.
- Dados da loja (nome, WhatsApp, telefone de exibição, endereço de retirada, cidade, latitude e longitude) ficam só em `settings.LOJA`; os templates leem por `{{ LOJA.x }}` e `{% link_whatsapp %}` (context processor `apps/produtos/context_processors.py`, que também entrega `categorias_menu`: categorias ativas com produto, mais produtos primeiro, numa consulta só, e `categoria_ativa`, o item ativo das barras de categoria em `/produtos/`). Categorias na loja (pedido R2b): no computador, a barra azul do `base.html` e a lateral de filtros; no celular, a faixa de pílulas `templates/partials/faixa_categorias.html` (home e lista) em vez de listá-las no hambúrguer. O `main.js` mantém o item ativo igual nos dois lugares depois do htmx. O botão flutuante do WhatsApp só aparece de 768 px para cima; no celular o WhatsApp fica no menu e no rodapé. O mapa do checkout e o link "Como chegar" usam as coordenadas do `settings.LOJA`; o `painel.js` ainda tem as suas constantes (o pedido R5 refaz o painel).
- Carrinho guardado na sessão do navegador: só o id e a quantidade de cada produto. Preço, nome e situação vêm sempre do banco (preço atual). A quantidade é inteira, de 1 até o estoque do produto; acima do estoque é bloqueado (adicionar no limite responde 409). Ao adicionar, o cliente pode mandar `quantidade` (inteiro de 1 a 99, padrão 1; texto, vazio, zero ou negativo responde 400); pedir mais que o estoque não é erro: o carrinho fica no máximo, a resposta é 409 e o evento `avisoCarrinho` mostra o aviso "Só há N unidade(s) em estoque...". Produto inativo, apagado ou sem estoque sai do carrinho na próxima leitura, com aviso ao cliente. As rotas que mudam o carrinho (adicionar, atualizar, remover) aceitam só POST. A tela mostra no topo, em aviso amarelo, o que saiu ou foi ajustado; "últimas N unidades" com estoque até 5; o + fica desabilitado no estoque máximo; no celular e no tablet o total e o botão "Finalizar pedido" ficam numa barra fixa embaixo, e no computador numa coluna à direita.
- Checkout: entrar na página (GET) não grava nada no cliente. É um formulário só, com 3 etapas (Entrega, Pagamento, Revisar); sem JavaScript as 3 aparecem juntas. No envio, o servidor valida tudo de novo: nome, telefone (10 ou 11 dígitos, ou 12/13 com 55), recebimento, endereço, forma de pagamento, troco (opcional, só em dinheiro, maior ou igual ao total) e observação (até 300 caracteres); com erro, a página volta na etapa do primeiro erro com tudo o que foi digitado. Antes de gravar relê preço, situação e estoque; se algo mudou, volta ao carrinho sem gravar. Pedido e itens são gravados numa transação só (tudo ou nada), com total em Decimal a partir do banco; o carrinho só é limpo depois de gravar, e o e-mail da loja sai depois do commit. Na mesma transação o estoque é reservado (ver Estoque); se faltar, nada é gravado e o cliente volta ao carrinho com aviso.
- Endereço: rua, número, bairro, referência e cidade viram um texto só, "Rua, Número — Bairro, Cidade (Referência)" (`apps/pedidos/endereco.py`), ou vale o endereço salvo, sempre relido da conta. Cidade diferente da loja não impede o pedido: aparece um aviso e a mensagem do WhatsApp diz para combinar a entrega. Retirada grava "Retirada na loja". 
- Ponto no mapa (pedido R3b): opcional, só na entrega, e nunca decide preço, estoque ou cidade; o endereço escrito continua obrigatório. O cliente marca no checkout ("Usar minha localização", só ao tocar; "Achar no mapa"; toque ou arraste do pino; teclado) e o ponto vai nos campos `latitude` e `longitude`. Com o endereço salvo, os campos já vêm com o ponto da conta; "Trocar" começa sem ponto. O servidor aceita latitude de -34 a 6 e longitude de -74 a -28 (6 casas); texto, fora disso ou só um dos dois volta na etapa 1 com erro; na retirada é ignorado. A conta só muda com endereço novo e "Salvar este endereço" marcado: grava o endereço e o ponto (ou apaga o antigo), na mesma transação do pedido. Com ponto, a mensagem do WhatsApp e o e-mail da loja levam o link do Google Maps. Sem JavaScript não há mapa: endereço novo vai sem ponto.
- Busca no mapa (`/geocodificar/`): só GET e só cliente logado (401), texto de 3 a 200 caracteres (400), 10 buscas por minuto por sessão (429). Consulta o Nominatim só no Brasil, com limite de 5 segundos, e devolve apenas `{"lat", "lng"}` ou `[]`; falha do serviço vira 502 sem detalhes. Só busca quando o cliente toca no botão (o Nominatim proíbe completar enquanto se digita).
- Formas de pagamento: `pix_agora`, `pix`, `dinheiro` e `cartao` (na retirada, os rótulos dizem "na retirada"). `pix_online` e `cartao_online` só existem em pedidos antigos; o checkout nunca aceita.
- Pix agora (`apps/pedidos/pix.py`): o site monta o "copia e cola" e o QR com a chave da loja (variáveis `PIX_CHAVE`, `PIX_NOME_RECEBEDOR`, `PIX_CIDADE`), o valor e o número do pedido gravado. Sem as três variáveis a opção não aparece e o servidor a recusa. Não há confirmação automática: a loja confere o comprovante e muda o status no painel. O código some quando o pedido deixa de estar `pendente`.
- Confirmação (`/confirmacao/<id>/`): só o cliente dono do pedido abre; outro cliente recebe 404 e quem não entrou vai para o login. Tem o botão que abre o WhatsApp com a mensagem pronta (`apps/pedidos/whatsapp.py`, com a linha "Localização" quando há ponto).
- Cliente cria conta própria (modelo `Cliente`, separado dos usuários do Django) e faz login por sessão. E-mail sem espaços e em minúsculas, único sem diferenciar maiúscula; nome obrigatório; telefone opcional, com a mesma regra do checkout. Senha nova (cadastro e Editar Conta): mínimo de 8 caracteres, não comum, não só números e não parecida com o nome ou o e-mail; contas antigas com senha fraca continuam entrando.
- Pedido nasce `pendente` (na tela, "Aguardando confirmação"); a loja avança para `confirmado`, `em_entrega`, `entregue` ou `cancelado` no painel. Toda mudança de status passa por `mudar_status` (`apps/pedidos/estoque.py`), e a rota do painel só aceita POST. No admin do Django, status e itens do pedido são só leitura.
- Estoque: baixa ao criar o pedido, com os produtos travados no banco (`select_for_update`), e marca `estoque_reservado`. Cancelar devolve uma vez só; reabrir um cancelado reserva de novo ou é recusado se faltar estoque. Os outros status não mexem no estoque. Pedido com Pix não pago segura o estoque até ser cancelado no painel.
- Carga do catálogo: feita por migração de dados, que lê um CSV guardado em `apps/produtos/dados/` (retrato fixo: nunca editar; carga nova = arquivo e migração novos). Produtos são criados ou atualizados pelo `codigo` da loja; produtos sem código e categorias fora da lista de 12 são desativados, nunca apagados. Uma linha inválida cancela a carga inteira. A migração tem volta (`migrate produtos 0002`). O comando `importar_catalogo <arquivo.csv>` usa a mesma regra: simula por padrão e só grava com `--aplicar`.
- Estoque no admin do Django: só se edita na tela do produto (não na lista), e salvar é recusado se o estoque mudou no banco desde que a página foi aberta.
- Painel da loja: só para contas staff do Django (duas contas: a da dona da loja e a do dono do projeto).
- Notificação: só e-mail para a loja a cada pedido novo.

## 4. Modelos de dados
- `produtos.Categoria`: nome, slug (único), icone, ativo.
- `produtos.Produto`: codigo (código da loja, único; vazio nos produtos antigos), nome, slug (único), descricao, preco, estoque, categoria (FK, PROTECT), foto (Cloudinary), ativo, destaque, criado_em, atualizado_em.
- `clientes.Cliente`: nome, email (único), telefone, endereco, latitude, longitude, senha_hash, criado_em.
- `clientes.TentativaLogin`: email (normalizado; no admin, o usuário digitado), ip (opcional), quando, origem (`loja` ou `admin`). Só falhas de login; apagadas depois de 1 dia.
- `pedidos.Pedido`: nome, telefone, endereco, status, estoque_reservado (sim/não), forma_recebimento, forma_pagamento, troco_para (opcional), observacao, total, latitude, longitude, cliente (FK, SET_NULL), criado_em, atualizado_em.
- `pedidos.ItemPedido`: pedido (FK, CASCADE), produto (FK, PROTECT), quantidade, preco_unitario.

## 5. Módulos e rotas
| App | Rotas principais |
|---|---|
| produtos | `/` (home), `/produtos/` (lista com filtros, ordem e "Mostrar mais"), `/produtos/sugestoes/` (sugestões da busca, htmx), `/produtos/<slug>/` (página do produto) |
| pedidos | `/carrinho/...`, `/checkout/`, `/confirmacao/<id>/`, `/meus-pedidos/`, `/status/<id>/`, `/geocodificar/` |
| clientes | `/cadastro/`, `/login/`, `/logout/` (só POST), `/minha-conta/`, `/editar-conta/` |
| dashboard | `/painel/`, `/painel/pedido/<id>/status/` |
| core | `/admin/`, `/admin/login/` (a tela do Django com limite de tentativas), `/sitemap.xml`, `/robots.txt` |

## 6. Plano da auditoria (um PR por pedido)
01 base do fluxo e higiene do Git | 02 CI e qualidade | 03 dependências com falha | 04 licença | 05 pagamento verificado (substituído pelo R3a: Mercado Pago removido) | 06 acesso por item | 07 login, sessão e segurança | 08 carrinho e checkout | 09 estoque e status | 10 catálogo novo | 11 LGPD | 12 monitoramento | 13 e-mail | 14 limpeza e desempenho | 15 identidade visual e telas | 16 testes de navegador | 17 fotos | 18 fechamento.

Ordem de execução: 08 (feito) → 09 → 10 → 15 → 17 → 05, 06, 07 → 11 → 12 → 13 → 14 → 16 → 18.

## 7. Fora do escopo por enquanto
E-mail ao cliente (exige domínio próprio), ambiente de homologação, app mobile.

## 8. Decisões de porte e risco
Staging: não por enquanto (reavaliar no lançamento). Monitoramento de erros: sim (pedido 12). Playwright: só nos fluxos de login, checkout, pagamento e permissões. LGPD: sim, básica (pedido 11).

## 9. Segurança: quem vê o quê
- Quem está logado na loja é decidido num lugar só, `apps/clientes/sessao.py`: `cliente_da_sessao(request)` devolve o `Cliente` ou None e guarda em `request.cliente` (uma consulta por requisição). Conta apagada com a sessão aberta: sai da conta sem erro e o carrinho continua.
- Toda tela de cliente usa `login_cliente_required` (mesmo arquivo): sem login, guarda a página em `next` e vai para o login; pedido do htmx recebe 200 vazio com `HX-Redirect` para o login. Exceção: `/geocodificar/` responde 401 em JSON.
- Acesso por item: `/confirmacao/<id>/` e `/status/<id>/` filtram por `cliente=request.cliente`. Pedido de outro cliente, pedido sem cliente e número inexistente dão o mesmo 404, para não revelar se o pedido existe. `/meus-pedidos/` só lista os do dono.
- Decisão (pedido 06): os números de pedido continuam sequenciais e não há link público com código aleatório (UUID). Toda tela de pedido exige login e dono; um link público seria uma porta a mais. O número na mensagem do WhatsApp continua.
- Painel e `/admin/`: só contas staff do Django (`staff_member_required`); ser cliente logado não dá acesso.
- Login (pedido 07): a mesma mensagem para e-mail inexistente e senha errada, e sempre confere uma senha (o tempo de resposta não revela se a conta existe). Depois do login só volta (`next`) para endereço do próprio site.
- Limite de tentativas (`apps/clientes/limite.py`, no banco), na loja e no `/admin/login/`: 5 falhas do mesmo e-mail (ou usuário) em 15 minutos, ou 20 do mesmo IP somando loja e admin, bloqueiam por 15 minutos, mesmo com a senha certa. Login certo zera as falhas daquele e-mail. O IP vem do `X-Real-IP`, que o proxy do Railway sobrescreve; sem ele, vale só o limite por e-mail. Se um dia houver outro proxy na frente (ex.: CDN), reveja isso.
- Sessão: só `entrar_na_conta` (`sessao.py`) grava o cliente na sessão. Ela troca a chave (o carrinho continua) e guarda uma marca derivada da senha; marca ausente ou diferente sai da conta, então trocar a senha derruba as outras sessões. O `ClienteDaSessaoMiddleware` confere isso em toda página de quem está logado.
- Telas de cliente, login e cadastro respondem com `Cache-Control: no-store`. Sair da conta é só por POST, com csrf.
- Telas de conta e pedidos (pedido R4): Entrar mostra o erro ("E-mail ou senha incorretos." e o bloqueio do 07) dentro do cartão (`erro` no contexto, `role="alert"`), não em `messages`; só a boas-vindas continua flutuante. Todo campo de senha (login, cadastro, editar) tem o botão do olho e, em cadastro e editar, a lista de regras ao vivo ("Mínimo de 8 caracteres", "Não é só números"); os dois só aparecem com JavaScript (`static/js/conta.js`, carregado só nessas 3 telas) e quem confere a senha é sempre o servidor. Minha conta (perfil com iniciais, atalho "N em andamento", dados), Editar dados e Meus pedidos têm, no computador (lg), o menu lateral `templates/clientes/partials/menu_conta.html` (item atual com `aria-current="page"`); no celular ele não aparece.
- Meus pedidos: "Em andamento" (pendente, confirmado e em_entrega) e "Anteriores" (entregue e cancelado, 10 por página em `?pagina=N`), cada grupo do mais novo para o mais velho. A lista traz itens e produtos numa consulta só (`Prefetch`) e o cartão (`pedido_card.html`, montado por `_cartao` em `apps/pedidos/views.py`) não faz consulta nenhuma: o número de consultas não cresce com a quantidade de pedidos. Atualização automática só onde precisa: o cartão em andamento tem `hx-get="/status/<id>/" hx-trigger="every 15s"`; entregue e cancelado não levam nenhum atributo `hx-`, e como `/status/` devolve o mesmo cartão conforme a situação do momento, quando o pedido vira entregue a resposta já vem sem `hx-trigger` e a atualização para sozinha.
- HTTPS (só com DEBUG=False): http vira https, cookies de sessão e csrf com Secure, e HSTS de 1 dia (o navegador só aceita https nesse prazo), sem subdomínios nem preload. Plano: subir o HSTS para 1 ano depois de uma semana no ar sem problema (pedido 14).
- Teste guardião (`tests/test_rotas_guardiao.py`): percorre todas as rotas e falha se alguma não estiver classificada como pública, de cliente ou de staff; as de cliente e de staff são testadas com quem não pode entrar.

## 10. Estrutura de pastas
```
aquawoman/
├── apps/
│   ├── clientes/      # conta do cliente: cadastro, login, minha conta; sessao.py (quem está logado e o login_cliente_required), limite.py (tentativas de login), middleware.py (confere a conta em toda página)
│   ├── dashboard/     # painel da loja (staff)
│   ├── pedidos/       # carrinho, checkout, pedidos, estoque e status; pix.py (copia e cola e QR), whatsapp.py (link e mensagem do pedido), endereco.py; comando wait_for_db
│   └── produtos/      # catálogo, categorias, sitemap; consultas.py (busca, ordem, destaques da home, parecidos), context_processors.py (LOJA e categorias do menu); catalogo.py (carga), dados/ (CSV da carga); comando importar_catalogo; templatetags/visual.py (ícone provisório e nome curto por categoria) e loja.py (link do WhatsApp)
├── core/              # settings, urls, wsgi
├── tests/             # testes do pytest (fumaça, configuração, acesso por item, guardião de rotas, login e segurança) e conftest
├── templates/         # base.html, home e telas por app (com partials do HTMX)
├── static/            # vendor/leaflet (Leaflet 1.9.4 hospedado, com LICENSE), img (logo.png), js (main.js, busca.js, produto.js, produtos-lista.js, checkout.js, confirmacao.js, conta.js, painel.js), fonts (Nunito woff2 própria + licença OFL), src/input.css (entrada do Tailwind: @font-face e componentes), css/tailwind.css (gerado; não editar)
├── tailwind.config.js # cores, cantos, sombra e fonte da loja; arquivos onde o Tailwind procura classes
├── tools/             # executável do Tailwind, baixado em cada computador (fora do Git)
├── manage.py
├── requirements.txt
├── requirements-dev.txt  # ferramentas de desenvolvimento e CI (pytest, ruff, pip-audit)
├── pyproject.toml     # configuração do ruff e do pytest
├── runtime.txt        # versão do Python em produção
├── mise.toml          # configuração do gerenciador de versões mise
├── Procfile           # comando de start no Railway
├── README.md
├── .github/workflows/ci.yml  # CI: job lint-e-testes
├── .github/workflows/auditoria-semanal.yml  # pip-audit agendado (segunda, 08:17 Brasília)
├── .gitignore
├── .gitattributes
├── CLAUDE.md          # regras do Claude Code
├── estrutura.md       # este arquivo
└── .env.example       # nomes das variáveis de ambiente, com valores falsos
```
