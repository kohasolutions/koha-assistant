# Changelog

## [1.0.1]

- In an AI app (`koha-assistant mcp`), the AI is now told to ask when several patrons or books fit. Claude chose one itself
  and said so; the change still waited for Confirm
- In an AI app, a long list no longer says that all its rows are on your screen
- Checked with Claude: [CLAUDE-TESTED.md](CLAUDE-TESTED.md)

## [1.0.0]

First release.

- A page on your own computer: ask by voice or typing, or use buttons that need no AI
- Books and free copies, patrons, loans, holds, fines, overdue loans, new items; every table can be saved for Excel
- Place a hold, cancel a hold and renew a loan, each only after a person presses Confirm
- DeepSeek, Claude or another AI server; patrons' names from Koha are kept back from an online AI unless you allow them
- `koha-assistant mcp` gives the same tools to AI apps, with the same Confirm step
