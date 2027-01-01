# koha-assistant

An open-source AI assistant for Koha: ask your library system by voice or by typing. It finds books, free copies,
loans, holds, fines and overdue items, and shows them as tables. It can place or cancel a hold and renew a loan, but
only after you press **Confirm**.

[![Checks](https://github.com/kohasolutions/koha-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/kohasolutions/koha-assistant/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/koha-assistant)](https://pypi.org/project/koha-assistant/)
[![MIT licence](https://img.shields.io/badge/licence-MIT-blue)](https://github.com/kohasolutions/koha-assistant/blob/main/LICENSE)

![A hold waiting for Confirm](https://raw.githubusercontent.com/kohasolutions/koha-assistant/main/docs/page.png)

It runs on your own computer and talks to Koha through its REST API. Nothing is installed on the Koha server.

## Step 1: Install Python and pipx

koha-assistant is a Python program, so your computer needs Python first (3.11 or newer). It also needs pipx, a free
tool that installs Python programs. You do this once. Only this step differs between Windows and Ubuntu.

### On Windows

1. Download Python from [python.org/downloads](https://www.python.org/downloads/), open the file and click **Install**.
2. Click **Start**, type `PowerShell` and open it.
3. Check Python. The first time, this may download it, so wait until it prints a number:

   ```powershell
   py --version
   ```

4. Install pipx:

   ```powershell
   py -m pip install --user pipx
   py -m pipx ensurepath
   ```

5. **Close PowerShell and open it again**, so that it finds the new program.

### On Ubuntu

Use Ubuntu 24.04 or newer: the Python of 22.04 is too old. Open the Terminal:

```bash
sudo apt update
sudo apt install python3 pipx
pipx ensurepath
```

**Close the Terminal and open it again**, so that it finds the new programs.

### On a Mac

With [Homebrew](https://brew.sh): `brew install pipx`, then `pipx ensurepath`. Close the Terminal and open it again.

### Check it

```bash
pipx --version
```

It must print a number. From here on, the commands are the same on every system.

## Step 2: Install koha-assistant and open it

You need an API key of your Koha.
[How to switch the API on and make a key](https://github.com/kohasolutions/koha-api-client#before-you-start-switch-the-api-on-in-koha).
Then, in PowerShell or the Terminal:

```bash
pipx install koha-api-client
pipx install koha-assistant
koha-api login          # asks for the address of your Koha and the key
koha-assistant setup    # choose the AI, or none
koha-assistant          # opens the page in your browser
```

Next time, only the last command is needed. To stop it, press Ctrl+C. To get a newer version:
`pipx upgrade koha-assistant`.

## What you can ask

| | Without AI | With AI |
|---|---|---|
| Find a book, how many copies are free and where | button | "Do we have Intermediate Perl?" |
| Find a patron, then loans, holds or fines | button | "What has Edna Acosta borrowed?" |
| Overdue loans, for one library or all | button | "What is more than 30 days late at Centerville?" |
| Items added lately | button | "What did we add this month?" |
| Place or cancel a hold, renew a loan | button, then Confirm | "Hold it for her", then Confirm |

Without an AI, what you say or type is searched in the catalogue.

It never deletes records, never changes permissions or settings, and never sends messages.

## What the Koha key needs

Make a patron only for this program, with only these permissions:

| For | Permission |
|---|---|
| Books, copies and libraries | `catalogue` |
| Patrons | `borrowers`: `list_borrowers` |
| Loans and renewals | `circulate`: `circulate_remaining_permissions` |
| Holds | `reserveforothers`: `place_holds` |
| Fines (leave out if not needed) | `borrowers`: `edit_borrowers`, and `updatecharges`: `remaining_permissions` |

## Choosing the AI

`koha-assistant setup` offers:

1. **DeepSeek**, with your own key from [platform.deepseek.com](https://platform.deepseek.com). There is no monthly
   fee: you top up a balance and pay for what you use, at a low price
   ([their prices](https://api-docs.deepseek.com/quick_start/pricing)). Its privacy policy says it stores personal data
   in China. The default model is `deepseek-flash`. What we checked with it: [AI-TESTED.md](AI-TESTED.md).
2. **Claude**, with your own Anthropic key, also paid by use. The default model is `claude-opus-5-6`. If it declines a
   question, Anthropic may answer with another Claude model. We checked Claude
   [through MCP](#connect-it-to-claude-desktop-and-other-ai-apps-mcp), not yet with a key on this page.
3. **Another server** that accepts the Anthropic Messages API, for example a model on your own computer. It must be able
   to use tools. We have not tested a particular local model yet: tell us what works for you.
4. **None**.

## Privacy

- **The AI does not get names from Koha.** An online AI sees `[patron 12]` instead of the name, and no card number or
  e-mail address. Your screen shows the names. You can allow names in `koha-assistant setup`.
- **What you type or say is always sent to the AI**, so a name you say is sent too. So are titles, dates and amounts.
- **The microphone uses your browser's own speech recognition.** Chrome sends the recording to Google, Edge to Microsoft.
  The page says so before the first use. Typing avoids it.
- Anthropic keeps requests to the default model for 30 days. Ask your library's data protection officer before you
  switch an online AI on.
- The page answers only on your own computer. The Koha key never reaches the page or the AI.
- The diary of questions and changes stays on your computer for 90 days. `koha-assistant clear-diary` deletes it.

## Languages

You can choose 12 languages for speaking, among them English, Urdu, Arabic and Hindi. How well speech is understood is
up to your browser. We have not measured it yet. The buttons are in English.

## Connect it to Claude Desktop and other AI apps (MCP)

MCP (Model Context Protocol) is a common way for an AI app to use other programs. With it, you ask about your Koha
inside the AI app you already use, and the app fetches the answer through koha-assistant.

### What you gain

- **No second AI key.** The app's own AI answers, so you can skip `koha-assistant setup`.
- **Koha beside your other work.** Ask for the overdue loans of one library, then have the app write a summary or a
  reminder text from them in the same chat.
- **The same safety.** The app can look things up, but a hold, a cancellation or a renewal still waits for your Confirm.
- **One setup for many apps.** Any app that can start a local MCP server (also called "stdio") can use it. An AI website
  in the browser cannot, because this server runs on your own computer.

Use the page that `koha-assistant` opens when you want to speak, press buttons or work without an AI.

### Before you connect

Do [step 1](#step-1-install-python-and-pipx) and [step 2](#step-2-install-koha-assistant-and-open-it) above. You can
leave out `koha-assistant setup`.

### Find where the program is

An app started from a menu often does not know the short name `koha-assistant`, so give it the full path.

On macOS and Linux:

```bash
which koha-assistant
```

On Windows:

```powershell
where.exe koha-assistant
```

### Add it to your app

**Claude Desktop.** Open **Settings**, then **Developer**, then **Edit Config**. Put this in the file, with your own path:

```json
{
  "mcpServers": {
    "koha": {
      "command": "/home/you/.local/bin/koha-assistant",
      "args": ["mcp"]
    }
  }
}
```

On Windows, write each `\` in the path twice: `C:\\Users\\you\\...`. If the file already has `mcpServers`, add only the
`koha` part inside it. Save, quit Claude Desktop completely and open it again.

**Claude Code.** Run this once:

```bash
claude mcp add --scope user koha -- koha-assistant mcp
```

**Another app.** Look for "MCP servers" in its settings. Choose a local or stdio server, with that full path as the
command and `mcp` as the argument.

### Try it

Ask: "Which libraries are in my Koha?" The app may first ask if it may use the tool. Then try "Do we have Intermediate
Perl, and is a copy free?"

### Tested with Claude

We asked Claude real questions about a real Koha this way, in Claude Code: [CLAUDE-TESTED.md](CLAUDE-TESTED.md) has every
question, answer and check. We have not run the checks in the Claude Desktop app.

### What the app can use

| Tools | What they do |
|---|---|
| `find_books`, `new_items`, `list_libraries` | Look up books, free copies, new items and libraries |
| `find_patron`, `patron_loans`, `patron_holds`, `patron_fines`, `overdue_loans` | Look up patrons and loans |
| `place_hold`, `cancel_hold`, `renew_loan` | Prepare a change, then wait for your Confirm |
| `change_state` | See whether you confirmed |

A change opens a page in your browser and waits there for Confirm. The AI cannot press it.

The app's AI gets no names from Koha, only `[patron 12]`, unless you allowed names in `koha-assistant setup`. Everything
else the tools return goes to the company behind the app, so its privacy rules apply.

**More than one Koha?** Save each with its own name, `koha-api login --profile NAME`, and use
`"args": ["--profile", "NAME", "mcp"]`.

## Troubleshooting

| What you see | What to do |
|---|---|
| `pipx: command not found`, or Windows does not recognise `pipx` | [Install Python and pipx](#step-1-install-python-and-pipx), then open a new terminal |
| `koha-assistant: command not found`, right after the install | Run `pipx ensurepath`, then open a new terminal |
| An AI app does not show `koha`, or says it could not start | Use the full path, check the commas in the config file, then quit the app and open it again. In a terminal, `koha-assistant mcp` must say `connected to` your Koha (stop it with Ctrl+C) |
| `No Koha is set up yet.` | Run `koha-api login` |
| `Cannot reach ...` | Check the address and the port, and that Koha is running. Then run `koha-api login` again |
| `Koha does not know this client ID and secret.` | Copy both again, or make a new key, then run `koha-api login` |
| `The key works, but its patron may not do this` | Give the key's patron the permission the message names |
| `Port 8765 is in use.` | It may be running already. If not: `koha-assistant --port 8766` |
| `This page is from an earlier start.` | Close the tab and open the address `koha-assistant` printed |
| A question only searches the catalogue | No AI is set up: run `koha-assistant setup`, then start it again |
| `The AI service did not accept the key.` | Run `koha-assistant setup` with the right key, then start it again |
| `The AI service refused the request (402)` | With DeepSeek, your balance is used up: top it up |
| `The AI service has no model ...` | Run `koha-assistant setup` with the right model name, then start it again |
| `The AI service is busy or its limit is reached.` | Try again in a minute, or use the buttons |
| `The AI service cannot be reached.` | Check your internet connection. The buttons work without the AI |
| `The browser may not use the microphone.` | Allow it with the icon beside the address of the page |
| `This browser has no speech recognition.` | Use Chrome, Edge or Safari, or type |

More about the Koha key and the API:
[troubleshooting of koha-api-client](https://github.com/kohasolutions/koha-api-client#troubleshooting).

## How it is tested

Every release is run against a real Koha with a real browser: [TESTED.md](https://github.com/kohasolutions/koha-assistant/blob/main/TESTED.md)
lists the version and each check. The checks with a real AI: [DeepSeek](AI-TESTED.md) and [Claude](CLAUDE-TESTED.md).

## Help and changes

Found a problem? [Open an issue](https://github.com/kohasolutions/koha-assistant/issues). Please leave out patrons' names.

<!-- about:start -->
## About Koha Solutions

**Koha Solutions** helps libraries run Koha well: Koha hosting, migration and support for libraries worldwide.
Our mission: empowering libraries with smart digital solutions.

We work with college, university, school and public libraries, entirely online. What we do:

- **Koha Cloud** ([myopac.com](https://myopac.com)): Koha's library workflows as a fully managed service. We set it
  up, host it, back it up and upgrade it, so the library can look after its readers instead of a server.
- **Koha Certificate** ([kohasolutions.com/koha-certificate](https://kohasolutions.com/koha-certificate)): Koha
  training on a running library system, with assignments scored from the work trainees actually do.
- **Custom websites** for libraries and institutions, built by the same team
  ([kohasolutions.com/custom-website](https://kohasolutions.com/custom-website)).
- **Services** for libraries that run their own Koha: installation, migration from other systems, support,
  customisation, RFID and multilingual catalogues ([kohasolutions.com/koha-services](https://kohasolutions.com/koha-services)).

The tools in this organisation are free and open source, built from the problems we solve for libraries every day.
Practical answers to everyday Koha questions are in our [knowledge base](https://kohasolutions.com/knowledge-base).

**Talk to us:** [kohasolutions.com/contact](https://kohasolutions.com/contact) ·
[LinkedIn](https://www.linkedin.com/company/kohasolutions) · [YouTube](https://www.youtube.com/@kohasolutions) ·
[GitHub](https://github.com/kohasolutions)
<!-- about:end -->

## Licence

MIT. Not affiliated with or endorsed by the Koha Community; Koha is free software at <https://koha-community.org>.
