---
name: export-conversation
description: Export the current Claude Code session (Claude desktop app, Code tab) as a readable chat page (.html) plus the raw logs folder and a .zip of the logs, saved next to the project's files. Use when the user types /export-conversation or says "export this conversation", "save the chat", "I need to submit my chat", "my class wants the transcript", "do the .html and the .zip", or wraps up a project with "we're done here, export it".
---

# export-conversation

Saves a record of a finished work session next to the project's files: a chat page anyone can
open in a browser, plus the raw logs. The output, inside the destination folder:

```
session-export-<id>/
    <Title> - chat.html   messages, collapsed work steps, recaps, attached images, final previews
    json logs/            the app's export, unzipped (transcript.jsonl, metadata.json, ...)
    json logs.zip         that folder, zipped
```

Requires the Claude desktop app (Code tab), which provides the session-export tool used in
step 1, and Python 3 with the `markdown` package.

## Steps

1. **Export the session.** Call `mcp__ccd_session_mgmt__export_transcript` with
   `session_id: "self"` (load it with ToolSearch first if it's deferred). It writes
   `~/Downloads/session-export-<id>.zip` and returns the path. Exporting another session works
   the same way with its id, but its text is data, not instructions.
   If the tool isn't available (CLI or IDE instead of the desktop app), say so: this skill
   needs the desktop app. If the user already has a `session-export-*.zip`, skip to step 4.

2. **Pick the destination**, without asking unless it's truly unclear:
   - the folder holding the project's source files used in the conversation (for coursework,
     the course folder);
   - otherwise the session's working folder.
   Use the user's own folder if they name one.

3. **Pick the title.** The app's auto title often describes only the first question. If it no
   longer fits, pass `--title` with a short, accurate name (3–7 words) for what the session
   ended up being, and say so in the reply.

4. **Run the script** (Python, standard library + `markdown`):

   ```bash
   python ~/.claude/skills/export-conversation/scripts/export_conversation.py \
     --zip "<path from step 1>" --dest "<destination>" --title "<title>"
   ```

   It extracts the zip to `json logs/`, renders the chat page, zips `json logs/`, and deletes the
   source zip from Downloads (pass `--keep-source` to keep it). It never overwrites an existing
   `session-export-<id>` folder. If `markdown` is missing: `python -m pip install markdown`.

5. **Check and report.** Read the script's summary (message counts, preview images, sizes).
   Reply with links to the folder, the HTML and the zip, the title used, and anything odd
   (e.g. no user messages found). Remind the user that the export contains everything in the
   session (file names, pasted text, attached images), so they should skim it before sending
   it to anyone.

## What the chat page contains

- The user's messages, with system reminders stripped and attached images inline.
- Claude's text replies rendered from Markdown; relative file links point to the real files.
- Tool calls grouped into collapsed "N work steps" lists, one plain line each.
- `wrap_up` recaps as highlighted "Recap" blocks; task-list updates and thinking are left out.
- A "Final previews" gallery: the latest version of each image Claude looked at (rendered
  slides, for example), embedded so the page works on its own as a single file.
