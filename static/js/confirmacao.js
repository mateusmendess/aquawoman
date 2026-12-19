// JavaScript da página /confirmacao/<id>/: botão "Copiar código Pix".
// Sem JavaScript o botão não aparece e o código pode ser selecionado com um toque.
(function () {
  'use strict';

  var botao = document.getElementById('btn-copiar');
  var codigo = document.getElementById('codigo-pix');
  var aviso = document.getElementById('aviso-copia');
  if (!botao || !codigo) return;
  botao.classList.remove('hidden');

  function copiou() { aviso.textContent = 'Código copiado! Cole no app do seu banco.'; }

  // Navegador sem acesso à área de transferência: deixa o código selecionado para a pessoa copiar.
  function selecionar() {
    var faixa = document.createRange();
    faixa.selectNodeContents(codigo);
    var selecao = window.getSelection();
    selecao.removeAllRanges();
    selecao.addRange(faixa);
    aviso.textContent = 'Código selecionado: use "Copiar" do seu aparelho.';
  }

  document.addEventListener('click', function (e) {
    if (!e.target.closest('[data-acao="copiar-pix"]')) return;
    aviso.textContent = '';
    if (!navigator.clipboard) { selecionar(); return; }
    navigator.clipboard.writeText(codigo.textContent.trim()).then(copiou, selecionar);
  });
})();
