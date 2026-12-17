/** Configuração do Tailwind. Depois de mudar aqui, gere o CSS de novo (ver README, "Mudar o visual"). */
module.exports = {
  // Arquivos onde o Tailwind procura nomes de classes. Classe que não aparece aqui não vai para o CSS.
  content: [
    './templates/**/*.html',
    './static/js/**/*.js',
    './apps/**/*.py',
  ],
  theme: {
    extend: {
      // Cores da loja num só lugar.
      colors: {
        primary: '#1A3FAA',   // azul royal: barra, botões, links
        marinho: '#0B2A6F',   // títulos, preços, rodapé, hover
        ciano: '#29AADF',     // só enfeite; nunca texto nem fundo de texto
        gelo: '#EAF6FC',      // fundos suaves
        claro: '#e6f6fd',     // texto sobre marinho
        ceu: '#cfeefb',       // subtítulo sobre royal
        borda: '#dbe7f5',     // borda dos cartões
        campo: '#9db4d8',     // borda da busca
        whatsapp: '#25D366',
      },
    },
  },
}
