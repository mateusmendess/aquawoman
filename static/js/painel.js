// JavaScript do painel (/painel/): mapa do pedido no modal e envio automático do status.
// O HTML marca os botões com data-acao="nome" e os selects de status com a classe
// js-status-pedido. Nenhum onclick/onchange dentro da página.
(function () {
  'use strict';

  var mapaPainel = null;
  var LOJA_LAT = -6.066532;
  var LOJA_LNG = -49.866094;

  function abrirMapaBtn(btn) {
    var id = btn.dataset.pedidoId;
    var nome = btn.dataset.pedidoNome;
    var endereco = btn.dataset.pedidoEndereco
      .replace(/\\u[0-9A-Fa-f]{4}/g, function(m) {
        return String.fromCharCode(parseInt(m.slice(2), 16));
      })
      .replace(/\n|\r/g, ' ').trim();
    var lat = btn.dataset.clienteLat || null;
    var lng = btn.dataset.clienteLng || null;
    abrirMapa(id, nome, endereco, lat, lng);
  }

  function abrirMapa(pedidoId, nome, endereco, clienteLat, clienteLng) {
    if (clienteLat) clienteLat = parseFloat(String(clienteLat).replace(',', '.'));
    if (clienteLng) clienteLng = parseFloat(String(clienteLng).replace(',', '.'));

    document.getElementById('modal-distancia').textContent = '—';
    document.getElementById('modal-tempo').textContent = '—';

    if (!clienteLat || !clienteLng || isNaN(clienteLat) || isNaN(clienteLng)) {
      document.getElementById('modal-sem-pin-titulo').textContent = 'Pedido #' + pedidoId + ' — ' + nome;
      document.getElementById('modal-sem-pin-endereco').textContent = endereco;
      document.getElementById('modal-sem-pin-gmaps').href =
        'https://www.google.com/maps/dir/' + LOJA_LAT + ',' + LOJA_LNG + '/' + encodeURIComponent(endereco);
      document.getElementById('modal-sem-pin').style.display = 'flex';
      return;
    }

    document.getElementById('modal-mapa').style.display = 'flex';
    document.getElementById('modal-titulo').textContent = 'Pedido #' + pedidoId + ' — ' + nome;
    document.getElementById('modal-endereco').textContent = endereco;

    setTimeout(function() {
      if (mapaPainel) { mapaPainel.remove(); mapaPainel = null; }

      mapaPainel = L.map('mapa-painel').setView([LOJA_LAT, LOJA_LNG], 14);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© OpenStreetMap'
      }).addTo(mapaPainel);

      var lojaIcon = L.divIcon({
        html: '<div style="background:#1A3FAA;color:white;border-radius:50%;width:28px;height:28px;display:flex;align-items:center;justify-content:center;font-size:14px;border:2px solid white;box-shadow:0 2px 6px rgba(0,0,0,0.3);">🏪</div>',
        iconSize: [28, 28], iconAnchor: [14, 14], className: ''
      });

      var clienteIcon = L.divIcon({
        html: '<div style="background:#29AADF;color:white;border-radius:50%;width:28px;height:28px;display:flex;align-items:center;justify-content:center;font-size:14px;border:2px solid white;box-shadow:0 2px 6px rgba(0,0,0,0.3);">📍</div>',
        iconSize: [28, 28], iconAnchor: [14, 28], className: ''
      });

      L.marker([LOJA_LAT, LOJA_LNG], {icon: lojaIcon}).addTo(mapaPainel).bindPopup('Aquawoman');
      L.marker([clienteLat, clienteLng], {icon: clienteIcon}).addTo(mapaPainel).bindPopup('Cliente');

      var bounds = L.latLngBounds([[LOJA_LAT, LOJA_LNG], [clienteLat, clienteLng]]);
      mapaPainel.fitBounds(bounds, {padding: [40, 40]});

      fetch('https://router.project-osrm.org/route/v1/driving/' + LOJA_LNG + ',' + LOJA_LAT + ';' + clienteLng + ',' + clienteLat + '?overview=full&geometries=geojson')
        .then(function(r) { return r.json(); })
        .then(function(routeData) {
          if (routeData.routes && routeData.routes.length > 0) {
            var route = routeData.routes[0];
            var km = (route.distance / 1000).toFixed(1);
            var min = Math.round(route.duration / 60);
            document.getElementById('modal-distancia').textContent = km + ' km';
            document.getElementById('modal-tempo').textContent = '~' + min + ' min';
            L.geoJSON(route.geometry, {
              style: { color: '#29AADF', weight: 4, opacity: 0.8 }
            }).addTo(mapaPainel);
            document.getElementById('modal-gmaps').href =
              'https://www.google.com/maps/dir/' + LOJA_LAT + ',' + LOJA_LNG + '/' + clienteLat + ',' + clienteLng;
          }
        });
    }, 100);
  }

  function fecharMapa() {
    document.getElementById('modal-mapa').style.display = 'none';
    if (mapaPainel) { mapaPainel.remove(); mapaPainel = null; }
  }

  function fecharSemPin() {
    document.getElementById('modal-sem-pin').style.display = 'none';
  }

  var ACOES = {
    'abrir-mapa': abrirMapaBtn,
    'fechar-mapa': fecharMapa,
    'fechar-sem-pin': fecharSemPin,
  };

  document.addEventListener('click', function (e) {
    var alvo = e.target.closest('[data-acao]');
    if (alvo && ACOES[alvo.dataset.acao]) ACOES[alvo.dataset.acao](alvo, e);
  });

  // Mudar o status no select envia o formulário do próprio select.
  document.addEventListener('change', function (e) {
    var select = e.target.closest('.js-status-pedido');
    if (select) select.form.submit();
  });
})();
