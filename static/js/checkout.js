// JavaScript da página /checkout/: mostra uma etapa por vez (Entrega, Pagamento, Revisar).
// Sem este arquivo as 3 seções aparecem juntas e o pedido funciona igual. A validação daqui só
// adianta o aviso: o servidor confere tudo de novo (apps/pedidos/views.py).
(function () {
  'use strict';

  var form = document.getElementById('form-checkout');
  if (!form) return;

  var ULTIMA = 3;
  var total = parseFloat(form.dataset.total);
  var etapa = parseInt(form.dataset.etapa, 10) || 1;
  var ETAPA_DO_CAMPO = { pagamento: 2, troco_para: 3, observacao: 3 }; // os demais são da etapa 1
  var enviando = false;

  function id(nome) { return document.getElementById(nome); }
  function mostrar(elemento, sim) { if (elemento) elemento.classList.toggle('hidden', !sim); }
  function campo(nome) { return id('campo-' + nome); }
  function valor(nome) { return campo(nome).value.trim(); }
  function marcado(nome) { return form.querySelector('input[name="' + nome + '"]:checked'); }
  function recebe(tipo) { var r = marcado('recebimento'); return !!r && r.value === tipo; }
  // O endereço é do componente (endereco.js): ele diz aqui, em atributos data-, o que está escolhido.
  var endereco = id('endereco').dataset;
  function usaSalvo() { return endereco.escolha === 'salvo'; }

  // ── Cidade diferente da loja: compara sem acento, maiúsculas nem espaços sobrando ──
  function normalizar(texto) {
    return texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim().replace(/\s+/g, ' ');
  }
  function cidadeDeFora() {
    return valor('cidade') !== '' && normalizar(valor('cidade')) !== normalizar(form.dataset.cidade);
  }
  function enderecoDeFora() {
    return usaSalvo() ? !id('aviso-cidade-salvo').classList.contains('hidden') : cidadeDeFora();
  }

  // ── Erros perto do campo ──
  function marcarErro(nome, mensagem) {
    var aviso = id('erro-' + nome);
    aviso.textContent = mensagem;
    mostrar(aviso, mensagem !== '');
    var entrada = campo(nome);
    if (entrada.type === 'radio' || nome === 'endereco') return; // cartões, não campos de texto
    entrada.classList.toggle('campo-erro', mensagem !== '');
    if (mensagem) entrada.setAttribute('aria-invalid', 'true');
    else entrada.removeAttribute('aria-invalid');
  }

  function lerDinheiro(texto) {
    texto = texto.replace(/^R\$\s*/i, '');
    if (/^\d{1,3}(\.\d{3})+(,\d{1,2})?$/.test(texto)) texto = texto.replace(/\./g, '');
    else if (!/^\d{1,8}([.,]\d{1,2})?$/.test(texto)) return NaN;
    return parseFloat(texto.replace(',', '.'));
  }

  // {campo: mensagem} com todos os campos da etapa; mensagem vazia = campo certo.
  function errosDaEtapa(numero) {
    var erros = {};
    if (numero === 1) {
      erros = { recebimento: '', endereco: '', telefone: '', nome: '' };
      if (!marcado('recebimento')) erros.recebimento = 'Escolha entre entrega em casa e retirada na loja.';
      if (recebe('entrega') && endereco.pronto) { // sem o endereco.js, quem confere é o servidor
        if (!endereco.escolha) erros.endereco = 'Informe o endereço de entrega.';
        else if (endereco.soNaCidade && enderecoDeFora()) {
          erros.endereco = 'Ainda não entregamos neste local. Entregamos só em ' + form.dataset.cidade + '.';
        }
      }
      var digitos = valor('telefone').replace(/\D/g, '');
      if (!digitos) erros.telefone = 'Informe seu WhatsApp.';
      else if (!/^(\d{10,11}|55\d{10,11})$/.test(digitos)) {
        erros.telefone = 'Confira o WhatsApp: use o DDD e o número, como (94) 9 0000-0000.';
      }
      if (!valor('nome')) erros.nome = 'Informe seu nome.';
    } else if (numero === 2) {
      erros = { pagamento: marcado('pagamento') ? '' : 'Escolha uma forma de pagamento.' };
    } else {
      erros = { troco_para: '' };
      var forma = marcado('pagamento');
      if (forma && forma.value === 'dinheiro' && valor('troco_para')) {
        var troco = lerDinheiro(valor('troco_para'));
        if (isNaN(troco)) erros.troco_para = 'Confira o valor do troco. Exemplo: 200,00.';
        else if (troco < total) erros.troco_para = 'O troco precisa ser para um valor igual ou maior que o total do pedido.';
      }
    }
    return erros;
  }

  // Mostra os erros da etapa, põe o foco no primeiro e devolve true se está tudo certo.
  function validar(numero) {
    var erros = errosDaEtapa(numero);
    var primeiro = null;
    Object.keys(erros).forEach(function (nome) {
      marcarErro(nome, erros[nome]);
      if (erros[nome] && !primeiro) primeiro = nome;
    });
    if (!primeiro) return true;
    if (etapa !== numero) irPara(numero, true);
    campo(primeiro).focus();
    return false;
  }

  // ── O que aparece conforme as escolhas ──
  function atualizar() {
    var retirada = recebe('retirada');
    mostrar(id('box-entrega'), !retirada);
    mostrar(id('box-retirada'), retirada);
    form.querySelectorAll('.js-salvo').forEach(function (el) { mostrar(el, usaSalvo()); });
    form.querySelectorAll('.js-novo').forEach(function (el) { mostrar(el, !usaSalvo()); });
    mostrar(id('salvar-bloco'), !usaSalvo() && (!endereco.pronto || endereco.escolha === 'novo'));
    mostrar(id('aviso-cidade'), cidadeDeFora());

    document.querySelectorAll('.js-rotulo-pagamento').forEach(function (rotulo) {
      rotulo.textContent = retirada ? rotulo.dataset.retirada : rotulo.dataset.entrega;
    });
    var forma = marcado('pagamento');
    mostrar(id('box-troco'), !!forma && forma.value === 'dinheiro');
    preencherRevisao(retirada, forma);
  }

  function textoDoEndereco(retirada) {
    if (retirada) return id('endereco-loja').textContent;
    return endereco.texto || '';
  }

  // Tudo entra por textContent: o que a pessoa digitou nunca vira HTML.
  function preencherRevisao(retirada, forma) {
    id('revisao-recebimento').textContent = retirada ? 'Retirada na loja' : 'Entrega em casa';
    id('revisao-endereco').textContent = textoDoEndereco(retirada);
    mostrar(id('revisao-ponto'), !retirada && !!endereco.comPonto);
    id('revisao-telefone').textContent = valor('telefone');
    id('revisao-nome').textContent = valor('nome');
    mostrar(id('aviso-cidade-revisao'), !retirada && enderecoDeFora());
    if (forma) {
      id('revisao-pagamento').textContent = forma.closest('.opcao').querySelector('.js-rotulo-pagamento').textContent;
      id('revisao-pagamento-texto').textContent = forma.dataset.revisao;
    }
  }

  // ── Etapas ──
  function irPara(numero, semFoco) {
    etapa = Math.min(Math.max(numero, 1), ULTIMA);
    atualizar();
    document.querySelectorAll('.etapa').forEach(function (secao) {
      mostrar(secao, parseInt(secao.dataset.etapa, 10) === etapa);
    });
    document.querySelectorAll('.passo').forEach(function (passo) {
      var n = parseInt(passo.dataset.passo, 10);
      passo.classList.toggle('passo-feito', n < etapa);
      if (n === etapa) passo.setAttribute('aria-current', 'step');
      else passo.removeAttribute('aria-current');
    });
    mostrar(id('btn-voltar'), etapa > 1);
    mostrar(id('rotulo-total'), etapa === 1);
    mostrar(id('btn-continuar'), etapa < ULTIMA);
    mostrar(id('btn-fazer-pedido'), etapa === ULTIMA);
    if (semFoco) return;
    window.scrollTo(0, 0);
    id('titulo-' + etapa).focus({ preventScroll: true });
  }

  function continuar() { if (validar(etapa)) irPara(etapa + 1); }

  var ACOES = {
    'continuar': continuar,
    'voltar-etapa': function () { irPara(etapa - 1); },
    'ir-etapa': function (el) { irPara(parseInt(el.dataset.valor, 10)); },
    'ir-ao-campo': function (el) {
      irPara(ETAPA_DO_CAMPO[el.dataset.valor] || 1, true);
      campo(el.dataset.valor).focus();
    },
  };

  document.addEventListener('click', function (e) {
    var alvo = e.target.closest('[data-acao]');
    if (!alvo || !ACOES[alvo.dataset.acao]) return;
    e.preventDefault(); // os links do resumo de erros são <a> para funcionar sem JavaScript
    ACOES[alvo.dataset.acao](alvo);
  });

  form.addEventListener('change', atualizar);
  // O componente trocou o endereço, ou a pessoa preferiu retirar porque o local fica fora da área.
  document.addEventListener('endereco:mudou', function () {
    if (endereco.escolha) marcarErro('endereco', '');
    atualizar();
  });
  document.addEventListener('endereco:retirar', function () {
    id('campo-recebimento-retirada').checked = true;
    marcarErro('endereco', '');
    atualizar();
    id('campo-recebimento-retirada').focus();
  });
  form.addEventListener('input', function (e) {
    // Começou a corrigir: tira o vermelho (a conferência volta no "Continuar").
    if (e.target.getAttribute('aria-invalid')) marcarErro(e.target.name, '');
    if (e.target.id === 'campo-cidade') mostrar(id('aviso-cidade'), cidadeDeFora());
  });

  form.addEventListener('submit', function (e) {
    // Enter num campo das etapas 1 e 2 equivale a "Continuar".
    if (etapa < ULTIMA) { e.preventDefault(); continuar(); return; }
    if (enviando || !(validar(1) && validar(2) && validar(3))) { e.preventDefault(); return; }
    enviando = true; // um segundo toque não manda o pedido de novo
    id('btn-fazer-pedido').setAttribute('aria-disabled', 'true');
  });
  // Voltou com o botão do navegador: o formulário pode ser enviado outra vez.
  window.addEventListener('pageshow', function () {
    enviando = false;
    id('btn-fazer-pedido').removeAttribute('aria-disabled');
    atualizar();
  });

  // ── Início ──
  document.querySelectorAll('.js-so').forEach(function (el) { el.classList.remove('hidden'); });
  id('passos').classList.remove('hidden');
  id('passos').classList.add('flex');
  irPara(etapa, true);
  var resumo = id('resumo-erros');
  if (resumo) resumo.focus();
})();
