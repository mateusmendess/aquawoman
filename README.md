# 🛒 Aquawoman

> E-commerce completo de produtos de limpeza e descartáveis com entrega em Parauapebas/PA. Sistema com loja, carrinho, checkout em etapas, Pix, pedido pelo WhatsApp e painel administrativo.

[![Deploy](https://img.shields.io/badge/deploy-railway-6366f1?style=for-the-badge&logo=railway)](https://aquawoman.up.railway.app)
[![Python](https://img.shields.io/badge/Python-3.x-3776ab?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![Django](https://img.shields.io/badge/Django-6.0-092e20?style=for-the-badge&logo=django&logoColor=white)](https://djangoproject.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169e1?style=for-the-badge&logo=postgresql&logoColor=white)](https://postgresql.org)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-38bdf8?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com)
[![HTMX](https://img.shields.io/badge/HTMX-36c?style=for-the-badge)](https://htmx.org)
[![Railway](https://img.shields.io/badge/Railway-6366f1?style=for-the-badge&logo=railway&logoColor=white)](https://railway.app)

---

## 🌐 Demo

**Acesse o projeto online:** [aquawoman.up.railway.app](https://aquawoman.up.railway.app)

---

## 📸 Screenshots & GIFs

> *Em breve: screenshots e GIFs do fluxo completo*

---

## 🚀 Funcionalidades

### Loja
- Lista de produtos com filtros (várias categorias, só em estoque), ordenação e "Mostrar mais" via HTMX, com os filtros na URL
- Busca com sugestões enquanto digita, em todas as páginas da loja
- Página própria de cada produto, com escolha da quantidade e produtos parecidos
- Grid responsivo — 2 colunas no celular, 3 no desktop
- Selos nos cartões: destaque, "Últimas N" e "Sem estoque" (botão desabilitado)

### Carrinho
- Adicionar, remover e atualizar quantidades em tempo real via HTMX
- Barra fixa com o total no celular; aviso de itens ajustados ao estoque
- Contador do carrinho atualizado instantaneamente no navbar (desktop e mobile)
- Acessível sem login — bloqueio apenas no checkout

### Checkout
- Três etapas (Entrega, Pagamento, Revisar), com dados do cliente preenchidos automaticamente; funciona também sem JavaScript
- Opção de entrega em casa ou retirada na loja
- Endereço em campos separados, com opção de salvar na conta
- Endereço com sugestões ao digitar e mapa do Google com o pino no centro (também em Editar dados); sem mapa, o endereço é só digitado
- Opções de pagamento: Pix agora (QR Code e "copia e cola" com o valor), ou Pix, cartão e dinheiro (com troco) na entrega
- Pedido gravado na hora e mensagem pronta para enviar à loja pelo WhatsApp

### Autenticação de clientes
- Cadastro, login e logout
- Modelo `Cliente` customizado separado do `User` do Django
- Proteção de rotas com decorator personalizado

### Meus Pedidos
- Histórico completo de pedidos do cliente
- Barra de progresso visual com status em tempo real (Aguardando → Confirmado → Em entrega → Entregue)

### Painel administrativo
- Dashboard com métricas: pedidos hoje, faturamento, total de pedidos, estoque baixo
- Tabela de pedidos com itens inline em pílulas
- Atualização de status via dropdown com submit automático
- Cards responsivos no mobile (sem tabela horizontal)
- Mapa de rota por pedido com distância e tempo estimado (OSRM)
- Paginação de pedidos
- Alerta de estoque baixo (≤ 10 unidades)
- Decremento automático de estoque ao marcar pedido como entregue

### Integrações
- **Pix sem intermediário** — BR Code estático gerado pelo próprio site, com QR Code (segno)
- **Resend** — emails transacionais (Railway bloqueia SMTP)
- **Cloudinary** — armazenamento de imagens dos produtos
- **Google Maps** — busca de endereço e mapa da entrega
- **OpenStreetMap** — mapa do painel
- **OSRM** — cálculo de rota e tempo de entrega

---

## 🛠️ Tecnologias

| Camada | Tecnologia |
|---|---|
| Backend | Python, Django 6.0 |
| Banco de dados | SQLite (local) / PostgreSQL (produção) |
| Frontend | Tailwind CSS, HTMX, JavaScript |
| Mapas | Google Maps (endereço de entrega); Leaflet.js, OpenStreetMap e OSRM (painel) |
| Pagamentos | Pix (BR Code estático, QR com segno) |
| Email | Resend |
| Imagens | Cloudinary |
| Deploy | Railway |

---

## 📁 Estrutura do projeto

```
aquawoman/
├── apps/
│   ├── clientes/               # Autenticação e perfil do cliente
│   │   ├── migrations/
│   │   ├── admin.py
│   │   ├── models.py
│   │   ├── urls.py
│   │   └── views.py
│   ├── dashboard/              # Painel administrativo
│   │   ├── migrations/
│   │   ├── admin.py
│   │   ├── models.py
│   │   ├── urls.py
│   │   └── views.py
│   ├── pedidos/                # Carrinho, checkout e pedidos
│   │   ├── management/
│   │   │   └── commands/
│   │   │       └── wait_for_db.py
│   │   ├── migrations/
│   │   ├── admin.py
│   │   ├── carrinho.py
│   │   ├── context_processors.py
│   │   ├── endereco.py
│   │   ├── models.py
│   │   ├── pix.py
│   │   ├── urls.py
│   │   ├── views.py
│   │   └── whatsapp.py
│   └── produtos/               # Catálogo e categorias
│       ├── migrations/
│       ├── admin.py
│       ├── consultas.py
│       ├── context_processors.py
│       ├── models.py
│       ├── sitemaps.py
│       ├── urls.py
│       └── views.py
├── core/                       # Settings, URLs e configurações
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
├── static/
│   ├── css/
│   ├── img/
│   │   ├── logo.png
│   │   └── google-maps.svg     # atribuição oficial do Google
│   ├── vendor/
│   │   └── leaflet/            # Leaflet 1.9.4 hospedado (BSD-2)
│   └── js/
│       ├── main.js
│       ├── busca.js
│       ├── produto.js
│       ├── produtos-lista.js
│       ├── checkout.js
│       ├── endereco.js
│       └── painel.js
├── staticfiles/                # Arquivos estáticos coletados (produção)
├── templates/
│   ├── clientes/
│   │   ├── cadastro.html
│   │   ├── editar_conta.html
│   │   ├── login.html
│   │   └── minha_conta.html
│   ├── dashboard/
│   │   └── home.html
│   ├── partials/               # busca, faixa de categorias, endereco.html
│   ├── pedidos/
│   │   ├── partials/
│   │   │   ├── itens_carrinho.html
│   │   │   └── pedido_card.html
│   │   ├── carrinho.html
│   │   ├── checkout.html
│   │   ├── confirmacao.html
│   │   └── meus_pedidos.html
│   ├── produtos/
│   │   ├── partials/
│   │   │   └── lista_produtos.html
│   │   └── lista.html
│   ├── base.html
│   └── home.html
├── .env                        # Variáveis de ambiente (não versionado)
├── .gitignore
├── db.sqlite3
├── manage.py
├── mise.toml
├── Procfile
├── README.md
├── requirements.txt
├── robots.txt
└── runtime.txt
```

---

## ⚙️ Como rodar localmente

### Pré-requisitos

- Python 3.10+
- pip
- Git

### Passo a passo

**1. Clone o repositório**
```bash
git clone https://github.com/mateusmendess/aquawoman.git
cd aquawoman
```

**2. Crie e ative o ambiente virtual**
```bash
python -m venv venv

# Windows (Git Bash)
source venv/Scripts/activate

# Linux/Mac
source venv/bin/activate
```

**3. Instale as dependências**
```bash
pip install -r requirements.txt
```

**4. Configure as variáveis de ambiente**

Crie um arquivo `.env` na raiz do projeto:
```env
SECRET_KEY=sua-chave-secreta
DEBUG=True
DATABASE_URL=sqlite:///db.sqlite3
CLOUDINARY_URL=cloudinary://...
PIX_CHAVE=sua-chave-pix-aleatoria
PIX_NOME_RECEBEDOR=NOME DA LOJA
PIX_CIDADE=CIDADE DA LOJA
GOOGLE_MAPS_CHAVE_NAVEGADOR=sua-chave-do-mapa
GOOGLE_MAPS_CHAVE_SERVIDOR=sua-chave-da-busca
RESEND_API_KEY=sua-chave
EMAIL_DESTINATARIO=seu@email.com
```

**5. Rode as migrations**
```bash
python manage.py migrate
```

**6. Crie um superusuário**
```bash
python manage.py createsuperuser
```

**7. Rode o projeto**
```bash
python manage.py runserver
```

**8. Acesse no navegador**
```
http://localhost:8000
```

---

## 🎨 Mudar o visual

O estilo do site é o arquivo `static/css/tailwind.css`, **gerado** pelo Tailwind e guardado no Git (a hospedagem não roda o Tailwind). Não edite esse arquivo à mão.

Gere de novo sempre que mudar uma classe (em template, JavaScript ou Python), o `tailwind.config.js` (cores) ou o `static/src/input.css` (estilos próprios). Depois commite o CSS junto. Se esquecer de gerar, o CI falha.

**1. Baixar o executável (só na primeira vez; a pasta `tools/` fica fora do Git)**

Versão `3.4.19`, a mesma do CI. Confira o resultado do hash com o arquivo [`sha256sums.txt`](https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.19/sha256sums.txt) do release.

```powershell
# Windows (PowerShell)
New-Item -ItemType Directory -Force tools
curl.exe -L -o tools/tailwindcss.exe https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.19/tailwindcss-windows-x64.exe
Get-FileHash tools/tailwindcss.exe -Algorithm SHA256
```

```bash
# Linux
mkdir -p tools
curl -L -o tools/tailwindcss https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.19/tailwindcss-linux-x64
sha256sum tools/tailwindcss
chmod +x tools/tailwindcss
```

**2. Gerar o CSS**

```bash
# Windows (PowerShell ou Git Bash) e Linux
tools/tailwindcss -c tailwind.config.js -i static/src/input.css -o static/css/tailwind.css --minify
```

---

## 🔮 Próximas melhorias

- Avaliações e comentários nos produtos
- Cupons de desconto
- Notificações push de status do pedido
- Relatórios de vendas com gráficos
- App mobile (PWA)

---

## 👨‍💻 Autor

Feito por **Mateus Mendes**

[![GitHub](https://img.shields.io/badge/GitHub-mateusmendess-181717?style=for-the-badge&logo=github)](https://github.com/mateusmendess)

---

## 📄 Licença

Copyright (c) 2026. Todos os direitos reservados.

O código-fonte deste repositório está disponível publicamente apenas para consulta e demonstração (portfólio). Não é permitido copiar, modificar, distribuir ou usar este código, no todo ou em parte, sem autorização prévia e por escrito do autor.

**Terceiros:** o [Leaflet](https://leafletjs.com) (pasta `static/vendor/leaflet/`) é distribuído sob a licença BSD 2-Clause, cujo texto está em `static/vendor/leaflet/LICENSE`; a frase acima não se aplica a ele.
