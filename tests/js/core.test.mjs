// Tests für die Datenengine im Browser (static/js/core.js) – läuft mit `node --test tests/js`
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

// core.js in einer Sandbox laden, die einen Browser nur so weit nachbildet, wie nötig
const ctx = { console, Intl, fetch: () => Promise.reject(new Error('offline')), document: { querySelectorAll: () => [] } };
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(readFileSync(new URL('../../static/js/core.js', import.meta.url), 'utf8'), ctx);
const { DS } = ctx;

const ROWS = [
  { Datum: '2026-10-05', Produkt: 'CodeNest IDE', Region: 'Süd', Umsatz: 100 },
  { Datum: '2026-11-10', Produkt: 'CodeNest IDE', Region: 'Nord', Umsatz: 300 },
  { Datum: '2026-11-20', Produkt: 'TaskPilot Pro', Region: 'Süd', Umsatz: 50 },
  { Datum: '2026-12-01', Produkt: 'TaskPilot Pro', Region: 'Nord', Umsatz: 150 },
];
const plain = (x) => JSON.parse(JSON.stringify(x)); // Objekte aus der Sandbox vergleichbar machen

test('Filter: Vergleichsoperatoren für Text, Zahlen und Datum', () => {
  const n = (...rules) => DS.data.filter(ROWS, rules.map(([column, op, value]) => ({ column, op, value }))).length;
  assert.equal(n(['Region', '=', 'Süd']), 2);
  assert.equal(n(['Region', '!=', 'Süd']), 2);
  assert.equal(n(['Umsatz', '>', '100']), 2);
  assert.equal(n(['Umsatz', '<=', '100']), 2);
  assert.equal(n(['Produkt', 'enthält', 'pilot']), 2);
  assert.equal(n(['Produkt', 'in', 'CodeNest IDE, X']), 2);
  assert.equal(n(['Datum', '>=', '2026-11-01'], ['Datum', '<=', '2026-11-30T23:59:59']), 2);
  assert.equal(n(['Region', '=', '']), 4, 'leere Filter werden ignoriert');
});

test('Filter: fehlende Werte erfüllen keinen Vergleich', () => {
  assert.equal(DS.data.filter([{ a: null }, { a: 5 }], [{ column: 'a', op: '>', value: '1' }]).length, 1);
});

test('dateKey gruppiert nach Tag, Monat, Quartal und Jahr', () => {
  assert.equal(DS.data.dateKey('2026-11-20', 'month'), '2026-11');
  assert.equal(DS.data.dateKey('2026-11-20', 'quarter'), '2026-Q4');
  assert.equal(DS.data.dateKey('2026-02-03', 'quarter'), '2026-Q1');
  assert.equal(DS.data.dateKey('2026-11-20', 'year'), '2026');
  assert.equal(DS.data.dateKey('2026-11', 'day'), '2026-11-01');
  assert.equal(DS.data.dateKey('2026-11-20', 'none'), '2026-11-20');
});

test('reduce: alle Aggregationen', () => {
  const v = [1, 2, 3, null, 'x'];
  assert.equal(DS.data.reduce(v, 'sum'), 6);
  assert.equal(DS.data.reduce(v, 'avg'), 2);
  assert.equal(DS.data.reduce(v, 'count'), 5);
  assert.equal(DS.data.reduce(['a', 'a', 'b'], 'distinct'), 2);
  assert.equal(DS.data.reduce(v, 'min'), 1);
  assert.equal(DS.data.reduce(v, 'max'), 3);
  assert.equal(DS.data.reduce([], 'avg'), null);
});

test('aggregate: Zeitachsen werden chronologisch sortiert', () => {
  const r = DS.data.aggregate([...ROWS].reverse(), { dimension: 'Datum', dateGroup: 'month', measures: ['Umsatz'], sort: 'none' });
  assert.deepEqual(plain(r.labels), ['2026-10', '2026-11', '2026-12']);
  assert.deepEqual(plain(r.series[0].values), [100, 350, 150]);
});

test('aggregate: Sortierung nach Wert und Limit', () => {
  const r = DS.data.aggregate(ROWS, { dimension: 'Produkt', measures: ['Umsatz'], sort: 'value-desc', limit: 1 });
  assert.deepEqual(plain(r.labels), ['CodeNest IDE']);
  assert.deepEqual(plain(r.series[0].values), [400]);
});

test('aggregate: Serien aufteilen (seriesBy) und Zählen ohne Kennzahl', () => {
  const r = DS.data.aggregate(ROWS, { dimension: 'Produkt', measures: ['Umsatz'], seriesBy: 'Region', sort: 'label' });
  assert.deepEqual(plain(r.series.map((s) => s.name)), ['Nord', 'Süd']);
  assert.deepEqual(plain(r.series.find((s) => s.name === 'Süd').values), [100, 50]);
  const c = DS.data.aggregate(ROWS, { dimension: 'Region', measures: [] });
  assert.equal(c.series[0].name, 'Anzahl');
  assert.deepEqual(plain(c.series[0].values), [2, 2]);
});

test('distinct sortiert Zahlen numerisch und Text alphabetisch', () => {
  assert.deepEqual(plain(DS.data.distinct([{ a: 10 }, { a: 2 }, { a: 10 }, { a: null }], 'a')), [2, 10]);
  assert.deepEqual(plain(DS.data.distinct(ROWS, 'Region')), ['Nord', 'Süd']);
});

test('Zahlenformat: deutsch, Währung, Prozent, kompakt', () => {
  const nbsp = (s) => s.replace(/\u00a0/g, ' ');
  assert.equal(nbsp(DS.fmt.number(1234567)), '1.234.567');
  assert.equal(nbsp(DS.fmt.number(1234.5, { format: 'currency', decimals: 2 })), '1.234,50 €');
  assert.equal(nbsp(DS.fmt.number(12.345, { format: 'percent', decimals: 1 })), '12,3 %');
  assert.equal(nbsp(DS.fmt.number(2500000, { format: 'compact' })), '2,5 Mio.');
  assert.equal(DS.fmt.number(null), '–');
});

test('HTML wird escaped', () => {
  assert.equal(DS.util.esc('<b onclick="x">&</b>'), '&lt;b onclick=&quot;x&quot;&gt;&amp;&lt;/b&gt;');
});

test('Farben: Palette und Transparenz', () => {
  const c = DS.theme.colors({ style: { palette: 'rot', color: '#123456' } }, 3);
  assert.equal(c.length, 3);
  assert.equal(c[0], '#123456', 'eigene Hauptfarbe hat Vorrang');
  assert.equal(DS.theme.alpha('#ff0000', 0.5), 'rgba(255, 0, 0, 0.5)');
});
