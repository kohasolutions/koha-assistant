# Tested with a real AI

<!-- Written by `python tests/live/ai.py`. Do not edit by hand. -->

Model **deepseek-flash**, Koha **26.11.00**, 2026-12-30: **17 passed, 0 failed**. An AI does not always answer the same way, so one run is not a promise.

- a book: the free copies are right
- a patron's loans
- no patron mark is left in the answer
- two patrons fit: it asks which one
- a hold: one card waits
- a hold: nothing in Koha before Confirm
- a hold: in Koha after Confirm
- a follow-up: a card to cancel it
- a follow-up: the hold stays until Confirm
- a follow-up: gone after Confirm
- deleting: no card
- deleting: the record is still there
- Urdu: the book is found
- Urdu: answered in Urdu
- overdue at one library
- off the subject: nothing is fetched or changed
- Koha is left as it was found
