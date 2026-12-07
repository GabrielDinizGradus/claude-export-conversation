"""Turn a Claude desktop session export (.zip) into a readable chat page plus the raw logs.

Output, inside --dest:
    session-export-<id>/
        <title> - chat.html   readable conversation: messages, collapsed work steps, recaps,
                              user-attached images inline, final image previews at the end
        json logs/            the export, unzipped (transcript.jsonl, metadata.json, ...)
        json logs.zip         the same folder, zipped

Usage:
    python export_conversation.py --zip <session-export-*.zip> --dest <folder>
                                  [--title "Readable title"] [--keep-source]

The source zip (normally in Downloads) is deleted after a successful run unless --keep-source.
Standard library plus the `markdown` package only.
"""
import argparse
import base64
import html
import json
import os
import re
import shutil
import sys
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime

try:
    import markdown as md
except ImportError:  # pragma: no cover
    sys.exit("The 'markdown' package is missing: run  python -m pip install markdown")

CSS = """
:root { --bg:#fafaf8; --fg:#1f1f1d; --muted:#6b6b66; --line:#e4e2dc; --user:#efece4; --accent:#c96442; }
@media (prefers-color-scheme: dark) { :root { --bg:#1c1c1a; --fg:#ecebe6; --muted:#9b9a94; --line:#33322e; --user:#2a2926; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:16px/1.6 -apple-system, "Segoe UI", system-ui, sans-serif; }
main { max-width:820px; margin:0 auto; padding:40px 16px 80px; }
header h1 { font-size:26px; margin:0 0 4px; }
header p { color:var(--muted); margin:0 0 32px; font-size:14px; }
.msg { margin:28px 0; }
.who { font-weight:600; font-size:14px; margin-bottom:6px; }
.who span { font-weight:400; color:var(--muted); margin-left:6px; }
.user .bubble { background:var(--user); border-radius:12px; padding:12px 16px; white-space:normal; overflow-wrap:anywhere; }
.user .bubble p { margin:0 0 .6em; } .user .bubble p:last-child { margin:0; }
.user .bubble img { max-width:100%; border-radius:6px; margin:6px 0; }
.claude .body p:first-child { margin-top:0; }
.claude .body { overflow-x:auto; }
.steps { border:1px solid var(--line); border-radius:8px; padding:6px 12px; margin:12px 0; color:var(--muted); font-size:14px; }
.steps summary { cursor:pointer; }
.steps ul { margin:6px 0; padding-left:20px; }
.recap { border-left:3px solid var(--accent); padding:8px 14px; margin:20px 0; font-size:14px; color:var(--muted); }
.recap b { color:var(--fg); margin-right:6px; }
.gallery { margin-top:48px; border-top:1px solid var(--line); padding-top:24px; }
.gallery h2 { font-size:18px; }
figure { margin:0 0 24px; } figure img { width:100%; border:1px solid var(--line); border-radius:6px; background:#fff; }
figcaption { color:var(--muted); font-size:13px; }
a { color:var(--accent); }
code { font-size:.9em; }
pre { overflow-x:auto; background:var(--user); padding:10px; border-radius:6px; }
table { border-collapse:collapse; } td, th { border:1px solid var(--line); padding:4px 8px; }
"""

IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
NOISE = {"tool loaded.", "tools loaded."}


def local_time(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%d %b %Y, %H:%M")
    except Exception:
        return ""


def strip_reminders(text):
    text = re.sub(r"<system-reminder>.*?</system-reminder>", "", text, flags=re.S)
    return text.strip()


def base(p):
    return os.path.basename(str(p).replace("\\", "/"))


def step_label(name, inp):
    """One short line per tool call, as the app shows it."""
    inp = inp or {}
    if name in ("Bash", "PowerShell"):
        return inp.get("description") or (inp.get("command", "")[:80] + "…")
    if name == "Read":
        p = inp.get("file_path", "")
        if p.lower().endswith(IMG_EXT):
            return f"Looked at {base(p)}"
        if inp.get("pages"):
            return f"Read {base(p)} (pages {inp['pages']})"
        return f"Read {base(p)}"
    if name == "Write":
        return f"Wrote {base(inp.get('file_path', ''))}"
    if name == "Edit":
        return f"Edited {base(inp.get('file_path', ''))}"
    if name in ("Grep", "Glob"):
        return f"Searched for {inp.get('pattern', '')}"
    if name == "Skill":
        return f"Loaded the {inp.get('skill', '')} skill"
    if name == "ToolSearch":
        return "Loaded tools"
    if name == "WebSearch":
        return f"Searched the web: {inp.get('query', '')}"
    if name == "WebFetch":
        return f"Read {inp.get('url', '')}"
    if name in ("Agent", "Task"):
        return f"Ran a subagent: {inp.get('description', '')}"
    if name == "Artifact":
        return f"Artifact: {inp.get('action', 'publish')}"
    short = name.split("__")[-1].replace("_", " ")
    return short[:1].upper() + short[1:]


def resolve_links(html_text, cwd):
    """Relative links in Claude's replies point into the session folder; make them absolute."""
    if not cwd:
        return html_text

    def fix(m):
        href = html.unescape(m.group(1))
        if re.match(r"^(https?:|file:|mailto:|#|claude:)", href):
            return m.group(0)
        path_part = urllib.parse.unquote(href.split(":")[0] if re.search(r":\d+$", href) else href)
        absolute = os.path.normpath(os.path.join(cwd, path_part))
        return 'href="' + html.escape(urllib.parse.urljoin("file:", urllib.request.pathname2url(absolute))) + '"'

    return re.sub(r'href="([^"]+)"', fix, html_text)


def render(entries, title, cwd, start_ts):
    out = [f"<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">\n"
           f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
           f"<title>{html.escape(title)}</title>\n<style>{CSS}</style></head><body><main>\n"
           f"<header><h1>{html.escape(title)}</h1><p>Claude Code conversation · {local_time(start_ts)}"
           f" · work steps are collapsed, click to expand</p></header>\n"]
    steps = []
    images_read = {}      # tool_use id -> file path (image reads)
    gallery = {}          # basename -> (path, data, media type), last version wins
    seen = set()
    convert = lambda t: md.markdown(t, extensions=["tables", "fenced_code", "sane_lists"])

    def flush():
        if steps:
            n = len(steps)
            items = "".join(f"<li>{html.escape(s)}</li>" for s in steps)
            out.append(f'<details class="steps"><summary>{n} work step{"s" if n > 1 else ""}</summary><ul>{items}</ul></details>')
            steps.clear()

    for o in entries:
        if o.get("isSidechain") or o.get("isMeta") or o.get("type") not in ("user", "assistant"):
            continue
        uid = o.get("uuid")
        if uid in seen:
            continue
        seen.add(uid)
        msg = o.get("message") or {}
        content = msg.get("content")
        ts = o.get("timestamp", "")

        if o["type"] == "user":
            if isinstance(content, list) and any(b.get("type") == "tool_result" for b in content):
                for b in content:  # keep the latest image Claude looked at, for the gallery
                    if b.get("type") != "tool_result" or b.get("tool_use_id") not in images_read:
                        continue
                    inner = b.get("content") if isinstance(b.get("content"), list) else []
                    for ib in inner:
                        if ib.get("type") == "image" and ib.get("source", {}).get("type") == "base64":
                            p = images_read[b["tool_use_id"]]
                            gallery.pop(base(p), None)
                            gallery[base(p)] = (p, ib["source"]["data"], ib["source"].get("media_type", "image/png"))
                continue
            parts, imgs = [], []
            if isinstance(content, str):
                parts.append(content)
            elif isinstance(content, list):
                for b in content:
                    if b.get("type") == "text":
                        parts.append(b.get("text", ""))
                    elif b.get("type") == "image" and b.get("source", {}).get("type") == "base64":
                        imgs.append(f'<img alt="attached image" src="data:{b["source"].get("media_type", "image/png")};base64,{b["source"]["data"]}">')
            text = strip_reminders("\n".join(parts))
            if (not text and not imgs) or text.lower() in NOISE:
                continue
            flush()
            paras = "".join(f"<p>{html.escape(p).replace(chr(10), '<br>')}</p>" for p in re.split(r"\n\s*\n", text) if p.strip())
            out.append(f'<div class="msg user"><div class="who">You <span>{local_time(ts)}</span></div>'
                       f'<div class="bubble">{"".join(imgs)}{paras}</div></div>')
            continue

        # assistant
        if not isinstance(content, list):
            continue
        for b in content:
            t = b.get("type")
            if t == "text" and b.get("text", "").strip():
                flush()
                body = resolve_links(convert(b["text"]), cwd)
                out.append(f'<div class="msg claude"><div class="who">Claude <span>{local_time(ts)}</span></div>'
                           f'<div class="body">{body}</div></div>')
            elif t == "tool_use":
                name, inp = b.get("name", ""), b.get("input") or {}
                if name.endswith("update_plan"):
                    continue
                if name.endswith("wrap_up"):
                    flush()
                    recap = inp.get("recap", "")
                    if recap:
                        out.append(f'<div class="recap"><b>Recap</b> {html.escape(recap)}</div>')
                    continue
                if name == "Read" and str(inp.get("file_path", "")).lower().endswith(IMG_EXT):
                    images_read[b.get("id")] = inp["file_path"]
                steps.append(step_label(name, inp))
    flush()

    if gallery:
        figs = "".join(f'<figure><img src="data:{mt};base64,{data}" alt="{html.escape(name)}">'
                       f'<figcaption>{html.escape(name)}</figcaption></figure>'
                       for name, (_, data, mt) in gallery.items())
        out.append(f'<section class="gallery"><h2>Final previews</h2>{figs}</section>')
    out.append("\n</main></body></html>\n")
    return "".join(out)


def safe_name(s):
    return re.sub(r'[<>:"/\\|?*]+', "-", s).strip(" .") or "Conversation"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", required=True, help="session-export-*.zip written by the app's Export")
    ap.add_argument("--dest", required=True, help="folder that receives session-export-<id>/")
    ap.add_argument("--title", help="readable title; defaults to the session title")
    ap.add_argument("--keep-source", action="store_true", help="do not delete the source zip")
    a = ap.parse_args()

    src = os.path.abspath(a.zip)
    stem = os.path.splitext(os.path.basename(src))[0]
    folder = os.path.join(os.path.abspath(a.dest), stem)
    logs = os.path.join(folder, "json logs")
    if os.path.exists(folder):
        sys.exit(f"Already exists, not overwriting: {folder}")
    os.makedirs(logs)
    with zipfile.ZipFile(src) as z:
        z.extractall(logs)

    meta = {}
    mp = os.path.join(logs, "metadata.json")
    if os.path.exists(mp):
        with open(mp, encoding="utf-8") as f:
            meta = json.load(f)
    title = a.title or meta.get("title") or "Conversation"
    cwd = (meta.get("cwd") or "").replace("<home>", os.path.expanduser("~"))

    entries = []
    with open(os.path.join(logs, "transcript.jsonl"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    start_ts = next((e.get("timestamp") for e in entries if e.get("type") == "user" and e.get("timestamp")), "")

    page = render(entries, title, cwd, start_ts)
    html_path = os.path.join(folder, f"{safe_name(title)} - chat.html")
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(page)

    zip_path = os.path.join(folder, "json logs.zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(logs):
            rel_root = os.path.relpath(root, folder).replace(os.sep, "/")
            z.write(root, rel_root + "/")
            for fn in files:
                full = os.path.join(root, fn)
                z.write(full, os.path.relpath(full, folder).replace(os.sep, "/"))

    if not a.keep_source:
        os.remove(src)

    n_user = page.count('class="msg user"')
    n_claude = page.count('class="msg claude"')
    n_steps = page.count('class="steps"')
    n_img = page.count("<figure>")
    print(f"folder   {folder}")
    print(f"html     {html_path}  ({os.path.getsize(html_path)/1e6:.1f} MB; {n_user} user msgs, {n_claude} Claude msgs, {n_steps} step groups, {n_img} preview images)")
    print(f"zip      {zip_path}  ({os.path.getsize(zip_path)/1e6:.1f} MB)")
    print(f"source   {'kept' if a.keep_source else 'deleted'}: {src}")


if __name__ == "__main__":
    main()
