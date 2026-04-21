# TextExpand

A lightweight, system-wide text expander for macOS and Windows.  
Type a short abbreviation anywhere — Chrome, Outlook, Word, DocuSign — and it expands into the full text via clipboard paste.  
All data is stored locally. No accounts, no internet.

---

## Requirements

- Python 3.8 or later
- macOS 12+ or Windows 10/11

---

## Installation

```bash
pip install -r requirements.txt
```

---

## Running the app

```bash
python main.py
```

The app lives in the **system tray** (menu bar on macOS, taskbar on Windows).  
Click the tray icon → **Open Settings** to manage snippets.  
Closing the settings window minimises back to the tray; the expander keeps running.

---

## macOS — Accessibility permission (required)

macOS requires the process that reads global keystrokes to have Accessibility access.

1. Open **System Settings → Privacy & Security → Accessibility**
2. Click the **+** button and add **Terminal** (or whichever app you use to launch Python)
3. Restart TextExpand

If you package the app as a `.app` bundle, grant permission to that bundle instead.

---

## Launch on startup

### macOS (LaunchAgent)

1. Create the file `~/Library/LaunchAgents/com.textexpand.plist` with the content below.  
   Replace `/usr/local/bin/python3` with the output of `which python3`, and update the path to `main.py`.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.textexpand</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/local/bin/python3</string>
        <string>/Users/YOUR_USERNAME/Claude/TextExpand App/main.py</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <false/>
</dict>
</plist>
```

2. Load the agent (no restart needed):

```bash
launchctl load ~/Library/LaunchAgents/com.textexpand.plist
```

To stop auto-launch: `launchctl unload ~/Library/LaunchAgents/com.textexpand.plist`

---

### Windows (Task Scheduler)

1. Open **Task Scheduler** → **Create Basic Task**
2. Name it `TextExpand`
3. Trigger: **When I log on**
4. Action: **Start a program**
   - Program/script: `C:\Path\To\python.exe`
   - Add arguments: `"C:\Path\To\TextExpand App\main.py"`
5. Finish.

Alternatively, create a shortcut to `python main.py` in  
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`.

---

## How to create your first snippet

1. Open **Settings** from the tray icon
2. Click **＋ Add Snippet**
3. Enter an abbreviation (e.g. `;hello`) and the expansion text
4. Click **Save**

Type `;hello` followed by **Space**, **Enter**, or **Tab** anywhere — it expands immediately.

---

## Built-in variables

Use these inside any expansion:

| Variable | Example output |
|---|---|
| `{{date}}` | April 20, 2026 |
| `{{date_short}}` | 04/20/2026 |
| `{{date_iso}}` | 2026-04-20 |
| `{{time}}` | 02:30 PM |
| `{{time_24}}` | 14:30 |
| `{{datetime}}` | April 20, 2026 at 02:30 PM |
| `{{day}}` | Sunday |
| `{{month}}` | April |
| `{{year}}` | 2026 |
| `{{clipboard}}` | *(current clipboard contents)* |
| `{{Any Label}}` | Prompts you to type a value at expansion time |

Any `{{variable}}` that is not a built-in will open a **fill-in dialog** so you can type the value before it is pasted.

---

## Pre-loaded snippets

| Abbreviation | Description |
|---|---|
| `;sig` | Email signature (Lena, TA Coordinator) |
| `;ty` | Thank-you message |
| `;offer` | Job offer template with fill-in fields |
| `;today` | Current date |
| `;addr` | Company address placeholder |

---

## Data location

Snippets are saved to:

- **macOS / Linux:** `~/.textexpand/snippets.json`
- **Windows:** `C:\Users\<you>\.textexpand\snippets.json`

Back this file up to preserve your snippets.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Nothing expands on macOS | Grant Accessibility permission (see above) and restart |
| Expansion pastes into the wrong app | A fill-in dialog may have stolen focus; click the target field, then retry |
| Clipboard contents change after expansion | Normal — the original is restored within ~600 ms |
| App not in tray | `pystray` or `Pillow` may not be installed — run `pip install -r requirements.txt` |
