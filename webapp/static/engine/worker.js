/* Pikafish (ningh mirror) Web Worker.
   Interface: post {type:'init', base} then {type:'command', command}.
   Receives: {type:'ready'}, {type:'line', line}, {type:'error', error}. */
let Module = null;
let ready = false;
let pending = null;

self.addEventListener('message', async (event) => {
  const msg = event.data || {};
  if (msg.type === 'init') {
    try {
      Module = {};
      const base = msg.base.endsWith('/') ? msg.base : msg.base + '/';
      Module.locateFile = (path) => base + path;
      Module.read_stdout = (line) => self.postMessage({ type: 'line', line: String(line) });
      Module.print = (line) => self.postMessage({ type: 'line', line: String(line) });
      Module.printErr = (line) => self.postMessage({ type: 'stderr', line: String(line) });
      importScripts(base + 'pikafish-single-simd.js');
      await new Promise((resolve, reject) => {
        const orig = Module.onRuntimeInitialized;
        Module.onRuntimeInitialized = () => {
          try { if (typeof orig === 'function') orig(); } catch (e) {}
          ready = true;
          resolve();
        };
        // If already initialized synchronously, resolve on next tick.
        setTimeout(() => { if (ready) resolve(); }, 0);
      });
      self.postMessage({ type: 'ready' });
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
