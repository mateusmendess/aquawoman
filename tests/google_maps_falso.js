// Imitação mínima do Google Maps para verificar o endereço no navegador SEM internet (pedido R3c).
// Só para testes: é entregue no lugar de https://maps.googleapis.com/maps/api/js pela interceptação do Playwright.
// Imita Map (getCenter, setCenter, setZoom, setOptions), "center_changed", "idle", arrastar e as setas do teclado.
(function () {
  'use strict';
  var GRAUS_POR_PIXEL = 0.00001;

  function Mapa(elemento, opcoes) {
    var mapa = this;
    this.centro = opcoes.center;
    this.ouvintes = {};
    this.opcoes = opcoes;
    window.__mapasCriados = (window.__mapasCriados || 0) + 1;
    window.__mapa = this;
    var fundo = document.createElement('div');
    fundo.className = 'h-full w-full bg-gelo';
    fundo.tabIndex = 0;
    fundo.setAttribute('role', 'region');
    fundo.setAttribute('aria-label', 'Mapa');
    elemento.appendChild(fundo);

    var inicio = null;
    fundo.addEventListener('pointerdown', function (e) {
      if (mapa.opcoes.gestureHandling === 'none') return;
      inicio = { x: e.clientX, y: e.clientY };
      fundo.setPointerCapture(e.pointerId);
    });
    fundo.addEventListener('pointermove', function (e) {
      if (!inicio) return;
      mapa.andar(inicio.x - e.clientX, inicio.y - e.clientY);
      inicio = { x: e.clientX, y: e.clientY };
    });
    fundo.addEventListener('pointerup', function () {
      if (inicio) mapa.avisar('idle');
      inicio = null;
    });
    fundo.addEventListener('keydown', function (e) {
      var passo = { ArrowUp: [0, -80], ArrowDown: [0, 80], ArrowLeft: [-80, 0], ArrowRight: [80, 0] }[e.key];
      if (!passo || !mapa.opcoes.keyboardShortcuts) return;
      e.preventDefault();
      mapa.andar(passo[0], passo[1]);
      mapa.avisarDepois();
    });
    this.avisarDepois();
  }
  Mapa.prototype.addListener = function (evento, funcao) {
    (this.ouvintes[evento] = this.ouvintes[evento] || []).push(funcao);
  };
  Mapa.prototype.avisar = function (evento) {
    (this.ouvintes[evento] || []).forEach(function (funcao) { funcao(); });
  };
  Mapa.prototype.avisarDepois = function () {
    var mapa = this;
    clearTimeout(this.relogio);
    this.relogio = setTimeout(function () { mapa.avisar('idle'); }, 30);
  };
  Mapa.prototype.getCenter = function () {
    var centro = this.centro;
    return { lat: function () { return centro.lat; }, lng: function () { return centro.lng; } };
  };
  Mapa.prototype.setCenter = function (centro) {
    this.centro = { lat: centro.lat, lng: centro.lng };
    this.avisar('center_changed');
    this.avisarDepois();
  };
  Mapa.prototype.andar = function (x, y) {
    this.centro = { lat: this.centro.lat - y * GRAUS_POR_PIXEL, lng: this.centro.lng + x * GRAUS_POR_PIXEL };
    this.avisar('center_changed');
  };
  Mapa.prototype.setZoom = function (zoom) { this.zoom = zoom; };
  Mapa.prototype.setOptions = function (opcoes) { Object.assign(this.opcoes, opcoes); };

  window.google = window.google || {};
  window.google.maps = window.google.maps || {};
  window.google.maps.importLibrary = function () { return Promise.resolve({ Map: Mapa }); };
  if (window.google.maps.__mapaPronto) window.google.maps.__mapaPronto();
})();
