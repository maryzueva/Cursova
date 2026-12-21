import { defineConfig, loadEnv } from 'vite';

// Python-сервер за замовчуванням; змінюється через VITE_WS_URL у .env.local (напр., інший порт).
const DEFAULT_WS_URL = 'ws://127.0.0.1:8000/ws';

/** Адреса Python-сервера для проксі /ws/sea: та сама, що й у VITE_WS_URL, але без шляху. */
function seaProxyTarget(wsUrl: string): string {
  const url = new URL(wsUrl);
  // uvicorn слухає 127.0.0.1, а localhost у Node може піти на ::1.
  if (url.hostname === 'localhost') url.hostname = '127.0.0.1';
  return url.origin;
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  return {
    server: {
      port: 5173,
      proxy: {
        '/ws/sea': { target: seaProxyTarget(env.VITE_WS_URL || DEFAULT_WS_URL), ws: true },
      },
    },
  };
});
