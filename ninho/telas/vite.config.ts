import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { VitePWA } from 'vite-plugin-pwa'

// O build vai para dist/, que o servidor do ninho entrega (ninho/servidor/app.py): a página do ninho em "/" e a do
// calendário em "/calendario/", com a casca de cada um (docs/architecture-v2/calendar.md, "The shell").
// No `npm run dev`, as rotas vão ao servidor do ninho na porta de docs/commands.md.
export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss(), VitePWA({
    // O service worker (df-4x4ht.5) guarda os arquivos do build das duas páginas, para o app abrir sem rede, e nada
    // de /api: os dados ficam na cópia local (src/guarda). Uma versão nova espera o toque da pessoa
    // (src/guarda/Versao.tsx, que é quem registra). O base das telas é './', mas o sw.js é um só, na raiz, e a
    // página /calendario/ registra o mesmo. O ninho segue sem manifest; o do calendário é o de public/calendario.
    registerType: 'prompt',
    injectRegister: false,
    manifest: false,
    base: '/',
    buildBase: '/',
    scope: '/',
    workbox: {
      globPatterns: ['**/*.{html,js,css,woff2,png,svg,webmanifest}'],
      // Sem página reserva: cada endereço recebe a sua página (/ ou /calendario/), com o ?tela= e o resto que tiver.
      navigateFallback: null,
      ignoreURLParametersMatching: [/.*/],
      cleanupOutdatedCaches: true,
    },
  })],
  build: { rolldownOptions: { input: ['index.html', 'calendario/index.html'] } },
  // O logo vem de ninho/identidade, fora desta pasta: o `npm run dev` precisa poder lê-lo.
  server: { proxy: { '/api': 'http://127.0.0.1:8100' }, fs: { allow: ['.', '../identidade'] } },
})
