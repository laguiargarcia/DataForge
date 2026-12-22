import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// O build vai para dist/, que o servidor do ninho entrega (ninho/servidor/app.py): a página do ninho em "/" e a do
// calendário em "/calendario/", com a casca de cada um (docs/architecture-v2/calendar.md, "The shell").
// No `npm run dev`, as rotas vão ao servidor do ninho na porta de docs/commands.md.
export default defineConfig({
  base: './',
  plugins: [react(), tailwindcss()],
  build: { rolldownOptions: { input: ['index.html', 'calendario/index.html'] } },
  // O logo vem de ninho/identidade, fora desta pasta: o `npm run dev` precisa poder lê-lo.
  server: { proxy: { '/api': 'http://127.0.0.1:8100' }, fs: { allow: ['.', '../identidade'] } },
})
