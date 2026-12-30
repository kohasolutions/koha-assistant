'use strict'

const $ = (id) => document.getElementById(id)
const talkId = crypto.randomUUID()

// The key comes in the address after #, stays in this tab and leaves the address, so that it is not in the history.
const start = new URLSearchParams(location.hash.slice(1))
if (start.get('key')) {
  sessionStorage.setItem('key', start.get('key'))
  history.replaceState(null, '', '/')
}

async function call(path, body = {}) {
  let response
  try {
    response = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Key': sessionStorage.getItem('key') ?? '' },
      body: JSON.stringify(body),
    })
  } catch {
    throw { error: 'The assistant is not running any more.', fix: 'Start koha-assistant again.' }
  }
  const answer = await response.json()
  if (!response.ok) throw answer
  return answer
}

function make(tag, props = {}, ...children) {
  const element = Object.assign(document.createElement(tag), props)
  element.append(...children)
  return element
}

// The conversation -------------------------------------------------------------------------------------------------

function add(element) {
  $('empty').hidden = true
  $('talk').append(element)
  const tall = element.offsetHeight > document.querySelector('main').clientHeight
  element.scrollIntoView({ block: tall ? 'start' : 'end' })
  return element
}

function showError(problem) {
  const known = problem && typeof problem.error === 'string'
  if (!known) console.error(problem)
  const error = make('p', { className: 'error' }, known ? problem.error : 'Something went wrong on this page.')
  if (known && problem.fix) error.append(' ', make('span', {}, problem.fix))
  error.setAttribute('role', 'alert')
  add(error)
}

/** Runs one request with a sign that it is running; the page takes one at a time. */
let working = false
async function work(request, show) {
  if (working) return false
  working = true
  document.body.setAttribute('aria-busy', 'true')
  const busy = add(make('p', { className: 'busy' }, 'Looking in Koha…'))
  try {
    const answer = await request()
    busy.remove()
    show(answer)
    return true
  } catch (problem) {
    busy.remove()
    showError(problem)
    return false
  } finally {
    working = false
    document.body.removeAttribute('aria-busy')
  }
}

function ask(text) {
  return work(
    () => {
      $('talk').insertBefore(make('p', { className: 'question', dir: 'auto' }, text), $('talk').lastElementChild)
      return call('/api/ask', { text, talk: talkId })
    },
    ({ answer, shown }) => {
      shown.forEach(showResult)
      if (answer) {
        add(make('p', { className: 'answer', dir: 'auto' }, answer))
        speak(answer)
      }
    },
  )
}

const run = (tool, args) => work(() => call('/api/run', { tool, arguments: args }), showResult)
const showResult = (result) => add(result.card ? card(result.card) : sheet(result.table))

// Tables -----------------------------------------------------------------------------------------------------------

const day = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })

function plain(value) {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string' && /^\d{4}-\d\d-\d\d(T|$)/.test(value)) {
    // A day without a time is the same day everywhere; a moment is shown on this computer's clock.
    const date = new Date(value.length === 10 ? `${value}T00:00` : value)
    return Number.isNaN(date.getTime()) ? value : day.format(date)
  }
  return String(value)
}

/** The next steps that make sense for a row. */
function steps(row) {
  if (row.hold_id) return [['Cancel hold', () => run('cancel_hold', { hold_id: row.hold_id })]]
  if (row.checkout_id) return [['Renew', () => run('renew_loan', { checkout_id: row.checkout_id })]]
  if (row.patron_id && row.expires !== undefined) {
    return [
      ['Loans', () => run('patron_loans', { patron_id: row.patron_id })],
      ['Holds', () => run('patron_holds', { patron_id: row.patron_id })],
      ['Fines', () => run('patron_fines', { patron_id: row.patron_id })],
    ]
  }
  if (row.biblio_id) return [['Place hold', () => openTask('place_hold', { biblio_id: row.biblio_id })]]
  return []
}

function sheet({ title, columns, rows, note }) {
  const head = make('div', {}, make('h2', { dir: 'auto' }, title))
  const box = make('div', { className: 'sheet' }, head)
  if (rows.length) {
    const save = make('button', { type: 'button' }, 'Save for Excel')
    save.addEventListener('click', () => saveCsv(title, columns, rows))
    head.append(save)
    const keys = Object.keys(columns)
    const withSteps = steps(rows[0]).length > 0
    const top = make('tr', {}, ...keys.map((key) => make('th', { scope: 'col' }, columns[key])))
    if (withSteps) top.append(make('th', { scope: 'col' }, 'Next'))
    const lines = rows.map((row) => {
      const line = make('tr', {}, ...keys.map((key) => make('td', { dir: 'auto' }, plain(row[key]))))
      if (withSteps) {
        const buttons = steps(row).map(([label, go]) => {
          const button = make('button', { type: 'button' }, label)
          button.setAttribute('aria-label', `${label}: ${plain(row.title ?? row.patron)}`)
          button.addEventListener('click', go)
          return button
        })
        line.append(make('td', {}, ...buttons))
      }
      return line
    })
    const scroll = make('div', { className: 'scroll', tabIndex: 0 }, make('table', {}, make('thead', {}, top), make('tbody', {}, ...lines)))
    scroll.setAttribute('role', 'group')
    scroll.setAttribute('aria-label', title)
    box.append(scroll)
  }
  const count = rows.length === 0 ? 'Nothing found.' : rows.length === 1 ? '1 row.' : `${rows.length} rows.`
  box.append(make('p', { className: 'note' }, note && rows.length ? `${count} ${note}` : note || count))
  return box
}

function saveCsv(title, columns, rows) {
  const cell = (value) => {
    let text = plain(value)
    // A spreadsheet runs a text that starts like a formula; a title or a name must stay a text.
    if (typeof value === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`
    return `"${text.replaceAll('"', '""')}"`
  }
  const keys = Object.keys(columns)
  const lines = [keys.map((key) => cell(columns[key])), ...rows.map((row) => keys.map((key) => cell(row[key])))]
  const file = new Blob(['\ufeff', lines.map((line) => line.join(',')).join('\r\n')], { type: 'text/csv' })
  const link = make('a', { href: URL.createObjectURL(file), download: `${title.replace(/[^\p{L}\p{N}]+/gu, '-')}.csv` })
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
}

// Changes ----------------------------------------------------------------------------------------------------------

function card({ id, title, details }) {
  const box = make('div', { className: 'card' }, make('h2', {}, `${title}?`))
  box.setAttribute('role', 'group')
  box.setAttribute('aria-label', title)
  const list = make('dl')
  for (const [name, value] of details) list.append(make('dt', {}, name), make('dd', { dir: 'auto' }, value))
  const yes = make('button', { type: 'button', className: 'main' }, 'Confirm')
  const no = make('button', { type: 'button' }, 'Do not change')
  const buttons = make('div', {}, yes, no)
  const finish = async (path) => {
    yes.disabled = no.disabled = true
    try {
      const { done } = await call(path, { id })
      buttons.replaceWith(make('p', { role: 'status' }, done ?? 'Nothing was changed.'))
    } catch (problem) {
      buttons.replaceWith(make('p', { role: 'status' }, 'Not done.'))
      showError(problem)
    }
  }
  yes.addEventListener('click', () => finish('/api/confirm'))
  no.addEventListener('click', () => finish('/api/refuse'))
  box.append(list, buttons)
  return box
}

// The buttons ------------------------------------------------------------------------------------------------------

const TASKS = [
  { label: 'Find a book', tool: 'find_books', fields: [['text', 'Title, author or ISBN', 'text', true]] },
  { label: 'Find a patron', tool: 'find_patron', fields: [['text', 'Name or card number', 'text', true]] },
  {
    label: 'Overdue',
    tool: 'overdue_loans',
    fields: [
      ['library', 'Library (empty: all)', 'library'],
      ['days', 'Days late, at least', 'number', true, 1],
    ],
  },
  { label: 'New items', tool: 'new_items', fields: [['days', 'Added in the last days', 'number', true, 30]] },
  {
    label: 'Place a hold',
    tool: 'place_hold',
    button: 'Continue',
    fields: [
      ['biblio_id', 'Record number', 'number', true],
      ['patron_id', 'Patron (name or card number)', 'patron', true],
      ['library', 'Pick up at (empty: patron’s library)', 'library'],
    ],
  },
]

function closeTask() {
  $('task-form').hidden = true
  for (const button of $('tasks').children) button.setAttribute('aria-expanded', 'false')
}

function openTask(tool, values = {}) {
  const task = TASKS.find((one) => one.tool === tool)
  const form = $('task-form')
  closeTask()
  form.replaceChildren(
    ...task.fields.map(([name, label, kind, required = false, value = '']) => {
      const input = make('input', { name, required, value: values[name] ?? value, autocomplete: 'off', dir: 'auto' })
      if (kind === 'number') Object.assign(input, { type: 'number', min: 1 })
      return make('label', {}, label, input)
    }),
    make('button', { className: 'main' }, task.button ?? 'Show'),
  )
  form.dataset.tool = tool
  form.hidden = false
  $(`task-${tool}`).setAttribute('aria-expanded', 'true')
  const first = [...form.elements].find((input) => !input.value) ?? form.elements[0]
  first.focus()
  form.scrollIntoView({ block: 'nearest' })
}

$('task-form').addEventListener('submit', async (event) => {
  event.preventDefault()
  const form = event.currentTarget
  const task = TASKS.find((one) => one.tool === form.dataset.tool)
  const args = {}
  for (const [name, , kind] of task.fields) {
    const text = form.elements[name].value.trim()
    if (text) args[name] = kind === 'number' ? Number(text) : text
  }
  if (task.tool !== 'place_hold') return void run(task.tool, args)
  // Staff know a name or a card, not Koha's number for the patron.
  let found
  await work(() => call('/api/run', { tool: 'find_patron', arguments: { text: args.patron_id } }), (result) => (found = result.table))
  if (!found) return
  if (found.rows.length === 1) {
    if (await run('place_hold', { ...args, patron_id: found.rows[0].patron_id })) closeTask()
    return
  }
  showResult({ table: found })
  showError(
    found.rows.length
      ? { error: 'Several patrons fit.', fix: 'Enter the card number of the right one.' }
      : { error: 'No patron fits.', fix: 'Check the name or the card number.' },
  )
})

// Voice ------------------------------------------------------------------------------------------------------------

const LANGUAGES = {
  'en-US': 'English (US)', 'en-GB': 'English (UK)', 'ur-PK': 'اردو', 'ar-SA': 'العربية', 'hi-IN': 'हिन्दी', 'fr-FR': 'Français',
  'es-ES': 'Español', 'pt-BR': 'Português', 'de-DE': 'Deutsch', 'tr-TR': 'Türkçe', 'id-ID': 'Bahasa Indonesia', 'bn-BD': 'বাংলা',
}
const Recognition = window.SpeechRecognition ?? window.webkitSpeechRecognition
let listening = null

function setListening(recognition) {
  listening = recognition
  $('mic').setAttribute('aria-pressed', String(Boolean(recognition)))
  $('mic-text').textContent = recognition ? 'Stop' : 'Speak'
}

const VOICE_PROBLEMS = {
  'not-allowed': ['The browser may not use the microphone.', 'Allow it with the icon beside the address of this page.'],
  'service-not-allowed': ['This browser does not offer speech recognition here.', 'Use Chrome, Edge or Safari, or type.'],
  'audio-capture': ['No microphone was found.', 'Connect one, or type.'],
  'network': ['The speech service cannot be reached.', 'Type the question instead.'],
  'language-not-supported': ['The browser cannot understand this language.', 'Choose another one, or type.'],
}

function listen() {
  speechSynthesis?.cancel()
  const recognition = new Recognition()
  Object.assign(recognition, { lang: $('language').value, interimResults: true, maxAlternatives: 1 })
  let heard = ''
  let problem = null
  recognition.onresult = (event) => {
    heard = [...event.results].map((result) => result[0].transcript).join(' ').trim()
    $('heard').textContent = heard
  }
  recognition.onerror = (event) => {
    if (event.error === 'aborted') heard = ''
    else if (event.error !== 'no-speech') problem = VOICE_PROBLEMS[event.error] ?? [`Speech did not work (${event.error}).`, 'Type the question instead.']
  }
  recognition.onend = async () => {
    setListening(null)
    $('heard').textContent = ''
    if (problem) return showError({ error: problem[0], fix: problem[1] })
    if (!heard) return void ($('heard').textContent = 'Nothing was heard. Press Speak and try again.')
    // While another question runs, or when it failed, the words stay in the box.
    $('text').value = heard
    if (await ask(heard)) $('text').value = ''
  }
  recognition.start()
  setListening(recognition)
  $('heard').textContent = 'Listening…'
}

$('mic').addEventListener('click', () => {
  if (listening) return listening.stop()
  if (!Recognition) return showError({ error: 'This browser has no speech recognition.', fix: 'Use Chrome, Edge or Safari, or type.' })
  if (localStorage.getItem('voice') === 'yes') return listen()
  $('voice-note').returnValue = ''
  $('voice-note').showModal()
})
$('voice-note').addEventListener('close', () => {
  if ($('voice-note').returnValue !== 'yes') return
  localStorage.setItem('voice', 'yes')
  listen()
})

/** Reads in the language of the answer's letters; the chosen language otherwise. */
function speak(text) {
  if (!$('aloud').checked || !window.speechSynthesis) return
  const chosen = $('language').value
  const urdu = /[ٹڈڑںےھہگچپ]/.test(text)
  const lang = /\p{Script=Arabic}/u.test(text) ? (urdu ? 'ur-PK' : 'ar-SA')
    : /\p{Script=Devanagari}/u.test(text) ? 'hi-IN'
    : /\p{Script=Bengali}/u.test(text) ? 'bn-BD'
    : /^(ur|ar|hi|bn)/.test(chosen) ? 'en-US' : chosen
  speechSynthesis.cancel()
  speechSynthesis.speak(Object.assign(new SpeechSynthesisUtterance(text), { lang }))
}

// Start ------------------------------------------------------------------------------------------------------------

$('ask').addEventListener('submit', async (event) => {
  event.preventDefault()
  const text = $('text').value.trim()
  if (text && (await ask(text)) && $('text').value.trim() === text) $('text').value = ''
})

$('diary-open').addEventListener('click', async () => {
  try {
    const { entries } = await call('/api/diary')
    $('diary-list').replaceChildren(
      ...entries.map((entry) => {
        const time = make('time', { dateTime: entry.time }, new Date(entry.time).toLocaleString())
        const what = entry.kind === 'change'
          ? `${entry.title}, ${entry.result}: ${Object.values(entry.details ?? {}).join(', ')}`
          : `“${entry.text}”`
        return make('li', { dir: 'auto' }, time, what)
      }),
    )
    if (!entries.length) $('diary-list').append(make('li', {}, 'Nothing yet.'))
    $('diary').showModal()
  } catch (problem) {
    showError(problem)
  }
})

for (const [code, name] of Object.entries(LANGUAGES)) $('language').append(make('option', { value: code }, name))
const saved = localStorage.getItem('language') ?? Object.keys(LANGUAGES).find((code) => code.slice(0, 2) === navigator.language.slice(0, 2))
if (saved in LANGUAGES) $('language').value = saved
$('language').addEventListener('change', () => localStorage.setItem('language', $('language').value))
$('aloud').checked = localStorage.getItem('aloud') === 'yes'
$('aloud').addEventListener('change', () => {
  localStorage.setItem('aloud', $('aloud').checked ? 'yes' : 'no')
  if (!$('aloud').checked) window.speechSynthesis?.cancel()
})

for (const { label, tool } of TASKS) {
  const button = make('button', { type: 'button', id: `task-${tool}` }, label)
  button.setAttribute('aria-expanded', 'false')
  button.setAttribute('aria-controls', 'task-form')
  button.addEventListener('click', () => (button.getAttribute('aria-expanded') === 'true' ? closeTask() : openTask(tool)))
  $('tasks').append(button)
}

call('/api/start').then(async (about) => {
  $('where').textContent = about.koha.replace(/^https?:\/\//, '')
  $('privacy').textContent =
    about.ai === 'off' ? 'No AI: questions search the catalogue.'
    : about.local ? `AI on this computer: ${about.model}`
    : about.names ? `AI: ${about.model}. It sees patrons’ names.`
    : `AI: ${about.model}. It sees numbers instead of patrons’ names from Koha, but it does get what you type or say.`
  if (start.get('card')) showResult({ card: await call('/api/card', { id: start.get('card') }) })
}).catch(showError)
