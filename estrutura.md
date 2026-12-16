# Estrutura do Aquawoman

Documento de referência do sistema. Atualizado no mesmo PR sempre que um pedido mudar regra de negócio, modelo de dados, módulo ou estrutura de pastas.

## 1. O que o sistema faz
E-commerce de uma loja física de produtos de limpeza, descartáveis e piscina. O cliente navega pelo catálogo, monta o carrinho, escolhe entrega (com ponto no mapa) ou retirada na loja, escolhe a forma de pagamento (dinheiro, Pix ou cartão na entrega, ou Pix/cartão online pelo Mercado Pago) e acompanha o status do pedido. A loja recebe um e-mail a cada pedido novo e gerencia os pedidos num painel próprio.

## 2. Stack
- Python + Django 6.0; banco SQLite local e PostgreSQL em produção (dj-database-url).
- Templates HTML + HTMX + JavaScript; Tailwind CSS (hoje pelo CDN de desenvolvimento, a trocar); Leaflet/OpenStreetMap no mapa de entrega.
- Mercado Pago (Checkout Pro), Resend (e-mail da loja), Cloudinary (fotos de produto).
- Gunicorn + WhiteNoise; deploy no Railway direto da main.
- Testes e qualidade: pytest + pytest-django, ruff e pip-audit; CI ativo no GitHub Actions (job `lint-e-testes`: ruff, check do Django, migrações em dia, pytest com PostgreSQL e pip-audit, que avisa nos PRs comuns, bloqueia o PR que muda `requirements*.txt` e roda toda segunda-feira por agenda no workflow `auditoria-semanal.yml`).

## 3. Regras de negócio (estado atual; as marcadas com * mudam na auditoria)
- Catálogo: produto pertence a uma categoria; só produtos e categorias ativos aparecem no site.
- Carrinho guardado na sessão do navegador: só o id e a quantidade de cada produto. Preço, nome e situação vêm sempre do banco (preço atual). A quantidade é inteira, de 1 até o estoque do produto; acima do estoque é bloqueado (adicionar no limite responde 409). Produto inativo, apagado ou sem estoque sai do carrinho na próxima leitura, com aviso ao cliente. As rotas que mudam o carrinho (adicionar, atualizar, remover) aceitam só POST.
- Checkout: entrar na página (GET) não grava nada no cliente. No envio, o servidor valida nome, telefone, recebimento (entrega com endereço obrigatório, ou retirada, que grava "Retirada na loja" sem coordenadas) e forma de pagamento (dinheiro/Pix/cartão na entrega; Pix/cartão online); valor fora disso é erro. Antes de gravar relê preço, situação e estoque; se algo mudou, volta ao carrinho sem gravar. Pedido e itens são gravados numa transação só (tudo ou nada), com total em Decimal a partir do banco; o carrinho só é limpo depois de gravar, e o e-mail da loja sai depois do commit. Na mesma transação o estoque é reservado (ver Estoque); se faltar, nada é gravado e o cliente volta ao carrinho com aviso.
- Cliente cria conta própria (modelo `Cliente`, separado dos usuários do Django) e faz login por sessão.
- Pedido nasce `pendente`; a loja avança para `confirmado`, `em_entrega`, `entregue` ou `cancelado` no painel. Toda mudança de status passa por `mudar_status` (`apps/pedidos/estoque.py`), e a rota do painel só aceita POST. No admin do Django, status e itens do pedido são só leitura.
- * Pagamento online: hoje a rota de sucesso confirma o pedido sem consultar o Mercado Pago (corrigir no pedido 05).
- Estoque: baixa ao criar o pedido, com os produtos travados no banco (`select_for_update`), e marca `estoque_reservado`. Cancelar devolve uma vez só; reabrir um cancelado reserva de novo ou é recusado se faltar estoque. Os outros status não mexem no estoque. Pedido online abandonado segura o estoque até ser cancelado (prazo: pedido 05).
- * Exceção à regra de status: as rotas de pagamento ainda gravam `confirmado` direto (passar a usar `mudar_status` no pedido 05).
- * Catálogo: hoje carregado por um script que apaga tudo (`cadastrar_produtos.py`); será trocado por um comando de importação seguro (pedido 10).
- Painel da loja: só para contas staff do Django (duas contas: a da dona da loja e a do dono do projeto).
- Notificação: só e-mail para a loja a cada pedido novo.

## 4. Modelos de dados
- `produtos.Categoria`: nome, slug (único), icone, ativo.
- `produtos.Produto`: nome, slug (único), descricao, preco, estoque, categoria (FK, PROTECT), foto (Cloudinary), ativo, destaque, criado_em, atualizado_em.
- `clientes.Cliente`: nome, email (único), telefone, endereco, latitude, longitude, senha_hash, criado_em.
- `pedidos.Pedido`: nome, telefone, endereco, status, estoque_reservado (sim/não), forma_recebimento, forma_pagamento, total, latitude, longitude, cliente (FK, SET_NULL), criado_em, atualizado_em.
- `pedidos.ItemPedido`: pedido (FK, CASCADE), produto (FK, PROTECT), quantidade, preco_unitario.

## 5. Módulos e rotas
| App | Rotas principais |
|---|---|
| produtos | `/` (home), `/produtos/` (lista com filtro) |
| pedidos | `/carrinho/...`, `/checkout/`, `/confirmacao/<id>/`, `/meus-pedidos/`, `/status/<id>/`, `/geocodificar/` |
| clientes | `/cadastro/`, `/login/`, `/logout/`, `/minha-conta/`, `/editar-conta/`, `/salvar-localizacao/` |
| pagamentos | `/pagamento/criar/<id>/`, `/pagamento/sucesso|falha|pendente/<id>/`, `/pagamento/webhook/` |
| dashboard | `/painel/`, `/painel/pedido/<id>/status/` |
| core | `/admin/`, `/sitemap.xml`, `/robots.txt` |

## 6. Plano da auditoria (um PR por pedido)
01 base do fluxo e higiene do Git | 02 CI e qualidade | 03 dependências com falha | 04 licença | 05 pagamento verificado | 06 acesso por item | 07 login, sessão e segurança | 08 carrinho e checkout | 09 estoque e status | 10 catálogo novo | 11 LGPD | 12 monitoramento | 13 e-mail | 14 limpeza e desempenho | 15 identidade visual e telas | 16 testes de navegador | 17 fotos | 18 fechamento.

Ordem de execução: 08 (feito) → 09 → 10 → 15 → 17 → 05, 06, 07 → 11 → 12 → 13 → 14 → 16 → 18.

## 7. Fora do escopo por enquanto
E-mail ao cliente (exige domínio próprio), botão de WhatsApp, ambiente de homologação, app mobile.

## 8. Decisões de porte e risco
Staging: não por enquanto (reavaliar no lançamento). Monitoramento de erros: sim (pedido 12). Playwright: só nos fluxos de login, checkout, pagamento e permissões. LGPD: sim, básica (pedido 11).

## 9. Estrutura de pastas
```
aquawoman/
├── apps/
│   ├── clientes/      # conta do cliente: cadastro, login, minha conta, localização
│   ├── dashboard/     # painel da loja (staff)
│   ├── pagamentos/    # Mercado Pago: preferência, retornos e webhook
│   ├── pedidos/       # carrinho, checkout, pedidos, estoque e status; comando wait_for_db
│   └── produtos/      # catálogo, categorias, sitemap
├── core/              # settings, urls, wsgi
├── tests/             # testes do pytest (fumaça, configuração) e conftest
├── templates/         # base.html, home e telas por app (com partials do HTMX)
├── static/            # img (logo.png), js (main.js); css existe só com .gitkeep (o Tailwind vem por CDN)
├── cadastrar_produtos.py  # script antigo de carga (será removido no pedido 10)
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
