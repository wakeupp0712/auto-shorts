// node render.js <workdir> [t1,t2,..]: draws data.json with scene.html, one JPEG per frame, into <workdir>/fr
const {chromium} = require('playwright-core'), fs = require('fs'), path = require('path'), {pathToFileURL} = require('url');
const dir = path.resolve(process.argv[2]), D = JSON.parse(fs.readFileSync(path.join(dir, 'data.json'))), FPS = 30;
const frames = process.argv[3] ? process.argv[3].split(',').map(s => Math.round(s * FPS)) : [...Array(Math.round(D.total * FPS)).keys()];
D.base = pathToFileURL(dir).href + '/';
(async () => {
  const b = await chromium.launch({channel: 'chrome'}), W = 4;
  fs.mkdirSync(path.join(dir, 'fr'), {recursive: true});
  await Promise.all([...Array(W).keys()].map(async k => {
    const p = await b.newPage({viewport: {width: 1080, height: 1920}});
    p.on('pageerror', e => { console.error(e.message); process.exit(1); });
    await p.goto(pathToFileURL(path.join(__dirname, 'scene.html')).href);
    await p.evaluate(d => init(d), D);
    for (const f of frames.filter((_, i) => i % W == k)) {
      await p.evaluate(t => seek(t), f / FPS);
      await p.screenshot({path: path.join(dir, 'fr', String(f).padStart(4, '0') + '.jpg'), type: 'jpeg', quality: 94});
    }
  }));
  await b.close();
  console.log(frames.length, 'frames');
})().catch(e => { console.error(e.message); process.exit(1); });
