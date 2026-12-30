// The page in a real Chrome. Prints PASS/FAIL lines for run.py.
const { chromium } = require('playwright')
let axe = null
try { axe = require('@axe-core/playwright').default } catch {}

const check = (name, good, detail = '') => console.log(`${good ? 'PASS' : 'FAIL'}  in the browser: ${name}${good ? '' : ` :: ${JSON.stringify(detail)}`}`)

;(async () => {
  const browser = await chromium.launch()
  const context = await browser.newContext({ viewport: { width: 1200, height: 860 }, acceptDownloads: true, colorScheme: 'light' })
  const page = await context.newPage()
  page.setDefaultTimeout(20000)
  const problems = []
  page.on('console', (message) => message.type() === 'error' && !/400 \(Bad/.test(message.text()) && problems.push(message.text()))
  page.on('pageerror', (error) => problems.push(String(error)))
  const outside = []
  page.on('request', (request) => !/^(http:\/\/localhost|data:|blob:)/.test(request.url()) && outside.push(request.url()))
  const shot = (name) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })
  // A microphone that hears what the test says.
  await page.addInitScript(() => {
    window.webkitSpeechRecognition = window.SpeechRecognition = class {
      start() {
        window.spokenIn = this.lang
        setTimeout(() => {
          if (window.hears.error) this.onerror({ error: window.hears.error })
          else this.onresult({ results: [[{ transcript: window.hears }]] })
          this.onend()
        }, 50)
      }
      stop() {}
    }
    window.said = []
    window.speechSynthesis.speak = (utterance) => window.said.push([utterance.text, utterance.lang])
  })

  await page.goto(process.env.PAGE)
  await page.getByText('localhost:8081').waitFor()
  check('the key leaves the address bar', !page.url().includes('key'), page.url())
  await shot('1-start')

  await page.getByRole('button', { name: 'Find a patron' }).click()
  await page.getByLabel('Name or card number').fill('KACCARD4')
  await page.getByRole('button', { name: 'Show', exact: true }).click()
  await page.getByRole('cell', { name: 'Test 4 KAC Khan', exact: true }).waitFor()
  await page.getByRole('button', { name: 'Loans: Test 4 KAC Khan' }).click()
  await page.getByText('Nothing found.').waitFor()
  check('find a patron, then the loans with one click', true)

  await page.getByRole('button', { name: 'Find a book' }).click()
  await page.getByLabel('Title, author or ISBN').fill('kac test')
  await page.keyboard.press('Enter')
  await page.getByRole('button', { name: 'Place hold: KAC test book' }).click()
  await page.getByLabel('Patron (name or card number)').fill('khan kac')
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByText('Several patrons fit.').waitFor()
  check('place a hold: two patrons fit, so it asks', (await page.locator('.card').count()) === 0)
  await page.getByLabel('Patron (name or card number)').fill('KACCARD4')
  await page.getByRole('button', { name: 'Continue' }).click()
  const card = page.locator('.card')
  await card.waitFor()
  check('place a hold: the card shows the details', /KAC Khan[\s\S]*KAC test book[\s\S]*Client Test Library/.test(await card.innerText()), await card.innerText())
  const seen = await page.evaluate(() => {
    const button = document.querySelector('.card button').getBoundingClientRect()
    return document.elementFromPoint(button.x + button.width / 2, button.y + button.height / 2)?.textContent
  })
  check('place a hold: the Confirm button is in view without scrolling', seen === 'Confirm', seen)
  await shot('2-card')
  if (axe) {
    for (const scheme of ['light', 'dark']) {
      await page.emulateMedia({ colorScheme: scheme })
      const { violations } = await new axe({ page }).analyze()
      check(`no accessibility problem found by axe, ${scheme}`, violations.length === 0, violations.map((v) => [v.id, v.nodes[0].html.slice(0, 120)]))
    }
    await page.emulateMedia({ colorScheme: 'light' })
  }
  await card.getByRole('button', { name: 'Confirm' }).click()
  await page.getByText('The hold is placed.').waitFor()
  check('place a hold: Confirm', true)

  await page.evaluate(() => (window.hears = 'intermediate perl'))
  await page.getByLabel('Language I speak').selectOption('en-GB')
  await page.getByRole('button', { name: 'Speak', exact: true }).click()
  await page.getByRole('heading', { name: 'Before you use the microphone' }).waitFor()
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  check('voice: says where the sound goes, and Cancel does not listen', (await page.evaluate(() => window.spokenIn)) === undefined)
  await page.getByRole('button', { name: 'Speak', exact: true }).click()
  await page.getByRole('button', { name: 'Use the microphone' }).click()
  await page.getByRole('cell', { name: 'Intermediate Perl', exact: true }).waitFor()
  check('voice: a spoken question is answered, in the chosen language', (await page.evaluate(() => window.spokenIn)) === 'en-GB')
  await page.evaluate(() => (window.hears = { error: 'not-allowed' }))
  await page.getByRole('button', { name: 'Speak', exact: true }).click()
  await page.getByText('The browser may not use the microphone.').waitFor()
  check('voice: a blocked microphone is explained', true)

  const download = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Save for Excel' }).last().click()
  const text = require('fs').readFileSync(await (await download).path(), 'utf8')
  check('save for Excel', text.startsWith('\ufeff"Record","Title"') && text.includes('"Intermediate Perl"'), text.slice(0, 200))

  await page.getByRole('button', { name: 'Diary' }).click()
  await page.getByText('Place a hold, done').first().waitFor()
  await page.getByRole('button', { name: 'Close' }).click()
  check('the diary shows the change', true)

  await page.setViewportSize({ width: 360, height: 700 })
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
  check('nothing sticks out on a phone screen', wide <= 0, wide)
  await shot('3-phone')
  check('no error in the browser, no request to another site', problems.length + outside.length === 0, [problems, outside])
  await browser.close()
})().catch((error) => { console.error(error); process.exit(1) })
