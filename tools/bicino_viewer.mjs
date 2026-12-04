// Headless viewer for tools/bicino_viewer_bench.py: open the live board page in a dedicated
// headless Chrome, time every WebSocket message the page handles, and report on SIGTERM.
//   node tools/bicino_viewer.mjs DEBUG_PORT PAGE_URL OUTPUT_JSON
// Instrumentation wraps the page's own `ws.onmessage` handler (web/run.html); it records
// arrival time, size and handler duration for each message, and for each display frame the
// delay until the next animation frame (the earliest the new pixels can be presented).
import fs from 'node:fs/promises';

const [port, url, output] = process.argv.slice(2);
if (!port || !url || !output) throw Error('Usage: node bicino_viewer.mjs DEBUG_PORT PAGE_URL OUTPUT_JSON');
const INSTRUMENT = `(() => {
  const b = window.__bench = {messages: 0, bytes: 0, frames: [], stats: [], handlerMs: [], longTasks: 0, connectedAt: null};
  try { new PerformanceObserver(l => { b.longTasks += l.getEntries().length; }).observe({type: 'longtask', buffered: true}); } catch (e) {}
  const Native = window.WebSocket, setter = Object.getOwnPropertyDescriptor(Native.prototype, 'onmessage').set;
  window.WebSocket = function (...args) {
    const ws = new Native(...args);
    ws.addEventListener('open', () => { b.connectedAt = performance.now(); });
    let handler = null;
    Object.defineProperty(ws, 'onmessage', {configurable: true, get: () => handler, set: f => {
      handler = f;
      setter.call(ws, ev => {
        const t0 = performance.now(), data = ev.data, size = typeof data === 'string' ? data.length : data.byteLength;
        b.messages++; b.bytes += size;
        try { f.call(ws, ev); } finally {
          const t1 = performance.now(); b.handlerMs.push(t1 - t0);
          if (typeof data === 'string') {
            if (data.startsWith('{"t":"stat"')) { const m = JSON.parse(data); b.stats.push([t0, m.time, m.behind, m.resyncs, m.speed, m.frames]); }
          } else if (new Uint8Array(data, 0, 1)[0] === 1) {
            const frame = {at: t0, bytes: size, handlerMs: t1 - t0};
            b.frames.push(frame);
            requestAnimationFrame(t => { frame.toAnimationFrameMs = t - t0; });
          }
        }
      });
    }});
    return ws;
  };
  window.WebSocket.prototype = Native.prototype;
  Object.assign(window.WebSocket, {CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3});
})();`;

const version = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json();
const ws = new WebSocket(version.webSocketDebuggerUrl);
await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
let sequence = 0;
const pending = new Map();
const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
  const id = ++sequence;
  pending.set(id, {resolve, reject});
  ws.send(JSON.stringify({id, method, params, ...(sessionId ? {sessionId} : {})}));
});
ws.onmessage = ({data}) => {
  const message = JSON.parse(data);
  const request = message.id && pending.get(message.id);
  if (!request) return;
  pending.delete(message.id);
  if (message.error) request.reject(Error(JSON.stringify(message.error)));
  else request.resolve(message.result);
};
const {targetId} = await send('Target.createTarget', {url: 'about:blank'});
const {sessionId} = await send('Target.attachToTarget', {targetId, flatten: true});
await send('Page.enable', {}, sessionId);
await send('Performance.enable', {}, sessionId);
await send('Page.addScriptToEvaluateOnNewDocument', {source: INSTRUMENT}, sessionId);
await send('Page.navigate', {url}, sessionId);
process.stdout.write('viewer: navigated\n');

let stopping = false;
const finish = async () => {
  if (stopping) return;
  stopping = true;
  const evaluate = async expression => (await send('Runtime.evaluate', {expression, returnByValue: true}, sessionId)).result.value;
  const bench = await evaluate('window.__bench');
  const metrics = Object.fromEntries((await send('Performance.getMetrics', {}, sessionId)).metrics.map(m => [m.name, m.value]));
  await fs.writeFile(output, JSON.stringify({version: {browser: version.Browser, v8: version['V8-Version']}, bench, metrics}) + '\n');
  await send('Browser.close').catch(() => {});
  ws.close();
  process.exit(0);
};
process.on('SIGTERM', finish);
process.on('SIGINT', finish);
setInterval(() => {}, 1 << 30);
