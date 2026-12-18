// JavaScript comum a todas as páginas (carregado pelo base.html).
// Regra do projeto: nada de <script> nem onclick dentro das páginas. O HTML só marca o botão
// com data-acao="nome" e o JS escuta o clique (delegação de eventos em document).
'use strict';

// Lê o token CSRF da <meta name="csrf-token"> do <head>. É a única função global do arquivo:
// o checkout.js (outro arquivo) também precisa dela para os fetch POST.
function csrfToken() {
  var meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute('content') : '';
}

(function () {
  // ── Menu mobile ──
  function alternarMenu() {
    var menu = document.getElementById('mobile-menu');
    var escondido = menu.classList.toggle('hidden');
    document.getElementById('btn-menu').setAttribute('aria-expanded', escondido ? 'false' : 'true');
  }

  var ACOES = { 'alternar-menu': alternarMenu };

  document.addEventListener('click', function (e) {
    var alvo = e.target.closest('[data-acao]');
    if (alvo && ACOES[alvo.dataset.acao]) ACOES[alvo.dataset.acao](alvo, e);
  });

  // ── Contador do carrinho (o servidor manda o evento htmx "atualizarContador") ──
  document.body.addEventListener('atualizarContador', function (e) {
    var qtd = e.detail.value;
    var c1 = document.getElementById('carrinho-contador');
    var c2 = document.getElementById('carrinho-contador-mobile');
    if (c1) c1.textContent = qtd;
    if (c2) c2.textContent = qtd;
  });

  // ── Aviso "Produto adicionado!" ──
  document.body.addEventListener('htmx:afterRequest', function (e) {
    if (e.detail.successful && e.detail.requestConfig && e.detail.requestConfig.path && e.detail.requestConfig.path.includes('adicionar')) {
      var toast = document.getElementById('toast');
      if (toast) {
        toast.style.display = 'block';
        setTimeout(function () { toast.style.display = 'none'; }, 1500);
      }
    }
  });

  // ── Mensagens do Django ──
  // Erro e aviso ficam na tela até o usuário fechar; os demais saem sozinhos.
  document.querySelectorAll('.django-message').forEach(function (msg) {
    var fechar = msg.querySelector('.js-fechar-mensagem');
    if (fechar) {
      fechar.addEventListener('click', function () { msg.remove(); });
      return;
    }
    setTimeout(function () {
      msg.style.transition = 'opacity 0.5s';
      msg.style.opacity = '0';
      setTimeout(function () { msg.remove(); }, 500);
    }, 3000);
  });
})();
