/* Independent review helper: print seed card display values and the first manual settlement log.
 * Read-only; run from repo root:  node docs/prototype/review/checks/dump_seed_dynamics.js
 */
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..', '..', '..', 'prototype', 'web');
const mem = {};
const sandbox = {
  window: {},
  localStorage: {
    getItem: (k) => (k in mem ? mem[k] : null),
    setItem: (k, v) => { mem[k] = String(v); },
    removeItem: (k) => { delete mem[k]; },
  },
  console, setTimeout, clearTimeout, Date, JSON, Math, encodeURIComponent, decodeURIComponent,
};
sandbox.window = sandbox;
vm.createContext(sandbox);
for (const f of ['js/mock-data.js', 'js/store.js']) {
  vm.runInContext(fs.readFileSync(path.join(ROOT, f), 'utf8'), sandbox, { filename: f });
}
const S = sandbox.PILove.store;
const A = sandbox.PILove.actions;

console.log('== u_a card display values at day', S.getState().currentDay);
for (const it of S.listChats(S.getState(), 'u_a')) {
  console.log(`${it.peerId} | pinned=${it.pinned} | display ${it.presence}/${it.opacity} | stored ${it.conv.dynamics.presence}/${it.conv.dynamics.opacity} | state=${it.dynamicsState}`);
}
A.adminSettle();
console.log('== first manual settlement log (day 0)');
for (const it of S.getState().runs[0].items) {
  console.log(`-- ${it.conv_id} [${it.code}]`);
  it.lines.forEach((l) => console.log('   ' + l));
}
