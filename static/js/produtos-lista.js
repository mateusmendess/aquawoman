// JavaScript da página /produtos/: busca, botão de limpar e filtro de categorias.
// Os elementos são marcados no HTML com data-acao (botões) e com as classes js-busca e
// js-filtro-categoria (campos). Nenhum onclick/oninput dentro da página.
(function () {
  'use strict';

  function toggleFiltro() {
    var menu = document.getElementById('dropdown-categorias');
    var icon = document.getElementById('icon-chevron');
    var aberto = !menu.classList.contains('hidden');
    menu.classList.toggle('hidden');
    icon.style.transform = aberto ? 'rotate(0deg)' : 'rotate(180deg)';
  }

  function atualizarFiltros() {
    var checks = document.querySelectorAll('.cat-check:checked');
    var slugs = Array.from(checks).map(c => c.value);
    var nomes = Array.from(checks).map(c => c.dataset.nome);

    // Atualiza tags
    var tagsDiv = document.getElementById('tags-categorias');
    tagsDiv.innerHTML = '';
    nomes.forEach(function (nome, i) {
      var tag = document.createElement('span');
      tag.className = 'inline-flex items-center gap-2 bg-gelo text-marinho text-xs font-medium px-3 py-1.5 rounded-full border border-ciano';
      tag.textContent = nome;
      var remover = document.createElement('button');
      remover.type = 'button';
      remover.className = 'rounded-full px-1 hover:text-red-700 transition';
      remover.setAttribute('aria-label', 'Remover filtro ' + nome);
      remover.innerHTML = '<span aria-hidden="true">✕</span>';
      remover.addEventListener('click', function () { removerFiltro(slugs[i]); });
      tag.appendChild(remover);
      tagsDiv.appendChild(tag);
    });

    // Dispara HTMX
    var url = '/produtos/';
    if (slugs.length > 0) {
      url += '?' + slugs.map(s => 'categoria=' + s).join('&');
    }
    htmx.ajax('GET', url, {target: '#lista-produtos', swap: 'innerHTML'});
  }

  function removerFiltro(slug) {
    var check = document.querySelector('.cat-check[value="' + slug + '"]');
    if (check) {
      check.checked = false;
      atualizarFiltros();
    }
  }

  function toggleBtnLimpar(input) {
    document.getElementById('btn-limpar-busca').style.display = input.value ? 'block' : 'none';
  }

  function limparBusca() {
    var input = document.getElementById('input-busca');
    input.value = '';
    document.getElementById('btn-limpar-busca').style.display = 'none';
    htmx.ajax('GET', '/produtos/', {target: '#lista-produtos', swap: 'innerHTML'});
  }

  var ACOES = {
    'alternar-filtro': toggleFiltro,
    'limpar-busca': limparBusca,
  };

  // Um único ouvinte de clique para a página: botões com data-acao + fechar o filtro ao clicar fora.
  document.addEventListener('click', function (e) {
    var alvo = e.target.closest('[data-acao]');
    if (alvo && ACOES[alvo.dataset.acao]) ACOES[alvo.dataset.acao](alvo, e);

    if (!e.target.closest('#filtro-wrapper')) {
      document.getElementById('dropdown-categorias').classList.add('hidden');
      document.getElementById('icon-chevron').style.transform = 'rotate(0deg)';
    }
  });

  // Campos: o botão X da busca aparece quando há texto; marcar categoria atualiza a lista.
  document.addEventListener('input', function (e) {
    if (e.target.closest('.js-busca')) toggleBtnLimpar(e.target);
  });
  document.addEventListener('change', function (e) {
    if (e.target.closest('.js-filtro-categoria')) atualizarFiltros();
  });
})();
