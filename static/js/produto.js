// Página do produto: seletor de quantidade (− campo +). O botão "Adicionar ao carrinho" é do htmx
// e envia o valor do campo. Mínimo 1; máximo = estoque (data-max, no máximo 99, como o servidor aceita).
(function () {
  'use strict';

  function campo() {
    return document.getElementById('produto-quantidade');
  }

  // Deixa o valor um inteiro entre 1 e o máximo (texto, vazio ou fora do limite voltam para dentro).
  function ajustar(valor) {
    var input = campo();
    var maximo = parseInt(input.getAttribute('max'), 10) || 1;
    var numero = parseInt(valor, 10);
    if (isNaN(numero) || numero < 1) numero = 1;
    if (numero > maximo) numero = maximo;
    input.value = numero;
    atualizarBotoes(numero, maximo);
  }

  function atualizarBotoes(numero, maximo) {
    document.querySelectorAll('[data-acao="quantidade-menos"]').forEach(function (b) { b.disabled = numero <= 1; });
    document.querySelectorAll('[data-acao="quantidade-mais"]').forEach(function (b) { b.disabled = numero >= maximo; });
  }

  function somar(passo) {
    var atual = parseInt(campo().value, 10) || 1;
    ajustar(atual + passo);
  }

  var ACOES = {
    'quantidade-menos': function () { somar(-1); },
    'quantidade-mais': function () { somar(1); },
  };

  document.addEventListener('click', function (e) {
    var alvo = e.target.closest('[data-acao]');
    if (alvo && campo() && ACOES[alvo.dataset.acao]) ACOES[alvo.dataset.acao](alvo, e);
  });

  document.addEventListener('change', function (e) {
    if (e.target === campo()) ajustar(e.target.value);
  });

  // Enter dentro do campo não deve enviar nada: só confirma o valor.
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && e.target === campo()) {
      e.preventDefault();
      ajustar(e.target.value);
    }
  });

  if (campo()) ajustar(campo().value);
})();
