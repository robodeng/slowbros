// Opens every page of The Long Tail in a real browser and reports anything that doesn't render.
//   node website/visual_qa.js <built site folder | https://address> <screenshots folder>
//   node website/visual_qa.js --self-test <built site folder>
// Prints a JSON report; exits 1 if anything failed. Screenshots are for the reviewer to look at.
const { chromium, devices } = require('playwright');
const fs = require('fs'), http = require('http'), path = require('path');

const TYPES = { '.html': 'text/html; charset=utf-8', '.json': 'application/json', '.webp': 'image/webp', '.png': 'image/png' };
function serve(dir) {
  const root = path.resolve(dir);
  const s = http.createServer((q, r) => {
    const f = path.join(root, decodeURIComponent(q.url.split('?')[0]).replace(/\/$/, '/index.html'));
    if (!f.startsWith(root + path.sep) || !fs.existsSync(f)) return r.writeHead(404).end();
    r.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' });
    fs.createReadStream(f).pipe(r);
  });
  return new Promise(ok => s.listen(0, '127.0.0.1', () => ok([`http://127.0.0.1:${s.address().port}/`, s])));
}

// Runs in the page. Decodes every picture, so a missing file, a broken file and a blank slot all count.
async function inspect() {
  const bad = [], note = [], shown = e => e.getClientRects().length > 0;
  const load = src => new Promise(ok => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });
  const label = e => (e.getAttribute('aria-label') || e.alt || e.closest('.row,tr,article')?.querySelector('h3,.nm span')?.textContent || e.src || '').trim();
  let images = 0, charts = 0;
  for (const i of [...document.images].filter(shown)) { images++; if (!await load(i.src)) bad.push(`image did not load: ${label(i)} (${i.getAttribute('src')})`); }
  const sheets = {};
  for (const t of [...document.querySelectorAll('.thumb')].filter(shown)) {
    images++;
    const st = getComputedStyle(t), url = (st.backgroundImage.match(/url\("(.*?)"\)/) || [])[1];
    // Tiles whose style sets no picture until hover carry it in data-zb.
    const src = url || t.dataset.zb, img = src && (sheets[src] ||= await load(src));
    if (!img) { bad.push(`image did not load: ${label(t)} (${src})`); continue; }
    if (!url) { bad.push(`image never requested: ${label(t)}`); continue; }
    const k = img.naturalWidth / parseFloat(st.backgroundSize), [x, y] = st.backgroundPosition.split(' ').map(v => -parseFloat(v) * k);
    const w = t.clientWidth * k, h = t.clientHeight * k;
    if (x + w > img.naturalWidth + 2 * k || y + h > img.naturalHeight + 2 * k) { bad.push(`image points outside its sheet: ${label(t)}`); continue; }
    const c = document.createElement('canvas'); c.width = c.height = 24;
    const g = c.getContext('2d'); g.drawImage(img, x, y, w, h, 0, 0, 24, 24);
    const d = g.getImageData(0, 0, 24, 24).data, v = []; for (let i = 0; i < d.length; i += 4) v.push(d[i] + d[i + 1] + d[i + 2]);
    if (Math.max(...v) - Math.min(...v) < 60) bad.push(`image is blank: ${label(t)}`);
  }
  for (const s of [...document.querySelectorAll('svg[aria-label],svg[data-sp],svg[data-ix],svg[data-sx],.fig>svg,.mini>svg')].filter(shown)) {
    charts++; if (!s.querySelector('path,line,rect,circle,polyline')) bad.push(`chart is empty: ${label(s) || s.closest('section')?.querySelector('h2')?.textContent}`);
  }
  for (const r of [...document.querySelectorAll('.rows .row:not(.art)')].filter(shown)) note.push(`no picture for ${r.querySelector('h3').textContent}`);
  const text = document.body.innerText, junk = text.match(/.{0,30}\b(undefined|NaN|Infinity|\[object Object\]|Could not load)\b.{0,30}/g);
  if (junk) bad.push(...junk.map(j => `broken text: ${j}`));
  for (const t of [...document.querySelectorAll('tbody')].filter(shown)) if (!t.rows.length) bad.push('a table has no rows');
  if (document.documentElement.scrollWidth > innerWidth + 1) bad.push(`page is wider than the screen (${document.documentElement.scrollWidth} vs ${innerWidth})`);
  return { bad, note, images, charts, rows: document.querySelectorAll('.rows .row').length, dates: [...new Set(text.match(/Prices through \w+ \d+, \d+/g) || [])] };
}

async function check(target, shots) {
  const [base, server] = /^https:/.test(target) ? [target.replace(/\/?$/, '/')] : await serve(target);
  const browser = await chromium.launch(), report = { target, pages: [], problems: [], notes: [] };
  if (shots) fs.mkdirSync(shots, { recursive: true });
  try {
    await Promise.all([['desktop', { viewport: { width: 1280, height: 900 } }], ['phone', devices['iPhone 13']]].map(async ([screen, opts]) => {
      const { defaultBrowserType, ...o } = opts, page = await (await browser.newContext(o)).newPage();
      let where = 'start';
      const fail = m => { const p = `${where} (${screen}): ${m}`; if (!report.problems.includes(p)) report.problems.push(p); };
      page.on('pageerror', e => fail(`script error: ${e.message}`));
      page.on('response', r => r.status() >= 400 && fail(`${r.status()} for ${r.url().replace(base, '')}`));
      page.on('requestfailed', r => r.failure().errorText !== 'net::ERR_ABORTED' && fail(`request failed: ${r.url().replace(base, '')} ${r.failure().errorText}`));
      await page.goto(base, { waitUntil: 'networkidle' });
      const views = await page.$$eval('#nav a', a => a.map(x => [x.getAttribute('href'), x.textContent]));
      if (views.length !== 12) fail(`expected 12 pages in the menu, found ${views.length}`);
      for (const [hash, name] of views) {
        where = name;
        await page.click(`#nav a[href="${hash}"]`);
        await page.waitForLoadState('networkidle');
        await page.waitForTimeout(300);
        // Scroll through so lazy pictures load as they do for a reader.
        await page.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 700) { scrollTo(0, y); await new Promise(r => setTimeout(r, 40)); } scrollTo(0, 0); });
        await page.waitForLoadState('networkidle');
        // Pictures that arrive late look broken, so cap what a page may download for them.
        const kb = Math.round(await page.evaluate(() => performance.getEntriesByType('resource').filter(e => /\/(thumbs|img)\//.test(e.name)
          && [...document.querySelectorAll('.thumb,img')].some(t => t.getClientRects().length && (t.src === e.name || t.style.backgroundImage.includes(e.name.split('/').slice(-2).join('/')))))
          .reduce((a, e) => a + e.encodedBodySize, 0)) / 1000);
        if (kb > 1500) fail(`pictures are slow to load: ${(kb / 1000).toFixed(1)} MB on this page`);
        const r = await page.evaluate(inspect);
        r.bad.forEach(fail);
        if (!r.images && r.rows) fail('no pictures on the page');
        if (!r.charts) fail('no charts on the page');
        if (screen === 'desktop') report.notes.push(...r.note.map(n => `${name}: ${n}`));
        report.pages.push({ name, screen, images: r.images, imageKB: kb, charts: r.charts, dates: r.dates });
        if (shots) await page.screenshot({ path: path.join(shots, `${screen}-${hash.slice(1)}.png`), fullPage: true });
        const pic = page.locator('.thumb:visible, img[src^="img/"]:visible').first();
        if (await pic.count()) {
          await pic.click();
          const zoomed = await page.evaluate(async () => { const z = document.querySelector('#zmod.on .zpic'); if (!z) return false;
            const u = z.src || (z.style.backgroundImage.match(/url\("(.*?)"\)/) || [])[1]; return new Promise(ok => { const i = new Image(); i.onload = () => ok(true); i.onerror = () => ok(false); i.src = u; }); });
          if (!zoomed) fail('tapping a picture does not open the large version');
          await page.keyboard.press('Escape');
        }
      }
    }));
  } finally { await browser.close(); server?.close(); }
  return report;
}

// Breaks a copy of the site on purpose and makes sure the check notices.
async function selfTest(dir) {
  const assert = require('assert'), tmp = fs.mkdtempSync(path.join(require('os').tmpdir(), 'qa-'));
  try {
    fs.cpSync(dir, tmp, { recursive: true });
    fs.rmSync(path.join(tmp, 'img/pika238.webp'));
    const sheets = fs.readdirSync(path.join(tmp, 'thumbs'));
    for (const s of sheets) fs.writeFileSync(path.join(tmp, 'thumbs', s), 'not an image');
    fs.writeFileSync(path.join(tmp, 'sets.json'), '{"asOf":"2026-01-01","eras":{"SWSH":[{"s":"X","ix":1,"n":1}]}}');
    const p = (await check(tmp)).problems.join('\n');
    assert.match(p, /This week \(desktop\): .*404 for img\/pika238\.webp|start \(desktop\): 404 for img\/pika238\.webp/);
    assert.match(p, /Sword & Shield \(phone\): image did not load/);
    assert.match(p, /Sword & Shield \(desktop\): chart is empty/);
    console.log('self-test passed');
  } finally { fs.rmSync(tmp, { recursive: true }); }
}

const [a, b] = process.argv.slice(2);
if (!a || (a === '--self-test' && !b)) { console.error('usage: node website/visual_qa.js <folder|https address> [screenshots folder]'); process.exit(2); }
(a === '--self-test' ? selfTest(b) : check(a, b).then(r => { console.log(JSON.stringify(r, null, 1)); process.exitCode = r.problems.length ? 1 : 0; }))
  .catch(e => { console.error(e); process.exit(2); });
