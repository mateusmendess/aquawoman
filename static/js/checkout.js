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
  function usaSalvo() { var oculto = id('usar-endereco-salvo'); return !!oculto && !oculto.disabled; }

  // ── Cidade diferente da loja: compara sem acento, maiúsculas nem espaços sobrando ──
  function normalizar(texto) {
    return texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim().replace(/\s+/g, ' ');
  }
  function cidadeDeFora() {
    return valor('cidade') !== '' && normalizar(valor('cidade')) !== normalizar(form.dataset.cidade);
  }

  // ── Erros perto do campo ──
  function marcarErro(nome, mensagem) {
    var aviso = id('erro-' + nome);
    aviso.textContent = mensagem;
    mostrar(aviso, mensagem !== '');
    var entrada = campo(nome);
    if (entrada.type === 'radio') return;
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
      erros = { recebimento: '', rua: '', numero: '', bairro: '', cidade: '', telefone: '', nome: '' };
      if (!marcado('recebimento')) erros.recebimento = 'Escolha entre entrega em casa e retirada na loja.';
      if (recebe('entrega') && !usaSalvo()) {
        if (!valor('rua')) erros.rua = 'Informe a rua.';
        if (!valor('numero')) erros.numero = 'Informe o número (ou "s/n").';
        if (!valor('bairro')) erros.bairro = 'Informe o bairro.';
        if (!valor('cidade')) erros.cidade = 'Informe a cidade.';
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

  // ── Ponto no mapa (opcional): os dois campos escondidos são a única fonte da verdade ──
  var campoLat = campo('latitude');
  var campoLng = campo('longitude');
  var LOJA = [parseFloat(form.dataset.lojaLat), parseFloat(form.dataset.lojaLng)];
  var temMapa = typeof window.L !== 'undefined'; // sem o Leaflet o checkout segue sem mapa e sem ponto
  var mapaEntrega = null;
  var mapaLoja = null;
  var pino = null;
  var vezDoPonto = 0; // resposta de GPS ou de busca que chega depois de outra ação é descartada
  var buscando = false;

  var ERROS_DE_LOCAL = {
    1: 'Você não permitiu o acesso à localização. Sem problema: digite o endereço abaixo, ou toque no mapa para marcar o ponto.',
    2: 'Não consegui pegar sua localização. Sem problema: digite o endereço abaixo, ou toque no mapa para marcar o ponto.',
    3: 'A localização demorou demais. Tente de novo, ou toque no mapa para marcar o ponto.',
  };
  var SEM_RESULTADO = 'Não achei esse endereço. Toque no mapa para marcar o ponto.';
  var ERROS_DE_BUSCA = {
    401: 'Sua sessão terminou. Entre na sua conta de novo para buscar no mapa.',
    429: 'Muitas buscas seguidas. Espere um minuto.',
    outro: 'Não consegui buscar agora. Toque no mapa para marcar o ponto.',
  };

  function lerPonto() {
    var lat = Number(campoLat.value);
    var lng = Number(campoLng.value);
    return campoLat.value && campoLng.value && isFinite(lat) && isFinite(lng) ? [lat, lng] : null;
  }

  function anunciar(texto) {
    var regiao = id('aviso-mapa');
    regiao.textContent = '';
    setTimeout(function () { regiao.textContent = texto; }, 50); // o leitor de tela repete o mesmo texto
  }

  // Caixa de erro do mapa (localização ou busca); texto vazio esconde.
  function avisoDoMapa(nome, texto) {
    var caixa = id(nome);
    caixa.querySelector('span').textContent = texto;
    mostrar(caixa, texto !== '');
    if (texto) anunciar(texto);
  }

  function limparAvisosDoMapa() {
    avisoDoMapa('erro-localizacao', '');
    avisoDoMapa('erro-busca', '');
    mostrar(id('procurando-local'), false);
  }

  function atualizarSelo() {
    var marcadoNoMapa = !!lerPonto();
    mostrar(id('selo-local'), marcadoNoMapa);
    mostrar(id('dica-marcado'), marcadoNoMapa);
    mostrar(id('dica-sem-ponto'), !marcadoNoMapa);
    // Valor estranho (erro do servidor) também pode ser removido.
    mostrar(id('btn-remover-ponto'), !!(campoLat.value || campoLng.value));
  }

  // Grava o ponto (ou apaga, com lat === null) e redesenha o que depende dele.
  function guardarPonto(lat, lng) {
    vezDoPonto++;
    campoLat.value = lat === null ? '' : lat.toFixed(6);
    campoLng.value = lng === null ? '' : lng.toFixed(6);
    mostrar(id('campo-ponto'), false);
    limparAvisosDoMapa();
    desenharPino();
    atualizarSelo();
  }

  function marcarPonto(posicao, centrar) {
    var lugar = L.latLng(posicao).wrap();
    guardarPonto(lugar.lat, lugar.lng);
    if (mapaEntrega && centrar) mapaEntrega.setView(lugar, 17);
    anunciar('Local marcado no mapa');
  }

  function icone(classe, nome, tamanho, ancora) {
    return L.divIcon({
      className: classe,
      html: '<i class="ti ' + nome + '" aria-hidden="true"></i>',
      iconSize: [tamanho, tamanho],
      iconAnchor: ancora,
    });
  }

  function criarMapa(elemento, centro, zoom, opcoes) {
    opcoes.zoomControl = false; // o padrão fica à esquerda e em inglês
    var mapa = L.map(elemento, opcoes).setView(centro, zoom);
    L.control.zoom({ position: 'topright', zoomInTitle: 'Aproximar', zoomOutTitle: 'Afastar' }).addTo(mapa);
    mapa.attributionControl.setPrefix(false); // só o crédito do OpenStreetMap
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      // O Django manda "same-origin"; o OpenStreetMap exige saber de que site vem o pedido.
      referrerPolicy: 'strict-origin-when-cross-origin',
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(mapa);
    L.marker(LOJA, { icon: icone('pino-loja', 'ti-building-store', 30, [15, 15]), interactive: false, keyboard: false }).addTo(mapa);
    return mapa;
  }

  function desenharPino() {
    if (!mapaEntrega) return;
    var ponto = lerPonto();
    if (!ponto) {
      if (pino) pino.remove();
      pino = null;
      return;
    }
    if (pino) { pino.setLatLng(ponto); return; }
    pino = L.marker(ponto, {
      icon: icone('pino-mapa', 'ti-map-pin-filled', 40, [20, 37]),
      draggable: true,
      keyboard: true,
      autoPan: true,
      title: 'Ponto de entrega',
    }).addTo(mapaEntrega);
    pino.on('dragend', function () { marcarPonto(pino.getLatLng()); });
    var elemento = pino.getElement();
    elemento.setAttribute('aria-label', 'Ponto de entrega: use as setas para mover');
    elemento.addEventListener('keydown', moverPinoPeloTeclado);
  }

  function moverPinoPeloTeclado(e) {
    var passos = { ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] };
    if (!passos[e.key]) return;
    e.preventDefault();
    e.stopPropagation();
    var tamanho = e.shiftKey ? 30 : 5; // pixels
    var atual = mapaEntrega.latLngToContainerPoint(pino.getLatLng());
    marcarPonto(mapaEntrega.containerPointToLatLng(atual.add([passos[e.key][0] * tamanho, passos[e.key][1] * tamanho])));
    mapaEntrega.panInside(pino.getLatLng(), { padding: [30, 40] });
  }

  function centrarEntrega() {
    if (!mapaEntrega) return;
    var ponto = lerPonto();
    mapaEntrega.setView(ponto || LOJA, ponto ? 17 : 13, { animate: false });
  }

  function visivel(elemento) { return elemento.offsetParent !== null; }

  // O Leaflet não mede um mapa escondido: cria na primeira vez que aparece e remede nas outras.
  function desenharMapas() {
    if (!temMapa) return;
    var entrega = id('mapa-entrega');
    if (visivel(entrega)) {
      if (mapaEntrega) {
        mapaEntrega.invalidateSize({ animate: false });
      } else {
        var ponto = lerPonto();
        mapaEntrega = criarMapa(entrega, ponto || LOJA, ponto ? 17 : 13, { scrollWheelZoom: false });
        mapaEntrega.on('click', function (e) { marcarPonto(e.latlng); });
        entrega.addEventListener('keydown', function (e) {
          if (e.key === 'Enter' && e.target === entrega) marcarPonto(mapaEntrega.getCenter());
        });
        desenharPino();
      }
    }
    var loja = id('mapa-loja');
    if (visivel(loja)) {
      if (mapaLoja) {
        mapaLoja.invalidateSize({ animate: false });
      } else {
        mapaLoja = criarMapa(loja, LOJA, 16, {
          dragging: false, touchZoom: false, scrollWheelZoom: false, doubleClickZoom: false, boxZoom: false, keyboard: false,
        });
      }
    }
  }

  function mostrarMapaMarcado() {
    id('mapa-entrega').scrollIntoView({ block: 'nearest' });
  }

  function usarLocalizacao() {
    limparAvisosDoMapa();
    if (!navigator.geolocation) { avisoDoMapa('erro-localizacao', ERROS_DE_LOCAL[2]); return; }
    var vez = ++vezDoPonto;
    mostrar(id('procurando-local'), true);
    anunciar('Procurando sua localização…');
    // Só roda no toque do botão: o navegador pede a permissão nessa hora.
    navigator.geolocation.getCurrentPosition(function (posicao) {
      if (vez !== vezDoPonto) return;
      marcarPonto([posicao.coords.latitude, posicao.coords.longitude], true);
      mostrarMapaMarcado();
    }, function (erro) {
      if (vez !== vezDoPonto) return;
      mostrar(id('procurando-local'), false);
      avisoDoMapa('erro-localizacao', ERROS_DE_LOCAL[erro.code] || ERROS_DE_LOCAL[2]);
    }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 });
  }

  // Só busca no toque do botão: o Nominatim proíbe completar enquanto a pessoa digita.
  function acharNoMapa() {
    if (buscando) return;
    limparAvisosDoMapa();
    var falta = !valor('rua') ? 'rua' : (!valor('cidade') ? 'cidade' : '');
    if (falta) {
      avisoDoMapa('erro-busca', 'Preencha a rua e a cidade para buscar.');
      campo(falta).focus();
      return;
    }
    var numero = /^s\/?n$/i.test(valor('numero')) ? '' : valor('numero');
    var texto = [valor('rua'), numero, valor('bairro'), valor('cidade')].filter(Boolean).join(', ').slice(0, 200);
    var vez = ++vezDoPonto;
    buscando = true;
    id('btn-achar').setAttribute('aria-disabled', 'true');
    fetch(form.dataset.urlBusca + '?q=' + encodeURIComponent(texto), { credentials: 'same-origin' })
      .then(function (resposta) {
        if (!resposta.ok) throw resposta.status;
        return resposta.json();
      })
      .then(function (achado) {
        if (vez !== vezDoPonto) return;
        if (typeof achado.lat !== 'number') { avisoDoMapa('erro-busca', SEM_RESULTADO); return; }
        marcarPonto([achado.lat, achado.lng], true);
        mostrarMapaMarcado();
      })
      .catch(function (status) {
        if (vez === vezDoPonto) avisoDoMapa('erro-busca', ERROS_DE_BUSCA[status] || ERROS_DE_BUSCA.outro);
      })
      .then(function () {
        buscando = false;
        id('btn-achar').removeAttribute('aria-disabled');
      });
  }

  function removerPonto() {
    guardarPonto(null, null);
    anunciar('Ponto removido');
    id('mapa-entrega').focus({ preventScroll: true }); // o botão some: o foco não pode ficar perdido
  }

  // ── O que aparece conforme as escolhas ──
  function atualizar() {
    var retirada = recebe('retirada');
    mostrar(id('box-entrega'), !retirada);
    mostrar(id('box-retirada'), retirada);
    mostrar(id('endereco-salvo'), usaSalvo());
    mostrar(id('endereco-novo'), !usaSalvo());
    mostrar(id('titulo-endereco'), !usaSalvo());
    mostrar(id('salvar-bloco'), !usaSalvo());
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
    if (usaSalvo()) return id('texto-endereco-salvo').textContent;
    var texto = valor('rua') + ', ' + valor('numero') + ' — ' + valor('bairro') + ', ' + valor('cidade');
    return valor('referencia') ? texto + ' (' + valor('referencia') + ')' : texto;
  }

  // Tudo entra por textContent: o que a pessoa digitou nunca vira HTML.
  function preencherRevisao(retirada, forma) {
    id('revisao-recebimento').textContent = retirada ? 'Retirada na loja' : 'Entrega em casa';
    id('revisao-endereco').textContent = textoDoEndereco(retirada);
    mostrar(id('revisao-ponto'), !retirada && !!lerPonto());
    id('revisao-telefone').textContent = valor('telefone');
    id('revisao-nome').textContent = valor('nome');
    var fora = usaSalvo() ? !id('aviso-cidade-salvo').classList.contains('hidden') : cidadeDeFora();
    mostrar(id('aviso-cidade-revisao'), !retirada && fora);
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
    desenharMapas();
    if (semFoco) return;
    window.scrollTo(0, 0);
    id('titulo-' + etapa).focus({ preventScroll: true });
  }

  function continuar() { if (validar(etapa)) irPara(etapa + 1); }

  function trocarEndereco(usarSalvo) {
    id('usar-endereco-salvo').disabled = !usarSalvo;
    // O ponto é do endereço: o salvo volta com o ponto da conta; o novo começa sem ponto.
    var latitude = usarSalvo ? form.dataset.pontoSalvoLat : '';
    var longitude = usarSalvo ? form.dataset.pontoSalvoLng : '';
    guardarPonto(latitude ? Number(latitude) : null, longitude ? Number(longitude) : null);
    atualizar();
    desenharMapas();
    centrarEntrega();
    if (usarSalvo) document.querySelector('[data-acao="trocar-endereco"]').focus();
    else campo('rua').focus();
  }

  var ACOES = {
    'continuar': continuar,
    'voltar-etapa': function () { irPara(etapa - 1); },
    'ir-etapa': function (el) { irPara(parseInt(el.dataset.valor, 10)); },
    'trocar-endereco': function () { trocarEndereco(false); },
    'usar-endereco-salvo': function () { trocarEndereco(true); },
    'ir-ao-campo': function (el) {
      irPara(ETAPA_DO_CAMPO[el.dataset.valor] || 1, true);
      campo(el.dataset.valor).focus();
    },
    'usar-localizacao': usarLocalizacao,
    'achar-no-mapa': acharNoMapa,
    'remover-ponto': removerPonto,
  };

  document.addEventListener('click', function (e) {
    var alvo = e.target.closest('[data-acao]');
    if (!alvo || !ACOES[alvo.dataset.acao]) return;
    e.preventDefault(); // "Trocar" e os links do resumo de erros são <a> para funcionar sem JavaScript
    ACOES[alvo.dataset.acao](alvo);
  });

  form.addEventListener('change', function () {
    atualizar();
    desenharMapas(); // entrega/retirada: um mapa some e o outro aparece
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
    atualizarSelo();
    desenharPino();
    desenharMapas();
  });

  // ── Início ──
  document.querySelectorAll(temMapa ? '.js-so, .js-mapa' : '.js-so').forEach(function (el) { el.classList.remove('hidden'); });
  atualizarSelo();
  id('passos').classList.remove('hidden');
  id('passos').classList.add('flex');
  irPara(etapa, true);
  var resumo = id('resumo-erros');
  if (resumo) resumo.focus();
})();
