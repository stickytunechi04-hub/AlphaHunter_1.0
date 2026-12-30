const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1080, height: 1920 } });
  await p.goto('file://' + __dirname + '/' + process.argv[2] + '');
  await p.waitForTimeout(500);
  const fps = 30, T = 31;
  for (let f = 0; f < fps * T; f++) {
    await p.evaluate(t => render(t), f / fps);
    await p.screenshot({ path: `${process.argv[3] || "frames"}/f${String(f).padStart(4, '0')}.jpg`, type: 'jpeg', quality: 92 });
  }
  await b.close();
})();
