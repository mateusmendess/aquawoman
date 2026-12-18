// JavaScript da página /produtos/. Os filtros, a ordenação e o "Mostrar mais" são do htmx
// (atributos hx-* no HTML); aqui fica só o que o htmx não faz sozinho:
//   - "Mostrar mais": leva o foco do teclado ao primeiro cartão novo (o botão antigo some da tela);
//   - filtros do celular: depois de aplicar, volta ao topo do resultado.
(function () {
  'use strict';

  var cartoesAntes = 0;

  // Antes de acrescentar os cartões, guarda quantos já havia.
  document.body.addEventListener('htmx:beforeSwap', function (e) {
    if (e.detail.target && e.detail.target.id === 'grade-produtos') {
      cartoesAntes = e.detail.target.querySelectorAll('article').length;
    }
  });

  document.body.addEventListener('htmx:afterSwap', function (e) {
    var alvo = e.detail.target;
    if (!alvo) return;

    if (alvo.id === 'grade-produtos') {
      var primeiroNovo = alvo.querySelectorAll('article')[cartoesAntes];
      var link = primeiroNovo && primeiroNovo.querySelector('h3 a');
      if (link) link.focus();
    } else if (alvo.id === 'catalogo' && window.matchMedia('(max-width: 767px)').matches) {
      // No celular os filtros ficam acima da grade: mostra o começo do resultado.
      alvo.scrollIntoView({ block: 'start' });
    }
  });
})();
