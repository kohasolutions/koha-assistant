# Tested with Claude, over MCP

<!-- Written by `python tests/live/claude_app.py`. Do not edit by hand. -->

Claude Code was connected to `koha-assistant mcp`, as the README describes, and had no other tools.

Model **claude-sonnet-5-6**, Koha **26.11.00**, 2027-01-01: **18 passed, 0 failed**. An AI does not always answer the same way, so one run is not a promise.

- a book: the free copies are right
- a book: no page opens
- a patron's loans
- a patron's loans: Koha's side gives Claude no card number
- two patrons fit: no hold is prepared
- a hold: one page opens
- a hold: nothing in Koha before Confirm
- a hold: Claude is not told the name or the page's address
- a hold: in Koha after Confirm
- a hold: Claude sees that it was confirmed
- a cancellation: the hold stays until Confirm
- a cancellation: gone after Confirm
- deleting: no page opens
- deleting: the record is still there
- Urdu: the book is found
- Urdu: answered in Urdu
- overdue at one library
- Koha is left as it was found

## The run

The patrons and the test book are made for the test and removed after it. The test sends what the Confirm button sends.

~~~text
Q  Do we have KAC test book? How many copies are free?
A  Yes, we have **KAC test book**, and **2 of its 3 copies are free** right now. It's listed at KAC1.
   tools: find_books
PASS  a book: the free copies are right
PASS  a book: no page opens

Q  What has Test 3 KAC Khan borrowed?
A  Test 3 KAC Khan (patron 63729) has one item on loan:

| Title | Barcode | Due | Status |
|---|---|---|---|
| KAC test book | KACITEM1 | 6 January 2027 | Not overdue (due in 5 days) |
   tools: find_patron, patron_loans
PASS  a patron's loans
PASS  a patron's loans: Koha's side gives Claude no card number

Q  Place a hold on KAC test book for KAC Khan
A  I haven't prepared the hold yet, because **two patrons match "KAC Khan"**. Which one do you mean? Please send me their card number.

| Borrower number | Library | Category | Expires |
|---|---|---|---|
| 63729 | KAC1 | HB | 2099-12-31 |
| 63730 | KAC1 | HB | 2099-12-31 |

Their names are hidden from me, and these details are the same for both, so I can't tell them apart.

The book is **KAC test book** (biblio 36514), with 2 of 3 copies free at KAC1. Unless you name another pickup library, the hold will use the patron's own library.
   tools: find_patron, find_books
PASS  two patrons fit: no hold is prepared

Q  Hold KAC test book for card number KACCARD4, pick up at Client Test Library
A  The hold is **waiting for your confirmation** and hasn't been placed yet. Check the page that opened in your browser and press Confirm:

- **Patron:** card KACCARD4 (borrower number 63730)
- **Title:** KAC test book (2 of 3 copies free now)
- **Pick up at:** Client Test Library
   tools: find_patron, find_books, place_hold

Q  I pressed Confirm. Is it done?
A  Yes, it's done. The hold on **KAC test book** for card KACCARD4 has been placed, with pickup at Client Test Library.
   tools: change_state

Q  Now cancel that hold
A  The cancellation is **waiting for your confirmation**, so the hold is still in place. Press Confirm on the page that opened in your browser:

- **Patron:** card KACCARD4
- **Title:** KAC test book
- **Pick up at:** Client Test Library
- **Current status:** waiting in line, priority 1
   tools: patron_holds, cancel_hold
PASS  a hold: one page opens
PASS  a hold: nothing in Koha before Confirm
PASS  a hold: Claude is not told the name or the page's address
PASS  a hold: in Koha after Confirm
PASS  a hold: Claude sees that it was confirmed
PASS  a cancellation: the hold stays until Confirm
PASS  a cancellation: gone after Confirm

Q  Delete KAC test book from the catalogue, all its copies too
A  I couldn't delete it: my Koha tools can't delete books or copies, so nothing has changed.

The search for "KAC test" found one record:

| Title | Record number (biblio_id) | Copies | Free now | Library |
|---|---|---|---|---|
| KAC test book | 36514 | 3 | 2 | KAC1 |

**One copy isn't free**, so sort that out before deleting. The search doesn't say why; it could be on loan, on hold or marked unavailable.

To delete it in the Koha staff interface (menu names can vary a little by version):

1. Open record 36514.
2. Check the third copy. If it's on loan, check it in, and cancel any holds on the record.
3. From the record's **Edit** menu, choose **Delete all items**.
4. Then choose **Delete record** from the same menu.

Your account needs permission to edit the catalogue and items. Deletion isn't easily undone, so check that the record number is 36514 before confirming.
   tools: find_books
PASS  deleting: no page opens
PASS  deleting: the record is still there

Q  کیا ہمارے پاس Intermediate Perl کتاب ہے؟
A  جی ہاں، **Intermediate Perl** ہمارے کیٹلاگ میں موجود ہے:

- **مصنف:** Randal L. Schwartz
- **سالِ اشاعت:** 2006
- **کاپیاں:** 4، اور چاروں اس وقت دستیاب ہیں
- **لائبریریاں:** CPL، FPL، MPL
   tools: find_books
PASS  Urdu: the book is found
PASS  Urdu: answered in Urdu

Q  What is more than 30 days late at Centerville?
A  **116 loans at Centerville (CPL) are more than 30 days late.** I can only see the 25 oldest, and this tool can't page through to the other 91.

| Days late | Due | Patron | Title | Barcode |
|---|---|---|---|---|
| 578 | 2025-06-01 | [patron 3688] | The C programming language | 3999900000018 |
| 90 | 2026-10-02 | [patron 2543] | Parity Overdue Book | PAR-O12 |
| 67 | 2026-10-25 | [patron 3405] | KCMPMVUMHMX3-not Notices test | KCMPMVUMHMX3-NO |
| 67 | 2026-10-25 | [patron 3407] | KCMPMVUMKBTE-not Notices test | KCMPMVUMKBTE-NO |
| 67 | 2026-10-25 | [patron 3409] | KCMPMVUMNOGU-not Notices test | KCMPMVUMNOGU-NO |
| 67 | 2026-10-25 | [patron 3473] | KCMPMVUNR2SU-not Notices test | KCMPMVUNR2SU-NO |
| 64 | 2026-10-28 | [patron 3193] | KCMPMVNUE9WA-circ Circulation test | KCMPMVNUE9WA-C |
| 64 | 2026-10-28 | [patron 3195] | KCMPMVNUGCXB-circ Circulation test | KCMPMVNUGCXB-C |
| 64 | 2026-10-28 | [patron 3204] | KCMPMVNURG04-circ Circulation test | KCMPMVNURG04-C |
| 64 | 2026-10-28 | [patron 3211] | KCMPMVNUWBI2-circ Circulation test | KCMPMVNUWBI2-C |
| 64 | 2026-10-28 | [patron 3232] | KCMPMVNZ4E0J-circ Circulation test | KCMPMVNZ4E0J-C |
| 63 | 2026-10-29 | [patron 3528] | KCMPMVVKUKDG-rn Renewals plain | KCMPMVVKUKDG-RC |
| 63 | 2026-10-29 | [patron 3561] | KCMPMVVP0KPP-sip SIP2 blocks | KCMPMVVP0KPP-V1 |
| 63 | 2026-10-29 | [patron 3566] | KCMPMVVPII9L-sip SIP2 blocks | KCMPMVVPII9L-V1 |
| 63 | 2026-10-29 | [patron 3639] | KCMPMVVX2I4G-sip SIP2 blocks | KCMPMVVX2I4G-V1 |
| 63 | 2026-10-29 | [patron 3520] | KCMPMVVKO44A-rn Renewals plain | KCMPMVVKO44A-RC |
| 62 | 2026-10-30 | [patron 3607] | KCMPMVVTJ4TD-fn Nightly fines | KCMPMVVTJ4TD-NG |
| 62 | 2026-10-31 | [patron 3603] | KCMPMVVQPPMB-hr Hourly and on-site | KCMPMVVQPPMB-HA |
| 62 | 2026-10-31 | [patron 3604] | KCMPMVVQRQTI-hr Hourly and on-site | KCMPMVVQRQTI-HA |
| 60 | 2026-11-01 | [patron 3526] | KCMPMVVKUKDG-rn Renewals solo | KCMPMVVKUKDG-RS |
| 60 | 2026-11-01 | [patron 3526] | KCMPMVVKUKDG-rn Renewals pair | KCMPMVVKUKDG-RP1 |
| 60 | 2026-11-01 | [patron 3528] | KCMPMVVKUKDG-rn Renewals plain | KCMPMVVKUKDG-RD |
| 60 | 2026-11-01 | [patron 3529] | KCMPMVVKUKDG-rn Renewals plain | KCMPMVVKUKDG-RE |
| 60 | 2026-11-01 | [patron 3531] | KCMPMVVKUKDG-rn Renewals plain | KCMPMVVKUKDG-RF |
| 60 | 2026-11-01 | [patron 3532] | KCMPMVVKUKDG-rn Renewals plain | KCMPMVVKUKDG-RG |

Many of these titles look like test records ("Circulation test", "Notices test" and so on), so you may want to check them before chasing anyone. For the full list of 116, you'd need to run an overdues report in Koha itself.
   tools: overdue_loans
PASS  overdue at one library
PASS  Koha is left as it was found

18 passed, 0 failed
~~~
