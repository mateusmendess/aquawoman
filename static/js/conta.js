// JavaScript das telas de senha: Entrar, Criar conta e Editar dados (carregado só nelas).
// Dois recursos, os dois só ajuda: o olho (mostrar a senha) e a lista de regras ao vivo.
// Sem JavaScript o botão do olho fica escondido e o formulário funciona do mesmo jeito;
// quem confere a senha de verdade é sempre o servidor.
'use strict';

(function () {
  // ── Olho: troca o campo entre password e text ──
  function alternarSenha(botao) {
    var campo = document.getElementById(botao.getAttribute('aria-controls'));
    if (!campo) return;
    var mostrar = campo.type === 'password';
    campo.type = mostrar ? 'text' : 'password';
    botao.setAttribute('aria-pressed', mostrar ? 'true' : 'false');
    botao.setAttribute('aria-label', mostrar ? 'Ocultar senha' : 'Mostrar senha');
    var icone = botao.querySelector('i');
    icone.classList.toggle('ti-eye', !mostrar);
    icone.classList.toggle('ti-eye-off', mostrar);
  }

  // ── Regras ao vivo: vazio = neutro; depois verde (cumprida) ou vermelha ──
  var REGRAS = {
    tamanho: function (senha) { return senha.length >= 8; },
    numeros: function (senha) { return !/^[0-9]+$/.test(senha); }
  };

  function atualizarRegras(campo) {
    var lista = document.getElementById(campo.dataset.regrasAlvo);
    if (!lista) return;
    var vazio = campo.value === '';
    lista.querySelectorAll('[data-regra]').forEach(function (item) {
      var cumprida = !vazio && REGRAS[item.dataset.regra](campo.value);
      item.classList.toggle('regra-ok', cumprida);
      item.classList.toggle('regra-no', !vazio && !cumprida);
      var icone = item.querySelector('i');
      icone.classList.toggle('ti-circle', vazio);
      icone.classList.toggle('ti-circle-check', cumprida);
      icone.classList.toggle('ti-circle-x', !vazio && !cumprida);
      item.querySelector('.sr-only').textContent = vazio ? '' : (cumprida ? ' (cumprida)' : ' (não cumprida)');
    });
  }

  var ACOES = {
    'olho-senha': function (botao) { alternarSenha(botao); },
    'regras-senha': function (campo) { atualizarRegras(campo); }
  };

  document.addEventListener('click', function (e) {
    var alvo = e.target.closest('[data-acao]');
    if (alvo && alvo.tagName === 'BUTTON' && ACOES[alvo.dataset.acao]) ACOES[alvo.dataset.acao](alvo, e);
  });

  document.addEventListener('input', function (e) {
    var alvo = e.target.closest('[data-acao="regras-senha"]');
    if (alvo) ACOES['regras-senha'](alvo, e);
  });

  // Ao enviar, todo campo de senha volta a ser password (a senha nunca fica escrita na tela depois).
  document.addEventListener('submit', function (e) {
    e.target.querySelectorAll('[data-senha]').forEach(function (campo) {
      campo.type = 'password';
    });
  });

  // Com JavaScript: mostra os olhos e a lista de regras (e esconde o texto simples que a lista substitui).
  function ativar() {
    document.querySelectorAll('[data-acao="olho-senha"]').forEach(function (botao) {
      botao.classList.remove('hidden');
    });
    document.querySelectorAll('[data-regras]').forEach(function (lista) {
      lista.classList.remove('hidden');
      var ajuda = document.getElementById(lista.dataset.ajuda);
      if (ajuda) ajuda.classList.add('hidden');
    });
    document.querySelectorAll('[data-acao="regras-senha"]').forEach(atualizarRegras);
  }
  ativar();
})();
