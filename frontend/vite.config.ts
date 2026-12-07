import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const django = 'http://127.0.0.1:8000'
const rotasDjango = ['/api/', '/login/', '/mfa/', '/logout/', '/cadastro/', '/ativar-conta/',
  '/static/', '/media/']

export default defineConfig(({ command }) => ({
  base: command === 'build' ? '/gestao/' : '/',
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    cors: false,
    fs: { allow: ['.'] },
    proxy: Object.fromEntries(rotasDjango.map((rota) => [rota, { target: django }])),
  },
}))
