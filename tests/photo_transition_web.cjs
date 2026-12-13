// Run with Playwright available on NODE_PATH against an isolated, passwordless test panel.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const isSettings = (response, method) =>
      response.url().endsWith('/api/settings') && response.request().method() === method;
    async function openSettings(reload = false) {
      const [response] = await Promise.all([
        page.waitForResponse(response => isSettings(response, 'GET')),
        reload ? page.reload() : page.goto(process.argv[2]),
      ]);
      await page.locator('[data-tab="settings"]').click();
      assert.equal(response.status(), 200);
      return response.json();
    }
    async function save() {
      const [response] = await Promise.all([
        page.waitForResponse(response => isSettings(response, 'PUT')),
        page.locator('#settings-form button[type=submit]').click(),
      ]);
      assert.equal(response.status(), 200, await response.text());
      return response.json();
    }
    const original = await openSettings();
    const transition = page.locator('#photo_transition');
    assert.equal(await transition.inputValue(), original.photo_transition);
    assert.equal(await transition.isDisabled(), true);
    await page.locator('#saver_mode').selectOption('photos');
    await page.locator('#photo_interval').selectOption('15');
    await page.locator('[name=photo_shuffle]').check();
    assert.equal(await page.getByLabel('Przejście między zdjęciami', {exact: true}).count(), 1);
    assert.deepEqual(await transition.locator('option').allTextContents(), ['Brak', 'Przenikanie']);
    await transition.selectOption('none');
    assert.equal((await save()).photo_transition, 'none');
    await openSettings(true);
    assert.equal(await transition.inputValue(), 'none');
    const duration = page.locator('#photo_transition_seconds');
    assert.equal(await duration.inputValue(), '0.6');
    assert.equal(await duration.isDisabled(), true);
    assert.equal(await page.getByLabel('Czas przenikania (s)', {exact: true}).count(), 1);
    await page.locator('#panel [data-language=en]').click();
    assert.equal(await page.getByLabel('Photo transition', {exact: true}).count(), 1);
    assert.equal(await page.getByLabel('Crossfade duration (s)', {exact: true}).count(), 1);
    assert.deepEqual(await transition.locator('option').allTextContents(), ['None', 'Crossfade']);
    await transition.selectOption('crossfade');
    for (const invalid of ['', '0.09', '5.01']) {
      await duration.fill(invalid);
      assert.equal(await duration.evaluate(input => input.checkValidity()), false);
    }
    await duration.fill('');
    await duration.pressSequentially('1.25');
    const saved = await save();
    assert.equal(saved.photo_transition, 'crossfade');
    assert.equal(saved.photo_transition_seconds, 1.25);
    const reloaded = await openSettings(true);
    assert.equal(await transition.inputValue(), 'crossfade');
    assert.equal(await duration.inputValue(), '1.25');
    assert.equal(reloaded.photo_interval, 15);
    assert.equal(reloaded.photo_shuffle, true);
    await duration.fill('5.01');
    await transition.selectOption('none');
    assert.equal((await save()).photo_transition_seconds, 1.25);
    await openSettings(true);
    assert.equal(await duration.inputValue(), '1.25');
    assert.deepEqual(errors, []);
    console.log('PASS: Polish/English transition controls, settings PUT/GET, both modes and duration after reload, duration input validation, and existing photo settings.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
