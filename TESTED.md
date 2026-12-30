# Tested

<!-- Written by `python tests/live/run.py`. Do not edit by hand. -->

The package was built, installed in an empty Python environment, and used with a real Koha and a real browser. The test
made its own patrons, record and items, and removed them. The microphone is simulated: a browser's speech recognition
needs a person. No AI is set up in these checks: the unit tests use a scripted one, and
[AI-TESTED.md](AI-TESTED.md) has the checks with a real one.

| | |
|---|---|
| koha-assistant | 1.0.0 |
| Koha | **26.11.00** (koha-testing-docker) |
| Python | 3.12.3 on Linux |
| Run at | 2026-12-30T03:58:31Z |
| Result | **38 passed, 0 failed** |

- find a book: 3 copies, 3 free
- find a book: words from the title and the author
- find a book: by ISBN with dashes
- find a patron: words in any order
- find a patron: by card number
- find a book: a lent copy is not free
- a patron's loans
- renew a loan: after Confirm
- place a hold: the card names patron, book and library
- place a hold: nothing in Koha before Confirm
- place a hold: it is in Koha after Confirm
- place a hold: a second Confirm does nothing
- a patron's holds
- cancel a hold: refused, so it stays
- cancel a hold: gone after Confirm
- a patron's fines
- overdue loans: oldest first, all late
- overdue loans: one library, by its name
- new items
- a library that does not exist
- the diary has every change and its result
- in the browser: the key leaves the address bar
- in the browser: find a patron, then the loans with one click
- in the browser: place a hold: two patrons fit, so it asks
- in the browser: place a hold: the card shows the details
- in the browser: place a hold: the Confirm button is in view without scrolling
- in the browser: no accessibility problem found by axe, light
- in the browser: no accessibility problem found by axe, dark
- in the browser: place a hold: Confirm
- in the browser: voice: says where the sound goes, and Cancel does not listen
- in the browser: voice: a spoken question is answered, in the chosen language
- in the browser: voice: a blocked microphone is explained
- in the browser: save for Excel
- in the browser: the diary shows the change
- in the browser: nothing sticks out on a phone screen
- in the browser: no error in the browser, no request to another site
- in the browser: the whole script ran
- Koha is left as it was found: every table has the same number of rows
