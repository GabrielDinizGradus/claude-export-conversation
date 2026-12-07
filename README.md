# export-conversation: save a Claude Code session as a readable chat page

A [Claude Code](https://claude.com/claude-code) skill for the **Claude desktop app (Code tab)**.
Type `/export-conversation` at the end of a session and Claude saves it next to your project's
files as:

```
session-export-<id>/
    <Title> - chat.html   the conversation, readable in any browser, one self-contained file
    json logs/            the raw session logs (transcript.jsonl, metadata.json, ...)
    json logs.zip         the same logs, zipped, ready to upload
```

## Why

Claude.ai chats have a share link. Claude Code sessions don't: the work lives in a local
transcript file that nobody wants to read. That's a problem when someone asks for your
conversation, for example a class that requires you to submit your AI chats, a manager who
wants to see how you got to a result, or just your own records.

This skill turns the session into a page that reads like the chat you had:

- your messages and Claude's replies, with images you attached shown inline;
- each run of tool calls collapsed into one "N work steps" line you can expand
  (so the page isn't 90% `Read file.py`);
- end-of-turn recaps highlighted;
- a "Final previews" gallery with the last version of every image Claude looked at
  (rendered slides, charts, screenshots);
- the raw JSON logs alongside, for anyone who wants the full record.

## Install

Requires the Claude desktop app (Code tab) and Python 3.

**Windows (PowerShell):**

```powershell
git clone https://github.com/GabrielDinizGradus/claude-export-conversation "$env:TEMP\claude-export-conversation"
Copy-Item -Recurse "$env:TEMP\claude-export-conversation\export-conversation" "$HOME\.claude\skills\"
python -m pip install markdown
```

**macOS / Linux:**

```bash
git clone https://github.com/GabrielDinizGradus/claude-export-conversation /tmp/claude-export-conversation
mkdir -p ~/.claude/skills && cp -R /tmp/claude-export-conversation/export-conversation ~/.claude/skills/
python3 -m pip install markdown
```

No git? Download the repo as a ZIP (green **Code** button → **Download ZIP**) and copy the
`export-conversation` folder into `~/.claude/skills/`.

Start a new session and the skill is available.

## Use

At the end of a session, type `/export-conversation`, or just say "export this conversation".
Claude:

1. asks the app to export the session (a zip in your Downloads);
2. picks the destination: the folder with the project's files, or one you name;
3. picks a title that fits what the session turned into (you can give one);
4. runs `scripts/export_conversation.py` to build the page and the zip, then deletes the
   temporary zip from Downloads.

Prefer to do it by hand? Use **Export** in the session's menu in the desktop app (it saves a
`session-export-*.zip` to Downloads), then run the script yourself:

```bash
python export-conversation/scripts/export_conversation.py --zip session-export-XXXX.zip --dest . --title "My project"
```

## Before you send it to anyone

The export contains everything in the session: file names and paths, anything you pasted,
images you attached, and screenshots Claude took. Open the HTML and skim it first.

## Limits

- Desktop app only: step 1 uses the app's built-in session-export tool, which the Claude Code
  CLI and IDE extensions don't have.
- Subagent conversations and Claude's thinking are left out of the page (they're still in
  the raw logs).

## License

MIT
