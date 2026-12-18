// JavaScript da página /checkout/: escolha de recebimento, pagamento e quando pagar,
// mapa de entrega (Leaflet), mapa de retirada e envio do pedido.
// O HTML marca os botões com data-acao="nome" (e data-valor="...") e um único ouvinte de
// clique despacha para a função. O token CSRF vem de csrfToken() (main.js, meta do <head>).
(function () {
  'use strict';

  var mapaCheckout = null;
  var markerCheckout = null;
  var mapaRetirada = null;

  function atualizarBadgePin(temPin) {
    document.getElementById('pin-badge').style.display = temPin ? 'inline-flex' : 'none';
  }

  function removerPin() {
    if (markerCheckout) {
      mapaCheckout.removeLayer(markerCheckout);
      markerCheckout = null;
    }
    fetch('/salvar-localizacao/', {
      method: 'POST',
      headers: {'X-CSRFToken': csrfToken(), 'Content-Type': 'application/json'},
      body: JSON.stringify({lat: null, lng: null})
    });
    atualizarBadgePin(false);
  }

  function toggleMapa() {
    var box = document.getElementById('mapa-box');
    var btn = document.getElementById('btn-abrir-mapa');
    var aberto = box.style.display === 'block';
    if (aberto) {
      box.style.display = 'none';
      btn.innerHTML = '<i class="ti ti-map-pin text-primary" style="font-size:14px;" aria-hidden="true"></i> Selecionar no mapa';
    } else {
      box.style.display = 'block';
      btn.innerHTML = '<i class="ti ti-map-pin text-primary" style="font-size:14px;" aria-hidden="true"></i> Fechar mapa';
      setTimeout(function() {
        iniciarMapaCheckout();
        if (mapaCheckout) mapaCheckout.invalidateSize();
      }, 150);
    }
  }

  function iniciarMapaCheckout() {
    if (mapaCheckout) return;
    var mapaDiv = document.getElementById('mapa-checkout');
    var mapaLat = parseFloat(mapaDiv.dataset.lat);
    var mapaLng = parseFloat(mapaDiv.dataset.lng);
    mapaCheckout = L.map('mapa-checkout').setView([mapaLat, mapaLng], 14);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© OpenStreetMap'
    }).addTo(mapaCheckout);

    var lojaIcon = L.divIcon({
      html: '<div style="background:#1A3FAA;color:white;border-radius:50%;width:28px;height:28px;display:flex;align-items:center;justify-content:center;font-size:14px;border:2px solid white;box-shadow:0 2px 6px rgba(0,0,0,0.3);">🏪</div>',
      iconSize: [28, 28], iconAnchor: [14, 14], className: ''
    });
    L.marker([-6.066532, -49.866094], {icon: lojaIcon}).addTo(mapaCheckout).bindPopup('Aquawoman — Loja');

    if (mapaDiv.dataset.temLocalizacao === '1') {
      markerCheckout = L.marker([mapaLat, mapaLng]).addTo(mapaCheckout);
      atualizarBadgePin(true);
    } else {
      atualizarBadgePin(false);
    }

    mapaCheckout.on('click', function(e) {
      var latlng = e.latlng;
      if (markerCheckout) { markerCheckout.setLatLng(latlng); }
      else { markerCheckout = L.marker(latlng).addTo(mapaCheckout); }

      fetch('https://nominatim.openstreetmap.org/reverse?format=json&lat=' + latlng.lat + '&lon=' + latlng.lng)
        .then(function(r) { return r.json(); })
        .then(function(data) {
          document.getElementById('input-endereco').value = data.display_name || '';
        });

      fetch('/salvar-localizacao/', {
        method: 'POST',
        headers: {'X-CSRFToken': csrfToken(), 'Content-Type': 'application/json'},
        body: JSON.stringify({lat: latlng.lat, lng: latlng.lng})
      });

      atualizarBadgePin(true);
    });

    document.getElementById('input-endereco').addEventListener('input', function() {
      if (markerCheckout) {
        mapaCheckout.removeLayer(markerCheckout);
        markerCheckout = null;
        fetch('/salvar-localizacao/', {
          method: 'POST',
          headers: {'X-CSRFToken': csrfToken(), 'Content-Type': 'application/json'},
          body: JSON.stringify({lat: null, lng: null})
        });
        atualizarBadgePin(false);
      }
    });

    document.getElementById('input-endereco').addEventListener('keydown', function(e) {
      if (e.key === 'Enter') {
        e.preventDefault();
        var val = this.value.trim().split(',')[0];
        if (val.length < 5) return;
        fetch('/geocodificar/?q=' + encodeURIComponent(val + ', Parauapebas'))
          .then(function(r) { return r.json(); })
          .then(function(data) {
            if (data && data.length > 0) {
              var lat = parseFloat(data[0].lat);
              var lng = parseFloat(data[0].lon);
              mapaCheckout.setView([lat, lng], 16);
            }
          })
          .catch(function() {});
      }
    });
  }

  function iniciarMapaRetirada() {
    if (mapaRetirada) return;
    var LOJA_LAT = -6.066532, LOJA_LNG = -49.866094;
    mapaRetirada = L.map('mapa-retirada').setView([LOJA_LAT, LOJA_LNG], 16);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© OpenStreetMap'
    }).addTo(mapaRetirada);
    var lojaIcon = L.divIcon({
      html: '<div style="background:#1A3FAA;color:white;border-radius:50%;width:28px;height:28px;display:flex;align-items:center;justify-content:center;font-size:14px;border:2px solid white;box-shadow:0 2px 6px rgba(0,0,0,0.3);">🏪</div>',
      iconSize: [28, 28], iconAnchor: [14, 28], className: ''
    });
    L.marker([LOJA_LAT, LOJA_LNG], {icon: lojaIcon}).addTo(mapaRetirada).bindPopup('Aquawoman');
  }

  var tipoRecebimento = 'entrega';
  var tipoPagamento = 'dinheiro';
  var tipoQuando = 'depois';

  function atualizarBotaoCheckout() {
    const btns = [
      document.getElementById('btn-confirmar'),
      document.getElementById('btn-confirmar-mobile')
    ];
    const info = document.getElementById('info-btn');
    const infoDesktop = document.getElementById('info-btn-desktop');
    const local = tipoRecebimento === 'entrega' ? 'na entrega' : 'na retirada';
    const acao = tipoRecebimento === 'entrega' ? 'Confirmar pedido →' : 'Confirmar retirada →';

    btns.forEach(function(btn) {
      if (!btn) return;
      if (tipoPagamento === 'dinheiro') {
        btn.textContent = acao;
        btn.className = 'w-full bg-primary text-white py-3 rounded-xl font-medium hover:bg-marinho transition';
        document.getElementById('input-pagamento').value = 'entrega';
      } else if (tipoPagamento === 'pix') {
        if (tipoQuando === 'agora') {
          btn.textContent = 'Pagar agora via Pix →';
          btn.className = 'w-full bg-primary text-white py-3 rounded-xl font-medium hover:bg-marinho transition';
          document.getElementById('input-pagamento').value = 'online';
        } else {
          btn.textContent = acao;
          btn.className = 'w-full bg-primary text-white py-3 rounded-xl font-medium hover:bg-marinho transition';
          document.getElementById('input-pagamento').value = 'entrega';
        }
      } else if (tipoPagamento === 'cartao') {
        if (tipoQuando === 'agora') {
          btn.textContent = 'Pagar agora com Cartão →';
          btn.className = 'w-full bg-primary text-white py-3 rounded-xl font-medium hover:bg-marinho transition';
          document.getElementById('input-pagamento').value = 'online';
        } else {
          btn.textContent = acao;
          btn.className = 'w-full bg-primary text-white py-3 rounded-xl font-medium hover:bg-marinho transition';
          document.getElementById('input-pagamento').value = 'entrega';
        }
      }
    });

    var texto = '';
    if (tipoPagamento === 'dinheiro') {
      texto = `Você paga em dinheiro ${local}`;
    } else if (tipoPagamento === 'pix') {
      texto = tipoQuando === 'agora'
        ? 'Você será redirecionado para pagar via Pix agora'
        : `Você paga via Pix ${local}`;
    } else if (tipoPagamento === 'cartao') {
      texto = tipoQuando === 'agora'
        ? 'Você será redirecionado para pagar com cartão agora'
        : `Você paga no cartão ${local}`;
    }

    if (info) info.textContent = texto;
    if (infoDesktop) infoDesktop.textContent = texto;
  }

  function selecionarRecebimento(el, tipo) {
    document.querySelectorAll('.ck-opt').forEach(o => { o.classList.remove('active'); o.setAttribute('aria-pressed', 'false'); });
    el.classList.add('active');
    el.setAttribute('aria-pressed', 'true');
    tipoRecebimento = tipo;
    document.getElementById('campo-endereco').classList.toggle('hidden', tipo === 'retirada');
    document.getElementById('box-retirada').classList.toggle('hidden', tipo === 'entrega');
    document.getElementById('input-tipo-entrega').value = tipo;
    document.getElementById('quando-lbl').textContent = tipo === 'entrega' ? 'Na entrega' : 'Na retirada';
    document.getElementById('input-endereco').required = tipo === 'entrega';
    atualizarBotaoCheckout();
    if (tipo === 'retirada') {
      setTimeout(function() {
        iniciarMapaRetirada();
        if (mapaRetirada) mapaRetirada.invalidateSize();
      }, 100);
    }
  }

  function selecionarPagamento(el, tipo) {
    document.querySelectorAll('.ck-pay').forEach(p => { p.classList.remove('active'); p.setAttribute('aria-pressed', 'false'); });
    el.classList.add('active');
    el.setAttribute('aria-pressed', 'true');
    tipoPagamento = tipo;
    document.getElementById('input-forma-pagamento-tipo').value = tipo;
    const quando = document.getElementById('quando-pagar');
    if (tipo === 'pix' || tipo === 'cartao') {
      quando.classList.remove('hidden');
      document.querySelectorAll('.ck-when')[0].classList.add('active');
      document.querySelectorAll('.ck-when')[1].classList.remove('active');
      document.querySelectorAll('.ck-when')[0].setAttribute('aria-pressed', 'true');
      document.querySelectorAll('.ck-when')[1].setAttribute('aria-pressed', 'false');
      tipoQuando = 'agora';
    } else {
      quando.classList.add('hidden');
      tipoQuando = 'depois';
    }
    atualizarBotaoCheckout();
  }

  function selecionarQuando(el, tipo) {
    document.querySelectorAll('.ck-when').forEach(w => { w.classList.remove('active'); w.setAttribute('aria-pressed', 'false'); });
    el.classList.add('active');
    el.setAttribute('aria-pressed', 'true');
    tipoQuando = tipo;
    atualizarBotaoCheckout();
  }

  function confirmarPedido() {
    document.getElementById('form-checkout').submit();
  }

  // ── Despachante: botões com data-acao ──
  var ACOES = {
    'selecionar-recebimento': function (el) { selecionarRecebimento(el, el.dataset.valor); },
    'selecionar-pagamento': function (el) { selecionarPagamento(el, el.dataset.valor); },
    'selecionar-quando': function (el) { selecionarQuando(el, el.dataset.valor); },
    'alternar-mapa': toggleMapa,
    'remover-pin': removerPin,
    'confirmar-pedido': confirmarPedido,
  };

  document.addEventListener('click', function (e) {
    var alvo = e.target.closest('[data-acao]');
    if (alvo && ACOES[alvo.dataset.acao]) ACOES[alvo.dataset.acao](alvo, e);
  });
})();
