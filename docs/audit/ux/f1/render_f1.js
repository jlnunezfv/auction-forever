// Render the F1 mockups to PNG: node render_f1.js (needs Playwright).
const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1400, height: 900 }, deviceScaleFactor: 2 });
  await p.goto('file://' + path.join(__dirname, 'f1_sell_mockups.html'));
  const shots = { s0: 'f1_00_today', s1: 'f1_01_layouts', s2: 'f1_02_commodity', s3: 'f1_03_gear', s4: 'f1_04_wait',
                  s5: 'f1_05_states', s6: 'f1_06_test_panel', s7: 'f1_07_conventions', s8: 'f1_08_clicks' };
  for (const [id, n] of Object.entries(shots)) await p.locator('#' + id).screenshot({ path: path.join(__dirname, n + '.png') });
  await b.close();
})();
