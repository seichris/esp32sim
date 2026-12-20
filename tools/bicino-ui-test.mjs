// Fork only: the page's rows for `--board bicino-175`. Run with `node --test tools/bicino-ui-test.mjs`.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const html = readFileSync(new URL('../web/run.html', import.meta.url), 'utf8');
const rowOf = id => html.match(new RegExp(`<div class="row" id="${id}"[^>]*>(.*?)</div>`, 's'))[1];
const buttons = row => [...row.matchAll(/<span class="boardbtn" data-(pin|power)="([^"]+)">([^<]+)/g)].map(([, , , label]) => label);

// The board message's lines that show or hide the two rows, run for one board name.
function shown(name) {
  const lines = html.split('\n').filter(line => /\$\('#(bicinobuttons|amoled175buttons)'\)\.style\.display =/.test(line));
  assert.equal(lines.length, 2, 'one line for each row');
  const rows = { '#bicinobuttons': { style: {} }, '#amoled175buttons': { style: {} } };
  vm.runInContext(lines.join('\n'), vm.createContext({ $: id => rows[id], m: { t: 'board', name } }));
  return Object.fromEntries(Object.entries(rows).map(([id, row]) => [id, row.style.display === '']));
}

test('bicino-175 shows its note and the 1.75 row: BOOT, PWR, USB power and the battery', () => {
  assert.deepEqual(shown('bicino-175'), { '#bicinobuttons': true, '#amoled175buttons': true });
  assert.deepEqual(shown('waveshare-amoled175'), { '#bicinobuttons': false, '#amoled175buttons': true });
  assert.deepEqual(shown('stopwatch'), { '#bicinobuttons': false, '#amoled175buttons': false });
});

test('the page has one BOOT for bicino-175, in the 1.75 row', () => {
  assert.deepEqual(buttons(rowOf('bicinobuttons')), [], 'the note row has no button of its own');
  assert.match(rowOf('bicinobuttons'), /pairing/);
  assert.deepEqual(buttons(rowOf('amoled175buttons')), ['BOOT (GPIO 0)', 'PWR']);
});
