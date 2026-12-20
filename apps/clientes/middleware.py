from .sessao import cliente_da_sessao


class ClienteDaSessaoMiddleware:
    """Confere a conta em toda página de quem está logado: conta apagada ou senha trocada sai na hora."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.session.get('cliente_id'):
            cliente_da_sessao(request)
        return self.get_response(request)
