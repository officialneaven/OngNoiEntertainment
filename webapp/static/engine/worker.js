/* Pikafish (ningh mirror) Web Worker.
   Interface: post {type:'init', base} then {type:'command', command}.
   Receives: {type:'ready'}, {type:'line', line}, {type:'error', error}. */
let Module = null;
let ready = false;

self.addEventListener('message', (event) => {
  const msg = event.data || {};
  if (msg.type === 'init') {
    try {
      const base = msg.base.endsWith('/') ? msg.base : msg.base + '/';
      self.importScripts(base + 'pikafish-single-simd.js');
      // The engine script exposes a global Pikafish(config) factory that
      // resolves to the engine Module.
      self['Pikafish']({
        locateFile: (url) => {
          if (url === 'pikafish.wasm') return base + 'pikafish-single-simd.wasm';
          if (url === 'pikafish.nnue') return base + 'pikafish.data';
          return base + url;
        },
      }).then((mod) => {
        Module = mod;
        Module.read_stdout = (line) => self.postMessage({ type: 'line', line: String(line) });
        Module.print = (line) => self.postMessage({ type: 'line', line: String(line) });
        Module.printErr = (line) => self.postMessage({ type: 'stderr', line: String(line) });
        // Wait for Module.engine_ready (set by the engine once its
        // WebAssembly runtime is initialized), not only onRuntimeInitialized.
        const deadline = Date.now() + 30000;
        const check = () => {
          if (Module && Module.engine_ready) {
            ready = true;
            self.postMessage({ type: 'ready' });
          } else if (Date.now() > deadline) {
            self.postMessage({ type: 'error', error: 'Engine not ready' });
          } else {
            setTimeout(check, 20);
          }
        };
        check();
      }, (err) => {
        self.postMessage({ type: 'error', error: String(err && err.message ? err.message : err) });
      });
    } catch (err) {
      self.postMessage({ type: 'error', error: String(err && err.message ? err.message : err) });
    }
    return;
  }
  if (msg.type === 'command') {
    if (!ready || !Module || typeof Module.send_command !== 'function') {
      self.postMessage({ type: 'error', error: 'Engine not ready' });
      return;
    }
    try {
      Module.send_command(String(msg.command));
    } catch (err) {
      self.postMessage({ type: 'error', error: String(err && err.message ? err.message : err) });
    }
    return;
  }
});
