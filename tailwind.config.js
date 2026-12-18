/** Configuração do Tailwind. Depois de mudar aqui, gere o CSS de novo (ver README, "Mudar o visual"). */
module.exports = {
  // Arquivos onde o Tailwind procura nomes de classes. Classe que não aparece aqui não vai para o CSS.
  content: [
    './templates/**/*.html',
    './static/js/**/*.js',
    './apps/**/*.py',
  ],
  // Componentes do sistema visual (static/src/input.css) que ainda não aparecem em nenhum template.
  // Sem isto o Tailwind os descarta do CSS gerado e o próximo pedido não os acharia.
  safelist: ['btn-claro', 'campo-erro', 'texto-erro'],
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
        borda: '#CFE6F4',     // borda dos cartões (era #dbe7f5 antes do R1a)
        campo: '#9DB4D8',     // borda dos campos
        fundo: '#F2F9FD',     // fundo da página
        agua: '#D9F0FB',      // abertura da home e área da foto/ícone
        whatsapp: '#25D366',
      },
      borderRadius: {
        cartao: '22px',
      },
      boxShadow: {
        suave: '0 6px 16px rgba(41,170,223,.15)',
      },
      // Fonte do site: Nunito hospedada em static/fonts (ver @font-face em static/src/input.css).
      fontFamily: {
        sans: ['Nunito', 'system-ui', 'sans-serif'],
      },
    },
  },
}
