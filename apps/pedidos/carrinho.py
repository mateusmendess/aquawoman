from decimal import Decimal

from apps.produtos.models import Produto

CARRINHO_SESSION_KEY = 'carrinho'


def _normalizar(bruto):
    # A sessão guarda só {"<id>": {"quantidade": int}}. Sessões antigas ainda têm
    # 'preco' e 'nome': esses campos são ignorados (preço e nome vêm sempre do banco).
    limpo = {}
    if not isinstance(bruto, dict):
        return limpo
    for chave, valor in bruto.items():
        try:
            produto_id = str(int(chave))
            quantidade = int(valor.get('quantidade', 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if quantidade > 0:
            limpo[produto_id] = {'quantidade': quantidade}
    return limpo


class Carrinho:
    def __init__(self, request):
        self.session = request.session
        bruto = self.session.get(CARRINHO_SESSION_KEY)
        self.carrinho = _normalizar(bruto)
        # Nomes dos produtos que saíram (None = produto apagado) ou tiveram a
        # quantidade ajustada ao estoque na última leitura, para a view avisar.
        self.removidos = []
        self.ajustados = []
        self._itens = None
        if bruto is not None and bruto != self.carrinho:
            self.salvar()

    def salvar(self):
        self.session[CARRINHO_SESSION_KEY] = self.carrinho
        self.session.modified = True
        self._itens = None

    def adicionar(self, produto, quantidade=1):
        """Soma ao carrinho sem passar do estoque. Devolve True se somou tudo o que foi pedido."""
        if not produto.ativo or produto.estoque <= 0 or quantidade < 1:
            return False
        produto_id = str(produto.id)
        atual = self.carrinho.get(produto_id, {}).get('quantidade', 0)
        nova = min(atual + quantidade, produto.estoque)
        if nova != atual:
            self.carrinho[produto_id] = {'quantidade': nova}
            self.salvar()
        return nova == atual + quantidade

    def definir_quantidade(self, produto, quantidade):
        """Troca a quantidade de um item já no carrinho (0 remove; acima do estoque fica no estoque).
        Devolve True se ficou exatamente como pedido."""
        produto_id = str(produto.id)
        if produto_id not in self.carrinho:
            return False
        if quantidade <= 0:
            self.remover(produto)
            return True
        if not produto.ativo or produto.estoque <= 0:
            self.remover(produto)
            return False
        nova = min(quantidade, produto.estoque)
        self.carrinho[produto_id] = {'quantidade': nova}
        self.salvar()
        return nova == quantidade

    def remover(self, produto):
        produto_id = str(produto.id)
        if produto_id in self.carrinho:
            del self.carrinho[produto_id]
            self.salvar()

    def itens(self, recarregar=False):
        """Lê os produtos do banco numa consulta só. Tira do carrinho o que sumiu, está
        inativo ou sem estoque, e limita cada quantidade ao estoque atual."""
        if self._itens is not None and not recarregar:
            return self._itens
        produtos = Produto.objects.select_related('categoria').filter(id__in=self.carrinho.keys())
        produto_map = {str(p.id): p for p in produtos}
        self.removidos = []
        self.ajustados = []
        itens = []
        mudou = False
        for produto_id, item in list(self.carrinho.items()):
            produto = produto_map.get(produto_id)
            if produto is None or not produto.ativo or produto.estoque <= 0:
                self.removidos.append(produto.nome if produto else None)
                del self.carrinho[produto_id]
                mudou = True
                continue
            quantidade = item['quantidade']
            if quantidade > produto.estoque:
                quantidade = produto.estoque
                self.carrinho[produto_id] = {'quantidade': quantidade}
                self.ajustados.append(produto.nome)
                mudou = True
            itens.append({
                'produto': produto,
                'quantidade': quantidade,
                'preco': produto.preco,
                'subtotal': produto.preco * quantidade,
            })
        if mudou:
            self.salvar()
        self._itens = itens
        return itens

    def __iter__(self):
        return iter(self.itens())

    def __len__(self):
        return sum(item['quantidade'] for item in self.carrinho.values())

    def total(self):
        return sum((item['subtotal'] for item in self.itens()), Decimal('0'))

    def limpar(self):
        self.session.pop(CARRINHO_SESSION_KEY, None)
        self.session.modified = True
        self.carrinho = {}
        self._itens = None
