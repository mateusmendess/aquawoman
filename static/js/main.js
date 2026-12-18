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

  // ── Aviso curto (#aviso no base.html, mesmo visual dos .alerta) ──
  // tipo "ok": some sozinho em 1,5 s. Tipo "atencao": fica até a pessoa fechar, como os erros de hoje.
  // O texto entra por textContent (nunca como HTML).
  var temporizadorAviso = null;

  function mostrarAviso(texto, tipo) {
    var caixa = document.getElementById('aviso');
    if (!caixa) return;
    clearTimeout(temporizadorAviso);
    caixa.textContent = '';

    var atencao = tipo === 'atencao';
    var alerta = document.createElement('div');
    alerta.className = 'pointer-events-auto alerta shadow-xl ' + (atencao ? 'alerta-erro' : 'alerta-ok');

    var icone = document.createElement('i');
    icone.className = 'ti ' + (atencao ? 'ti-alert-triangle' : 'ti-circle-check');
    icone.setAttribute('aria-hidden', 'true');
    alerta.appendChild(icone);

    var mensagem = document.createElement('div');
    mensagem.className = 'flex-1';
    mensagem.textContent = texto;
    alerta.appendChild(mensagem);

    if (atencao) {
      var fechar = document.createElement('button');
      fechar.type = 'button';
      fechar.className = 'shrink-0 -my-1 -mr-1 w-9 h-9 rounded-full hover:bg-red-100';
      fechar.setAttribute('aria-label', 'Fechar aviso');
      fechar.setAttribute('data-acao', 'fechar-aviso');
      var x = document.createElement('i');
      x.className = 'ti ti-x';
      x.setAttribute('aria-hidden', 'true');
      fechar.appendChild(x);
      alerta.appendChild(fechar);
    } else {
      temporizadorAviso = setTimeout(function () { caixa.textContent = ''; }, 1500);
    }
    caixa.appendChild(alerta);
  }

  function fecharAviso() {
    var caixa = document.getElementById('aviso');
    if (caixa) caixa.textContent = '';
  }
  ACOES['fechar-aviso'] = fecharAviso;

  // Adicionou ao carrinho (resposta 2xx do POST "adicionar"): aviso de sucesso.
  document.body.addEventListener('htmx:afterRequest', function (e) {
    var req = e.detail.requestConfig;
    if (e.detail.successful && req && req.path && req.path.includes('adicionar')) {
      mostrarAviso('Produto adicionado ao carrinho', 'ok');
    }
  });

  // O servidor manda o evento "avisoCarrinho" quando a quantidade pedida passou do estoque (resposta 409).
  document.body.addEventListener('avisoCarrinho', function (e) {
    mostrarAviso(e.detail.value, 'atencao');
  });

  // ── Menu "Mais" da barra de categorias (<details>): fecha com Esc e ao clicar fora ──
  document.addEventListener('click', function (e) {
    document.querySelectorAll('.js-menu-mais[open]').forEach(function (menu) {
      if (!menu.contains(e.target)) menu.removeAttribute('open');
    });
  });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    document.querySelectorAll('.js-menu-mais[open]').forEach(function (menu) {
      menu.removeAttribute('open');
      var resumo = menu.querySelector('summary');
      if (resumo) resumo.focus();
    });
  });

  // ── Categoria ativa (barra azul do computador e faixa de pílulas do celular) ──
  // O servidor já entrega o ativo certo; aqui ele só é mantido em dia depois de uma troca do htmx ou do "voltar".
  // Regra, só em /produtos/: sem `categoria` na URL = "Todas"; exatamente uma = ela; duas ou mais = nenhuma.
  function marcarCategoriaAtiva(semRolar) {
    if (location.pathname !== '/produtos/') return;
    var slugs = [];
    new URLSearchParams(location.search).getAll('categoria').forEach(function (s) {
      if (s && slugs.indexOf(s) === -1) slugs.push(s);
    });
    var ativa = slugs.length === 0 ? 'todas' : (slugs.length === 1 ? slugs[0] : null);

    document.querySelectorAll('a[data-categoria]').forEach(function (link) {
      if (link.dataset.categoria === ativa) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    // O "Mais" também fica ativo quando a categoria ativa só aparece dentro dele: está na lista dele e a cópia
    // na própria barra não está à mostra (nas telas largas as categorias 4 a 7 saem do "Mais" e vão para a barra).
    document.querySelectorAll('[data-categoria-mais]').forEach(function (mais) {
      var seletor = '[data-categoria="' + ativa + '"]';
      var noMais = ativa && ativa !== 'todas' && mais.parentNode.querySelector('.cat-mais-item' + seletor);
      var naBarra = ativa && document.querySelector('a.cat-barra' + seletor);
      if (noMais && !(naBarra && naBarra.offsetParent !== null)) mais.setAttribute('aria-current', 'true');
      else mais.removeAttribute('aria-current');
    });
    // Na faixa do celular, o ativo rola para o meio (sem animar se a pessoa pediu menos movimento).
    var pilula = document.querySelector('.faixa-categorias .pilula-cat[aria-current]');
    if (pilula && pilula.offsetParent !== null && semRolar !== true) {
      var semMovimento = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      pilula.scrollIntoView({ inline: 'center', block: 'nearest', behavior: semMovimento ? 'auto' : 'smooth' });
    }
  }
  function atualizarCategoriaAtiva() { marcarCategoriaAtiva(false); }
  atualizarCategoriaAtiva();
  ['htmx:afterSwap', 'htmx:pushedIntoHistory', 'htmx:historyRestore'].forEach(function (nome) {
    document.body.addEventListener(nome, atualizarCategoriaAtiva);
  });
  window.addEventListener('popstate', atualizarCategoriaAtiva);
  // Ao girar o celular ou mudar a janela, o "Mais" pode passar a (ou deixar de) mostrar a categoria: sem rolar a faixa.
  window.addEventListener('resize', function () { marcarCategoriaAtiva(true); });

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
