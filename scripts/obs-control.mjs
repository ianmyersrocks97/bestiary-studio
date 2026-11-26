// Loopback-only OBS WebSocket 5 client. Credentials stay in OBS's local config.
import fs from 'node:fs';
import crypto from 'node:crypto';
import path from 'node:path';

const config = JSON.parse(fs.readFileSync(path.join(process.env.APPDATA, 'obs-studio/plugin_config/obs-websocket/config.json'), 'utf8').replace(/^\uFEFF/, ''));
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8').replace(/^\uFEFF/, ''));
const socket = new WebSocket(`ws://127.0.0.1:${config.server_port || 4455}`);
const pending = new Map();
let serial = 0;
const hash = text => crypto.createHash('sha256').update(text).digest('base64');
const ready = new Promise((resolve, reject) => {
  const timeout = setTimeout(() => reject(new Error('OBS connection timed out')), 10000);
  socket.addEventListener('error', () => { clearTimeout(timeout); reject(new Error('OBS WebSocket unavailable')); });
  socket.addEventListener('close', event => { clearTimeout(timeout); if (event.code !== 1000) reject(new Error(`OBS closed connection ${event.code}`)); });
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data);
    if (message.op === 0) {
      const identify = {rpcVersion: 1, eventSubscriptions: 0};
      if (message.d.authentication) {
        const {salt, challenge} = message.d.authentication;
        identify.authentication = hash(hash(config.server_password + salt) + challenge);
      }
      socket.send(JSON.stringify({op: 1, d: identify}));
    } else if (message.op === 2) { clearTimeout(timeout); resolve(); }
    else if (message.op === 7) {
      const callback = pending.get(message.d.requestId);
      if (callback) { pending.delete(message.d.requestId); callback(message.d); }
    }
  });
});
try {
  await ready;
  const results = [];
  for (const action of Array.isArray(input) ? input : [input]) {
    const requestId = String(++serial);
    const result = await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => { pending.delete(requestId); reject(new Error(`OBS ${action.requestType} timed out`)); }, 10000);
      pending.set(requestId, data => { clearTimeout(timeout); resolve(data); });
      socket.send(JSON.stringify({op: 6, d: {requestType: action.requestType, requestId, requestData: action.requestData || {}}}));
    });
    results.push(result);
    if (!result.requestStatus.result && !action.allowFailure) throw new Error(JSON.stringify(result));
  }
  const output = JSON.stringify(results, null, 2);
  if (process.argv[3]) fs.writeFileSync(process.argv[3], output + '\n');
  console.log(output);
} finally { socket.close(1000); }
