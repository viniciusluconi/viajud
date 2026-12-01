// Viajud: ponte entre o servidor (Playwright) e os coletores da extensão.
// Substitui o chrome.runtime da extensão: o progresso vai para o servidor e os comandos chegam por __FL_COMANDO__.
(() => {
  if (globalThis.__FL_PONTE__) return;
  globalThis.__FL_PONTE__ = true;
  const ouvintes = [];
  const runtime = {
    sendMessage: (m) => {
      try {
        if (m && m.evento === 'progresso' && typeof globalThis.__flProgresso === 'function') {
          globalThis.__flProgresso(String(m.texto || ''));
        }
      } catch (e) { /* sem servidor ouvindo */ }
    },
    onMessage: { addListener: (fn) => ouvintes.push(fn) },
  };
  try {
    if (!globalThis.chrome) globalThis.chrome = {};
    globalThis.chrome.runtime = runtime;
  } catch (e) {
    Object.defineProperty(globalThis, 'chrome', { value: { runtime }, configurable: true });
  }
  globalThis.__FL_COMANDO__ = (msg) => new Promise((resolve) => {
    for (const fn of ouvintes) {
      if (fn(msg, null, resolve) === true) return;
    }
    resolve({ ok: false, erro: `Comando desconhecido: ${msg && msg.cmd}` });
  });
})();
