// npm install playwright; npx playwright install chromium
// Override PLAYWRIGHT_MODULE only when using an existing local installation.
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({viewport: {width: 658, height: 960}});
    await page.goto(pathToFileURL(path.join(__dirname, 'InternIQ_Project_Report_3_Pages.html')).href);
    await page.emulateMedia({media: 'print'});
    await page.pdf({path: path.join(__dirname, 'InternIQ_Project_Report_3_Pages.pdf'),
      format: 'A4', preferCSSPageSize: true, printBackground: true,
      displayHeaderFooter: true, headerTemplate: '<div></div>',
      footerTemplate: '<div style="font:9px Times New Roman;width:100%;margin:0 68px;display:flex;justify-content:space-between"><span>InternIQ — Team HumanBot</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>'});
    console.log(await page.locator('.page').evaluateAll(nodes => nodes.map(n => Math.round(n.getBoundingClientRect().height))));
  } finally { await browser.close(); }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
