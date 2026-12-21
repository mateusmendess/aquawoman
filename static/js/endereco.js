// Componente de endereço (templates/partials/endereco.html), usado no checkout e em Editar dados.
// Buscar -> mapa com o pino parado no centro (quem se mexe é o mapa) -> completar número e complemento.
// O navegador só carrega o MAPA do Google. Sugestões e "que endereço é este ponto" vêm do nosso servidor
// (/endereco/...). Se o mapa ou a busca falharem, vira o modo "digitar": o pedido nunca fica travado.
// Avisa a página com os eventos "endereco:mudou" e "endereco:retirar".
(function () {
  'use strict';

  var raiz = document.getElementById('endereco');
  if (!raiz) return;

  var D = raiz.dataset;
  var CAMPOS = ['rua', 'numero', 'complemento', 'bairro', 'cidade', 'referencia', 'latitude', 'longitude'];
  var LOJA = { lat: parseFloat(D.lojaLat), lng: parseFloat(D.lojaLng) };
  var ESPERA_DO_MAPA = 8000; // sem o mapa neste tempo, digita-se o endereço
  var ESPERA_AO_PARAR = 600;
  var ESPERA_AO_DIGITAR = 400;
  var MINIMO_DE_LETRAS = 3;

  function id(nome) { return document.getElementById(nome); }
  function campo(nome) { return id('campo-' + nome); }
  function valor(nome) { return campo(nome).value.trim(); }
  function mostrar(elemento, sim) { if (elemento) elemento.classList.toggle('hidden', !sim); }

  var painel = id('end-painel');
  var busca = id('end-busca');
  var lista = id('end-lista');
  var quadro = id('end-quadro');
  var computador = window.matchMedia('(min-width: 1024px)'); // aí busca, campos e mapa ficam numa tela só

  var escolha = D.escolha; // 'salvo', 'novo', 'removido' ou '' (nenhum)
  var aberto = false;
  var tela = 'busca'; // 'busca', 'mapa' ou 'detalhes'
  var modo = 'normal'; // 'normal', 'manual' (não achei) ou 'sem-mapa'
  var modoDoNovo = 'normal'; // o modo em que o endereço novo foi salvo
  var ponto = null; // {lat, lng} do painel; só vai para os campos ao salvar
  var fora = false; // o ponto está fora da área de entrega
  var buscando = false; // esperando o endereço do ponto
  var movendo = false; // o mapa está sendo arrastado
  var foto = null; // como estava ao abrir, para "Voltar" desfazer
  var veioDe = 'busca'; // de que tela se chegou ao mapa
  var antesDoMapa = null;
  var vez = 0; // resposta que chega depois de outra ação é descartada
  var numeroDaSugestao = false;

  function normalizar(texto) {
    return texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim().replace(/\s+/g, ' ');
  }

  function anunciar(texto) {
    var regiao = id('end-anuncio');
    regiao.textContent = '';
    setTimeout(function () { regiao.textContent = texto; }, 50); // o leitor de tela repete o mesmo texto
  }

  function comTexto(nome, texto) {
    id(nome).querySelector('span').textContent = texto;
    mostrar(id(nome), texto !== '');
    if (texto) anunciar(texto);
  }

  // Esquece o que estava em andamento (resposta do servidor, GPS ou a espera ao soltar o mapa).
  function interromper() {
    clearTimeout(espera);
    vez++;
    fora = buscando = movendo = false;
    comTexto('end-procurando', '');
  }

  // ── Conversa com o nosso servidor. Em erro, rejeita com o código HTTP (0 = sem rede) ──
  function pedir(url, parametros) {
    var corte = new AbortController();
    var relogio = setTimeout(function () { corte.abort(); }, 12000);
    return fetch(url + '?' + new URLSearchParams(parametros), { credentials: 'same-origin', signal: corte.signal })
      .catch(function () { throw 0; })
      .then(function (resposta) {
        clearTimeout(relogio);
        if (!resposta.ok) throw resposta.status;
        return resposta.json();
      });
  }

  // Token que junta as teclas e a escolha numa busca só (o Google cobra por busca).
  function novoUuid() {
    var b = crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    var hex = Array.from(b, function (n) { return n.toString(16).padStart(2, '0'); }).join('');
    return hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, '$1-$2-$3-$4-$5');
  }

  // ── Mapa do Google: um só por página (cada mapa criado é cobrado); o quadro muda de lugar ──
  var mapa = null;
  var mapaFalhou = !D.chave;
  var carga = null;
  var alvo = LOJA; // centro que nós pusemos
  var gesto = false; // a pessoa mexeu no mapa desde então
  var espera = null;

  function carregarGoogle() {
    if (carga) return carga;
    carga = new Promise(function (ok, falha) {
      var relogio = setTimeout(falha, ESPERA_DO_MAPA);
      // Nome fixo do Google: chamado quando a chave é recusada, mesmo depois de o mapa aparecer.
      window.gm_authFailure = function () { falha(); perderMapa(); };
      var google = window.google = window.google || {};
      google.maps = google.maps || {};
      google.maps.__mapaPronto = function () {
        window.google.maps.importLibrary('maps').then(function (biblioteca) {
          clearTimeout(relogio);
          ok(biblioteca.Map);
        }).catch(falha);
      };
      var script = document.createElement('script');
      script.src = 'https://maps.googleapis.com/maps/api/js?' + new URLSearchParams({
        key: D.chave, v: 'weekly', language: 'pt-BR', region: 'BR', loading: 'async', callback: 'google.maps.__mapaPronto',
      });
      script.async = true;
      script.addEventListener('error', falha);
      document.head.appendChild(script);
    });
    return carga;
  }

  function perderMapa() {
    if (mapaFalhou) return;
    mapaFalhou = true;
    if (aberto) entrarSemMapa();
    else colocarMapa();
  }

  function igual(a, b) { return Math.abs(a.lat - b.lat) < 5e-6 && Math.abs(a.lng - b.lng) < 5e-6; }
  function arredondar(lugar) { return { lat: Number(lugar.lat.toFixed(6)), lng: Number(lugar.lng.toFixed(6)) }; }
  function centroDoMapa() {
    var c = mapa.getCenter();
    return { lat: c.lat(), lng: c.lng() };
  }
  // Só aqui arrastar vale; no cartão e na miniatura o mapa fica parado.
  function interativo() { return aberto && modo !== 'sem-mapa' && (computador.matches || tela === 'mapa'); }

  function pontoDoCartao() {
    var lat = escolha === 'salvo' ? D.pontoSalvoLat : (escolha === 'novo' ? campo('latitude').value : '');
    var lng = escolha === 'salvo' ? D.pontoSalvoLng : (escolha === 'novo' ? campo('longitude').value : '');
    return lat && lng && isFinite(lat) && isFinite(lng) ? { lat: Number(lat), lng: Number(lng) } : null;
  }

  // Põe o quadro do mapa onde ele aparece agora (cartão ou painel) e mostra o ponto certo.
  function colocarMapa() {
    var noCartao = aberto ? null : pontoDoCartao();
    mostrar(id('end-mini'), !!noCartao && !mapaFalhou);
    if (mapaFalhou || (!aberto && !noCartao)) return;
    var lugar = aberto ? id('end-lugar-do-mapa') : id('end-mini');
    if (quadro.parentNode !== lugar) lugar.insertBefore(quadro, lugar.firstChild);
    // Escondido (retirada na loja, outra etapa, tela da busca no celular): não carrega nem gasta a cota.
    if (!quadro.offsetHeight) return;
    carregarGoogle().then(function (Mapa) {
      if (mapaFalhou) return;
      if (!mapa) {
        mapa = new Mapa(id('end-google'), { center: LOJA, zoom: 14, disableDefaultUI: true, clickableIcons: false });
        mapa.addListener('center_changed', aoMover);
        mapa.addListener('idle', aoParar);
      }
      var mexe = interativo();
      mapa.setOptions({ gestureHandling: mexe ? 'greedy' : 'none', keyboardShortcuts: mexe });
      var marcado = aberto ? ponto : pontoDoCartao();
      centrar(marcado || (aberto ? alvo : LOJA), !!marcado);
    }, perderMapa);
  }

  function centrar(lugar, perto) {
    alvo = lugar;
    gesto = false;
    mapa.setZoom(perto ? 17 : 14);
    mapa.setCenter(alvo);
  }

  // Só o que vem depois de um toque, tecla ou roda do mouse conta como "a pessoa moveu".
  ['pointerdown', 'touchstart', 'wheel', 'keydown'].forEach(function (evento) {
    quadro.addEventListener(evento, function () { gesto = true; }, { capture: true, passive: true });
  });

  function aoMover() {
    if (!interativo() || !gesto || movendo || igual(centroDoMapa(), alvo)) return;
    interromper(); // a resposta do ponto anterior não serve mais
    movendo = buscando = true;
    painel.dataset.mexeu = '1';
    atualizar();
  }

  function aoParar() {
    var centro = centroDoMapa();
    var parado = igual(centro, alvo);
    if (!interativo() || !gesto) {
      if (!parado) mapa.setCenter(alvo); // mudou de tamanho: o ponto continua no centro
      return;
    }
    if (parado && !movendo) return;
    interromper();
    buscando = true;
    atualizar();
    espera = setTimeout(function () {
      if (parado && !ponto) { buscando = false; atualizar(); return; } // voltou ao começo sem marcar nada
      ponto = alvo = arredondar(centro);
      gesto = false; // a folha muda de altura com a resposta: isso não é a pessoa movendo o mapa
      descobrirEndereco();
    }, ESPERA_AO_PARAR);
  }

  // Pergunta ao servidor a rua e o bairro do ponto. No modo "não achei" só confere a cidade.
  function descobrirEndereco() {
    interromper();
    var minha = vez;
    buscando = true;
    atualizar();
    pedir(D.urlPonto, { lat: ponto.lat, lng: ponto.lng }).then(function (achado) {
      if (minha !== vez) return;
      fora = achado.fora_da_area;
      aplicar(achado);
    }).catch(function (status) {
      if (minha !== vez) return;
      if (status !== 400) { entrarSemMapa(status); return; }
      buscando = false;
      fora = true; // longe demais: o servidor nem aceita o ponto
      atualizar();
      anunciar(id('end-fora').textContent.trim());
    });
  }

  function aplicar(achado) {
    buscando = false;
    if (modo === 'normal') {
      if (numeroDaSugestao && valor('rua') && valor('rua') !== achado.rua) campo('numero').value = '';
      ['rua', 'bairro'].forEach(function (nome) {
        campo(nome).value = achado[nome];
        marcarErro(nome, '');
      });
      campo('cidade').value = D.soNaCidade || !achado.cidade ? D.cidade : achado.cidade;
      marcarErro('cidade', '');
    }
    atualizar();
    if (fora) anunciar(id('end-fora').textContent.trim());
    else if (modo === 'normal') anunciar('Endereço: ' + textoDaRua() + ', ' + id('end-achado-local').textContent);
    else anunciar('Local marcado no mapa');
  }

  function textoDaRua() { return valor('rua') || 'Rua sem nome no mapa'; }

  // Sem mapa ou sem busca: os campos continuam, sem ponto, e o endereço escrito basta.
  function entrarSemMapa(status) {
    interromper();
    fecharLista();
    modo = 'sem-mapa';
    ponto = null;
    id('end-aviso-sem-mapa').querySelector('span').textContent = status === 401
      ? 'Sua sessão terminou. Entre na sua conta de novo para continuar.'
      : 'A busca e o mapa estão indisponíveis agora. Digite o endereço: a loja confirma a entrega com você pelo WhatsApp.';
    irPara('detalhes');
    anunciar(id('end-aviso-sem-mapa').textContent.trim());
  }

  // ── Sugestões enquanto digita ──
  var sessao = null;
  var itens = [];
  var marcada = -1;
  var vezDaBusca = 0;
  var esperaDaBusca = null;

  function fecharLista() {
    clearTimeout(esperaDaBusca);
    vezDaBusca++;
    itens = [];
    marcada = -1;
    lista.textContent = '';
    mostrar(id('end-sugestoes'), false);
    mostrar(id('end-sem-resultado'), false);
    busca.setAttribute('aria-expanded', 'false');
    busca.removeAttribute('aria-activedescendant');
  }

  function aoDigitar() {
    var texto = busca.value.trim().replace(/\s+/g, ' ');
    mostrar(id('end-limpar'), busca.value !== '');
    painel.dataset.digitando = texto ? '1' : '';
    clearTimeout(esperaDaBusca);
    if (texto.length < MINIMO_DE_LETRAS) { fecharLista(); return; }
    esperaDaBusca = setTimeout(function () {
      var minha = ++vezDaBusca;
      sessao = sessao || novoUuid();
      pedir(D.urlSugestoes, { q: texto, sessao: sessao }).then(function (achadas) {
        if (minha === vezDaBusca && aberto) desenharLista(achadas);
      }).catch(function (status) {
        if (minha === vezDaBusca && aberto) entrarSemMapa(status);
      });
    }, ESPERA_AO_DIGITAR);
  }

  function elemento(tag, texto) {
    var novo = document.createElement(tag);
    novo.textContent = texto; // textContent: o que vem de fora nunca vira HTML
    return novo;
  }

  function desenharLista(achadas) {
    fecharLista();
    itens = achadas;
    mostrar(id('end-sem-resultado'), !itens.length);
    if (!itens.length) { anunciar('Nenhum endereço encontrado'); return; }
    itens.forEach(function (item, i) {
      var linha = document.createElement('li');
      linha.id = 'end-opcao-' + i;
      linha.className = 'end-opcao';
      linha.setAttribute('role', 'option');
      linha.setAttribute('aria-selected', 'false');
      linha.dataset.indice = i;
      var icone = elemento('i', '');
      icone.className = 'ti ti-map-pin';
      icone.setAttribute('aria-hidden', 'true');
      var texto = document.createElement('span');
      texto.append(elemento('b', item.principal), elemento('small', item.secundario));
      linha.append(icone, texto);
      lista.appendChild(linha);
    });
    mostrar(id('end-sugestoes'), true);
    busca.setAttribute('aria-expanded', 'true');
    anunciar(itens.length + (itens.length === 1 ? ' sugestão' : ' sugestões'));
  }

  function marcarOpcao(indice) {
    marcada = (indice + itens.length) % itens.length;
    Array.from(lista.children).forEach(function (linha, i) {
      linha.setAttribute('aria-selected', i === marcada ? 'true' : 'false');
    });
    busca.setAttribute('aria-activedescendant', 'end-opcao-' + marcada);
    lista.children[marcada].scrollIntoView({ block: 'nearest' });
  }

  function escolherSugestao(indice) {
    var item = itens[indice];
    busca.value = item.principal;
    painel.dataset.digitando = '';
    fecharLista();
    interromper();
    comTexto('end-erro-local', '');
    comTexto('end-procurando', 'Buscando o endereço…');
    var minha = vez;
    buscando = true;
    atualizar();
    pedir(D.urlLugar, { id: item.id, sessao: sessao || novoUuid() }).then(function (lugar) {
      if (minha !== vez) return;
      var numero = item.principal.match(/, *(\d{1,6})$/);
      comecarEndereco(lugar, numero ? numero[1] : '');
      if (lugar.rua) { // já veio o endereço: não gasta outra consulta
        fora = !!D.soNaCidade && lugar.cidade !== '' && normalizar(lugar.cidade) !== normalizar(D.cidade);
        aplicar(lugar);
      } else {
        descobrirEndereco();
      }
    }).catch(function (status) {
      if (minha === vez) entrarSemMapa(status);
    });
    sessao = null; // a escolha encerra a busca
  }

  // Lugar novo (sugestão ou GPS): número e complemento do endereço anterior não valem mais.
  function comecarEndereco(lugar, numero) {
    comTexto('end-procurando', '');
    ponto = alvo = arredondar(lugar);
    if (modo === 'normal') {
      ['rua', 'complemento', 'referencia'].forEach(function (nome) { campo(nome).value = ''; });
      campo('numero').value = numero;
      numeroDaSugestao = numero !== '';
      marcarErro('numero', '');
    }
    if (tela !== 'mapa') veioDe = tela;
    irPara('mapa');
  }

  // ── Localização do aparelho: só no toque do botão ──
  var ERROS_DE_LOCAL = {
    1: 'Você não permitiu o acesso à localização. Sem problema: busque o endereço pelo nome da rua.',
    2: 'Não consegui pegar sua localização. Busque o endereço pelo nome da rua.',
    3: 'A localização demorou demais. Tente de novo ou busque o endereço pelo nome da rua.',
  };

  function usarLocalizacao() {
    var tinhaFora = fora;
    interromper();
    var minha = vez;
    comTexto('end-erro-local', '');
    function falhou(erro) {
      if (minha !== vez) return;
      comTexto('end-procurando', '');
      buscando = false;
      fora = tinhaFora;
      if (modo === 'normal' && tela === 'mapa' && !computador.matches) { ponto = null; fora = false; irPara('busca'); }
      atualizar();
      comTexto('end-erro-local', ERROS_DE_LOCAL[erro.code] || ERROS_DE_LOCAL[2]);
    }
    if (!navigator.geolocation) { falhou({}); return; }
    buscando = true;
    atualizar();
    comTexto('end-procurando', 'Procurando sua localização…');
    navigator.geolocation.getCurrentPosition(function (posicao) {
      if (minha !== vez) return;
      comecarEndereco({ lat: posicao.coords.latitude, lng: posicao.coords.longitude }, '');
      descobrirEndereco();
    }, falhou, { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 });
  }

  // ── Telas do painel ──
  function irPara(nova) {
    tela = nova;
    atualizar();
    painel.scrollTop = 0;
    colocarMapa();
    if (computador.matches) return;
    if (tela === 'busca') busca.focus();
    else if (tela === 'mapa') id('end-folha').focus();
    else id('end-titulo').focus();
  }

  function atualizar() {
    var estado = painel.dataset;
    estado.tela = tela;
    estado.modo = modo;
    estado.ponto = ponto ? '1' : '';
    estado.fora = fora ? '1' : '';
    estado.buscando = buscando ? '1' : '';
    estado.movendo = movendo ? '1' : '';

    var digitar = modo !== 'normal';
    id('end-titulo').textContent = computador.matches ? 'Endereço de entrega'
      : (tela === 'busca' ? 'Onde entregar?' : (digitar ? 'Digite o endereço' : 'Complete o endereço'));
    id('end-pilula-texto').textContent = modo === 'normal' && busca.value ? busca.value : 'Buscar endereço';
    id('end-achado-rua').textContent = modo === 'manual' && !valor('rua') ? 'Local marcado' : textoDaRua();
    id('end-achado-local').textContent = [valor('bairro'), valor('cidade')].filter(Boolean).join(' · ');
    id('end-dica').querySelector('span').textContent = movendo ? 'Solte o mapa para atualizar.'
      : (ponto ? 'Se o pino estiver fora do lugar, arraste o mapa.' : 'Arraste o mapa até o pino ficar na sua casa.');
    id('end-confirmar').disabled = !podeSalvar();
    id('end-salvar').disabled = !podeSalvar();
    id('end-ajuda-salvar').textContent = modo === 'sem-mapa' || ponto || buscando ? ''
      : (modo === 'manual' ? 'Marque o pino para poder salvar.' : 'Busque o endereço ou marque o pino no mapa.');
    id('end-sem-numero').checked = /^s\/?n$/i.test(valor('numero'));
    campo('numero').readOnly = id('end-sem-numero').checked;
  }

  function podeSalvar() { return modo === 'sem-mapa' || (!!ponto && !buscando && !fora); }

  function copiarCampos() {
    var copia = {};
    CAMPOS.forEach(function (nome) { copia[nome] = campo(nome).value; });
    return copia;
  }
  function colarCampos(copia) {
    CAMPOS.forEach(function (nome) { campo(nome).value = copia[nome]; });
  }

  function abrir(corrigir) {
    foto = { campos: copiarCampos(), escolha: escolha, modo: modoDoNovo };
    var doCartao = pontoDoCartao();
    aberto = true;
    interromper();
    ponto = escolha === 'novo' ? doCartao : null;
    alvo = doCartao || LOJA;
    sessao = null;
    painel.dataset.mexeu = '';
    if (D.soNaCidade || !valor('cidade')) campo('cidade').value = D.cidade;
    if (!corrigir) CAMPOS.forEach(function (nome) { marcarErro(nome, ''); });
    limparBusca();
    comTexto('end-erro-local', '');
    painel.showModal();
    document.documentElement.classList.add('overflow-hidden');
    if (mapaFalhou) { entrarSemMapa(); return; }
    // "Não achei" não perde o que foi digitado: volta no mesmo modo.
    modo = corrigir || (escolha === 'novo' && modoDoNovo === 'manual') ? 'manual' : 'normal';
    irPara(modo === 'manual' ? 'detalhes' : 'busca');
    if (computador.matches) (modo === 'manual' ? campo('rua') : busca).focus();
  }

  function fechar(salvou) {
    interromper();
    fecharLista();
    if (!salvou && foto) {
      colarCampos(foto.campos);
      escolha = foto.escolha;
      modoDoNovo = foto.modo;
    }
    foto = null;
    aberto = false;
    if (painel.open) painel.close();
    document.documentElement.classList.remove('overflow-hidden');
    atualizarCartao();
    var trocar = id('end-trocar');
    (trocar.classList.contains('hidden') ? id('end-vazio').querySelector('button') : trocar).focus({ preventScroll: true });
  }

  function voltar() {
    if (computador.matches || tela === 'busca' || (tela === 'detalhes' && modo === 'sem-mapa')) { fechar(false); return; }
    if (tela === 'detalhes') {
      if (modo === 'manual') { buscarOutro(); return; }
      veioDe = 'busca';
      irPara('mapa');
      return;
    }
    interromper();
    if (veioDe === 'detalhes') { // desistiu do ajuste: volta o ponto e o texto de antes
      colarCampos(antesDoMapa.campos);
      ponto = antesDoMapa.ponto;
    } else {
      ponto = null;
    }
    irPara(veioDe);
  }

  function ajustarNoMapa() {
    antesDoMapa = { campos: copiarCampos(), ponto: ponto };
    veioDe = 'detalhes';
    irPara('mapa');
  }

  function buscarOutro() {
    interromper();
    ponto = null;
    modo = 'normal';
    irPara('busca');
    if (computador.matches) busca.focus();
  }

  function naoAchei() {
    interromper();
    fecharLista();
    modo = 'manual';
    ponto = null;
    alvo = LOJA;
    ['rua', 'bairro', 'numero', 'complemento', 'referencia'].forEach(function (nome) { campo(nome).value = ''; });
    irPara('detalhes');
    if (computador.matches) campo('rua').focus();
  }

  function limparBusca() {
    busca.value = '';
    painel.dataset.digitando = '';
    mostrar(id('end-limpar'), false);
    fecharLista();
  }

  function marcarErro(nome, mensagem) {
    var aviso = id('erro-' + nome);
    if (!aviso) return; // latitude e longitude não têm aviso próprio
    aviso.textContent = mensagem;
    mostrar(aviso, mensagem !== '');
    campo(nome).classList.toggle('campo-erro', mensagem !== '');
    if (mensagem) campo(nome).setAttribute('aria-invalid', 'true');
    else campo(nome).removeAttribute('aria-invalid');
  }

  // Só adianta o aviso: o servidor confere tudo de novo.
  var OBRIGATORIOS = {
    rua: 'Informe a rua.', bairro: 'Informe o bairro.', cidade: 'Informe a cidade.', numero: 'Informe o número (ou "s/n").',
  };

  function salvar() {
    if (!podeSalvar()) return;
    var primeiro = null;
    Object.keys(OBRIGATORIOS).forEach(function (nome) {
      var vazio = !/[0-9A-Za-z\u00c0-\u024f]/.test(valor(nome)); // só pontuação conta como vazio
      marcarErro(nome, vazio ? OBRIGATORIOS[nome] : '');
      if (vazio && !primeiro) primeiro = nome;
    });
    if (primeiro) { campo(primeiro).focus(); return; }
    campo('latitude').value = ponto ? ponto.lat.toFixed(6) : '';
    campo('longitude').value = ponto ? ponto.lng.toFixed(6) : '';
    escolha = 'novo';
    modoDoNovo = modo;
    fechar(true);
  }

  // Volta ao endereço da conta: os campos do endereço novo ficam vazios.
  function usarSalvo() {
    CAMPOS.forEach(function (nome) { campo(nome).value = nome === 'cidade' ? D.cidade : ''; });
    if (D.lugar === 'checkout') {
      campo('latitude').value = D.pontoSalvoLat;
      campo('longitude').value = D.pontoSalvoLng;
    }
    escolha = 'salvo';
  }

  // ── Cartão com o resumo, fora do painel ──
  function atualizarCartao() {
    var salvo = escolha === 'salvo';
    var novo = escolha === 'novo';
    var principal = salvo ? D.salvoPrincipal : [valor('rua'), valor('numero'), valor('complemento')].filter(Boolean).join(', ');
    var local = salvo ? D.salvoLocal : [valor('bairro'), valor('cidade')].join(' · ');
    var referencia = salvo ? D.salvoReferencia : valor('referencia');
    id('end-linha-principal').textContent = principal;
    id('end-linha-local').textContent = local;
    id('end-linha-referencia').textContent = referencia ? 'Ref.: ' + referencia : '';
    mostrar(id('end-resumo'), salvo || novo);
    mostrar(id('end-trocar'), salvo || novo);
    mostrar(id('end-vazio'), !salvo && !novo);
    mostrar(id('end-desfazer'), escolha === 'removido');
    mostrar(id('end-remover'), salvo || novo);
    id('end-texto-vazio').textContent = escolha === 'removido'
      ? 'O endereço e o ponto no mapa serão apagados quando você salvar as alterações.'
      : 'Nenhum endereço informado.';
    if (id('usar-endereco-salvo')) id('usar-endereco-salvo').disabled = !salvo;
    if (campo('remover_endereco')) campo('remover_endereco').checked = escolha === 'removido';

    // Para a página (checkout.js): qual endereço vale agora e como ele aparece na revisão.
    D.escolha = escolha;
    D.texto = principal + (local ? ' — ' + local.replace(' · ', ', ') : '') + (referencia ? ' (' + referencia + ')' : '');
    D.comPonto = pontoDoCartao() ? '1' : '';
    colocarMapa();
    raiz.dispatchEvent(new CustomEvent('endereco:mudou', { bubbles: true }));
  }

  function remover() {
    var tinhaSalvo = D.salvoPrincipal !== '';
    usarSalvo();
    escolha = tinhaSalvo ? 'removido' : '';
    atualizarCartao();
    id('end-vazio').querySelector('button').focus();
  }

  var ACOES = {
    'end-abrir': function () { abrir(false); },
    'end-voltar': voltar,
    'end-limpar': function () { limparBusca(); busca.focus(); },
    'end-localizacao': usarLocalizacao,
    'end-usar-salvo': function () { usarSalvo(); fechar(true); },
    'end-nao-achei': naoAchei,
    'end-buscar-outro': buscarOutro,
    'end-ajustar': ajustarNoMapa,
    'end-confirmar': function () { irPara('detalhes'); },
    'end-salvar': salvar,
    'end-remover': remover,
    'end-desfazer': function () { usarSalvo(); atualizarCartao(); id('end-trocar').focus(); },
    'end-retirar': function () {
      fechar(false);
      raiz.dispatchEvent(new CustomEvent('endereco:retirar', { bubbles: true }));
    },
  };

  raiz.addEventListener('click', function (e) {
    var opcao = e.target.closest('#end-lista [data-indice]');
    if (opcao) { escolherSugestao(Number(opcao.dataset.indice)); return; }
    var botao = e.target.closest('[data-acao]');
    if (!botao || !ACOES[botao.dataset.acao]) return;
    e.preventDefault(); // "Trocar" é um link para funcionar sem JavaScript
    ACOES[botao.dataset.acao]();
  });

  // Link do resumo de erros do checkout para um campo que está dentro do painel fechado.
  document.addEventListener('click', function (e) {
    var link = e.target.closest('[data-acao="ir-ao-campo"]');
    var destino = link && campo(link.dataset.valor);
    if (destino && painel.contains(destino) && !aberto) { abrir(true); destino.focus(); }
  });

  busca.addEventListener('input', aoDigitar);
  busca.addEventListener('keydown', function (e) {
    var temLista = itens.length > 0;
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && temLista) {
      e.preventDefault();
      marcarOpcao(e.key === 'ArrowDown' ? marcada + 1 : (marcada < 0 ? itens.length - 1 : marcada - 1));
    } else if (e.key === 'Escape' && temLista) {
      e.preventDefault(); // fecha só a lista, não o painel
      fecharLista();
    } else if (e.key === 'Enter' && temLista) {
      escolherSugestao(Math.max(marcada, 0));
    }
  });

  painel.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' || e.target.tagName !== 'INPUT') return;
    e.preventDefault(); // Enter não pode enviar o formulário da página
    if (e.target !== busca && e.target.type !== 'checkbox') salvar();
  });
  painel.addEventListener('input', function (e) {
    if (e.target.getAttribute('aria-invalid')) marcarErro(e.target.name, '');
    if (e.target === campo('numero')) numeroDaSugestao = false;
  });
  id('end-sem-numero').addEventListener('change', function (e) {
    var semNumero = e.target.checked;
    campo('numero').value = semNumero ? 's/n' : '';
    numeroDaSugestao = false;
    marcarErro('numero', '');
    atualizar();
    if (!semNumero) campo('numero').focus();
  });

  painel.addEventListener('cancel', function (e) { // Esc
    if (e.target !== painel) return;
    e.preventDefault();
    voltar();
  });
  painel.addEventListener('close', function () { if (aberto) fechar(false); });
  computador.addEventListener('change', function () { if (aberto) { atualizar(); colocarMapa(); } });

  // Entrega/retirada mostra ou esconde o cartão: o mapa só carrega quando aparece.
  document.addEventListener('change', function (e) {
    if (e.target.name === 'recebimento') setTimeout(colocarMapa, 0);
  });
  window.addEventListener('pageshow', function (e) { if (e.persisted) atualizarCartao(); });

  // ── Início ──
  painel.removeAttribute('open');
  painel.classList.add('end-modal');
  raiz.querySelectorAll('.js-end').forEach(function (el) { el.classList.remove('hidden'); });
  raiz.querySelectorAll('.js-end-sem').forEach(function (el) { el.classList.add('hidden'); });
  D.pronto = '1';
  atualizarCartao();
  if (D.comErro && escolha === 'novo') abrir(true); // o servidor recusou um campo que está no painel
})();
