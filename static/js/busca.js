// Busca com sugestões (campo do topo e da home). O HTML traz o <form data-busca> com o campo
// role="combobox"; as sugestões chegam por htmx (hx-get em /produtos/sugestoes/) dentro do
// role="listbox". Este arquivo cuida só do teclado e do estado de acessibilidade:
//   setas cima/baixo movem o destaque, Enter abre o item destacado (sem destaque, envia a busca),
//   Esc fecha, Tab e clique fora fecham. O foco nunca fica preso.
(function () {
  'use strict';

  var MINIMO_CARACTERES = 2;

  function iniciar(form) {
    var campo = form.querySelector('[role="combobox"]');
    var lista = document.getElementById(campo.getAttribute('aria-controls'));
    var destaque = -1;

    function opcoes() {
      return Array.prototype.filter.call(lista.querySelectorAll('[role="option"]'), function (o) {
        return o.getAttribute('aria-disabled') !== 'true';
      });
    }

    function marcar(indice) {
      var itens = opcoes();
      itens.forEach(function (item, i) {
        item.setAttribute('aria-selected', i === indice ? 'true' : 'false');
      });
      destaque = indice;
      if (indice >= 0 && itens[indice]) {
        campo.setAttribute('aria-activedescendant', itens[indice].id);
        itens[indice].scrollIntoView({ block: 'nearest' });
      } else {
        campo.removeAttribute('aria-activedescendant');
      }
    }

    function mostrar(aberta) {
      lista.hidden = !aberta;
      campo.setAttribute('aria-expanded', aberta ? 'true' : 'false');
      if (!aberta) marcar(-1);
    }

    function fechar() {
      mostrar(false);
    }

    // Chegou resposta nova do servidor: abre se houver algo para mostrar.
    lista.addEventListener('htmx:afterSwap', function () {
      destaque = -1;
      campo.removeAttribute('aria-activedescendant');
      var texto = campo.value.trim();
      mostrar(texto.length >= MINIMO_CARACTERES && lista.querySelector('[role="option"]') !== null);
    });

    campo.addEventListener('input', function () {
      if (campo.value.trim().length < MINIMO_CARACTERES) {
        lista.textContent = '';
        fechar();
      }
    });

    // Voltar para o campo reabre as sugestões que já estavam lá.
    campo.addEventListener('focus', function () {
      if (lista.hidden && campo.value.trim().length >= MINIMO_CARACTERES && lista.querySelector('[role="option"]')) {
        mostrar(true);
      }
    });

    campo.addEventListener('keydown', function (e) {
      var itens = opcoes();
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        if (!itens.length) return;
        e.preventDefault();
        if (lista.hidden) mostrar(true);
        var passo = e.key === 'ArrowDown' ? 1 : -1;
        // Vai e volta em círculo; do campo (-1) a seta para cima vai ao último item.
        var proximo = destaque === -1 ? (passo === 1 ? 0 : itens.length - 1) : (destaque + passo + itens.length) % itens.length;
        marcar(proximo);
      } else if (e.key === 'Enter') {
        if (!lista.hidden && destaque >= 0 && itens[destaque]) {
          var link = itens[destaque].querySelector('a');
          if (link) {
            e.preventDefault();
            window.location.assign(link.href);
          }
        }
        // Sem destaque: o Enter envia o formulário (GET para /produtos/?busca=...).
      } else if (e.key === 'Escape') {
        if (!lista.hidden) {
          e.preventDefault();
          fechar();
        }
      } else if (e.key === 'Tab') {
        fechar();
      }
    });

    form.addEventListener('submit', fechar);

    document.addEventListener('click', function (e) {
      if (!form.contains(e.target)) fechar();
    });
  }

  document.querySelectorAll('form[data-busca]').forEach(iniciar);
})();
