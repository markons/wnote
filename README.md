# wnote

Sticky notes for engineers on Windows. Keep everyday commands, snippets and
checklists beside your editor, and copy or run them with a click. Notes can
be locked with a password, and Claude Code can read and edit your notes.

Inspired by [ynote](https://github.com/vacu9708/ynote), which does this on
Linux. wnote is its own code: a single Python file using Qt (PySide6).

- [Features](#features)
- [Install](#install)
- [Start wnote](#start-wnote)
- [Using notes](#using-notes)
- [Password-protected notes](#password-protected-notes)
- [Claude Code and the command line](#claude-code-and-the-command-line)
- [Where your notes are kept](#where-your-notes-are-kept)
- [Update and uninstall](#update-and-uninstall)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## Features

- **Code blocks with buttons:** hover over a code block for **Copy**, **Run**
  (in a new Windows Terminal tab or console) and **Run ⧗** (in the background,
  with the output in the note and a Stop button). Double-click one line to
  copy only that command
- **Type `/`** to insert headings, bullet and numbered lists, checklists,
  quotes, code blocks, tables, dividers, links (to URLs, files, folders or
  other notes), images, the date and time, or emoji
- **Markdown as you type:** `# `, `## `, `- `, `1. `, `[] `, `> `,
  ```` ``` ```` + Enter, `---` + Enter, `**bold**`, `*italic*`, `` `code` ``,
  `~~strike~~`. Typed web addresses become links
- **Checklists:** click the box, or press Ctrl+Enter
- **Images:** paste a screenshot and it is saved with the note. Dropped files
  and folders become links
- **Find** in one note (Ctrl+F), or in every note, hidden and archived ones
  too, as plain text or a regular expression (Ctrl+Shift+F)
- **Markdown in and out:** copy a note as Markdown, paste Markdown as
  formatted text, export one note or all of them, import `.md` files
- **Looks:** seven colors, pinned on top, see-through, or collapsed to the
  title bar
- **Arrange from the keyboard:** Alt+arrows snap a note into screen columns,
  and Alt+mouse wheel switches between notes
- **Password protection:** a note's text and title are encrypted on disk
  (AES-256-GCM)
- **Local only:** notes save as you type, to a file on your computer
- **Claude Code:** commands to list, read, write, search and highlight notes,
  and a skill that teaches Claude Code to use them

## Install

You need **Windows 10 or 11** and **Python 3.10 or newer**. These steps take
about five minutes.

### 1. Install Python

If `python --version` in a terminal prints 3.10 or newer, skip this step.

1. Download the installer from <https://www.python.org/downloads/windows/>.
2. Run it. On the first screen, tick **Add python.exe to PATH**, then click
   **Install Now**.
3. Open a **new** terminal (PowerShell or Command Prompt) and check:

   ```powershell
   python --version
   ```

   If Windows opens the Microsoft Store instead, turn off the `python.exe`
   and `python3.exe` entries in Settings → Apps → Advanced app settings → App
   execution aliases, then open a new terminal.

### 2. Get wnote

With Git:

```powershell
cd $HOME\Documents
git clone https://github.com/markons/wnote.git
cd wnote
```

Without Git: download the repository as a ZIP, extract it, for example to
`Documents\wnote`, and open a terminal in that folder.

### 3. Install the two libraries

```powershell
python -m pip install --user -r requirements.txt
```

This installs **PySide6**, the Qt toolkit wnote's windows are made with
(about 200 MB), and **cryptography**, used for password-protected notes.

Check that both load:

```powershell
python -c "import PySide6, cryptography; print('ok')"
```

### 4. First start

```powershell
.\wnote.cmd
```

A yellow welcome note appears at the top right of your screen, and a yellow
`>_` icon appears in the system tray. Windows may put the icon in the hidden
icons area (the **^** next to the clock): drag it onto the taskbar to keep it
in sight.

### 5. Optional: start wnote at login

Right-click the tray icon and tick **Start at login**. This adds wnote to
your user's startup programs (the `HKCU\...\Run` registry key). No admin
rights are needed. Untick it to undo.

### 6. Optional: a Start menu shortcut

Run this once in PowerShell, from the wnote folder:

```powershell
$pyw = (Get-Command pythonw.exe).Source
$lnk = (New-Object -ComObject WScript.Shell).CreateShortcut(
    "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\wnote.lnk")
$lnk.TargetPath = $pyw
$lnk.Arguments = "`"$PWD\wnote.py`""
$lnk.WorkingDirectory = "$PWD"
$lnk.Save()
```

wnote then appears in the Start menu, and you can pin it to the taskbar.

### 7. Optional: the `wnote` command in every terminal

To type `wnote list` and similar commands from any folder, add the wnote
folder to your user PATH: Settings → System → About → **Advanced system
settings** → **Environment Variables…** → under *User variables* select
**Path** → **Edit** → **New** → paste the folder, for example
`C:\Users\you\Documents\wnote` → OK. Open a new terminal afterwards.

### 8. Optional: let Claude Code use your notes

Right-click the tray icon → **Install Claude Code skill**, or run:

```powershell
.\wnote.cmd install-claude-skill
```

See [Claude Code and the command line](#claude-code-and-the-command-line).

## Start wnote

| How | What happens |
| --- | --- |
| Double-click `wnote.cmd`, or run `wnote` | Starts wnote without a console window |
| Start menu shortcut | The same |
| Start it while it already runs | Shows all your notes |
| Click the tray icon | Shows all your notes |

Closing a note with **✕** hides it; it is not deleted. Hidden notes come back
from the tray icon, from tray menu → **Hidden notes**, or by starting wnote
again. To end wnote, choose **Quit** in the tray menu.

## Using notes

Press **F1** in any note for the full list of shortcuts.

### Notes

| Keys | Does |
| --- | --- |
| Ctrl+N | New note |
| Ctrl+W | Hide the note |
| Ctrl+T | Pin on top |
| Ctrl+Shift+O | See-through |
| Ctrl+M, or double-click the title | Collapse to the title bar |
| Alt+← / Alt+→ | Snap into the screen column to the left or right |
| Alt+↑ / Alt+↓ | Top half of the column (again: full height) / bottom half |
| Alt+mouse wheel | Switch to the next note |
| Ctrl+F | Find in this note |
| Ctrl+Shift+F | Find in all notes |
| Ctrl+L | Lock a password-protected note |

Move a note by dragging its title bar, and resize it from any edge. The
**⋯** button, or a right click on the title bar, opens the note's menu:
color, pin, see-through, collapse, find, Markdown copy, paste and export,
hide, archive, delete, and password.

### Editing

| Type or press | Get |
| --- | --- |
| `/` at the start of a line or after a space | The insert menu |
| `# `, `## `, `### ` | Headings |
| `- ` or `* ` | Bullet list |
| `1. ` | Numbered list |
| `[] ` | Checklist |
| `> ` | Quote |
| ```` ``` ```` then Enter | Code block. Enter on an empty last line leaves it |
| `---` then Enter | Divider |
| `**text**`, `*text*`, `` `text` ``, `~~text~~` | Bold, italic, code, strikethrough |
| Ctrl+B, Ctrl+I, Ctrl+U, Ctrl+E | Bold, italic, underline, inline code |
| Tab / Shift+Tab | Indent or outdent a list item. In a table: next or previous cell; Tab in the last cell adds a row |
| Ctrl+Enter | Tick or untick a checklist item |
| Ctrl+Shift+C | Copy the whole note as Markdown |
| Ctrl+Shift+V | Paste Markdown as formatted text |
| Ctrl+click | Open a link, file, folder, or linked note |

### Running code

- **Run** opens a new Windows Terminal tab (or a console window, if Windows
  Terminal is not installed) and runs the code block there.
- **Run ⧗** runs it in the background and shows the output under the note,
  with **■ Stop**.
- Choose the shell in the tray menu → **Run code with**: Windows PowerShell
  (the default), PowerShell 7, cmd.exe, or Git Bash.

Run only code you trust: it runs as you, with your rights.

## Password-protected notes

1. In the note's **⋯** menu choose **🔒 Lock with password…**
2. Enter a password (at least 4 characters) twice.

The note's text and title are encrypted on disk with AES-256-GCM. The key is
made from your password with scrypt, and the password itself is never
stored. The tray menu shows a locked note as "🔒 Locked note".

- A locked note shows only a password field. Type the password and press
  Enter to unlock it for this session.
- It locks again when you press **Ctrl+L**, hide it, or restart wnote.
- Locking clears its text from memory and from its undo history.
- **Remove password…** in the menu, while unlocked, turns protection off.
- Commands (and so Claude Code) cannot read or change a protected note, even
  while it is unlocked, and **Find** in all notes skips it while it is
  locked. **Export all notes** skips protected notes.

**A forgotten password cannot be recovered.** Images pasted into a protected
note are stored unencrypted in the `images` folder.

## Claude Code and the command line

The running wnote takes commands from `wnote.cmd` (or `python wnote.py`). If
wnote is not running, the first command starts it.

```powershell
wnote list                         # notes as JSON (add --all for archived ones)
wnote get 3fa2                     # a note as Markdown; an id prefix is enough
wnote new "# Release steps"        # prints the new note's id
"- [ ] tag the release" | wnote append 3fa2
Get-Content plan.md | wnote set 3fa2   # replace a note
wnote find "kubectl" --regex       # search all notes
wnote highlight 3fa2 4             # light up line 4 of the note
wnote show 3fa2 / hide / archive / restore / delete
wnote color 3fa2 green
wnote pin 3fa2 on
wnote help
```

Every change shows in the open note at once, and **Ctrl+Z** in the note undoes
it.

**Claude Code:** after `wnote install-claude-skill` (or tray menu → **Install
Claude Code skill**), the file `%USERPROFILE%\.claude\skills\wnote\SKILL.md`
teaches Claude Code these commands. It is picked up in new Claude Code
sessions. Then ask, for example:

- "Put the commands we just used into a new wnote note"
- "Add `docker compose up -d` to my Deploy note"
- "What's in my notes about git?"
- "Tick off the second item in my todo note"

If you move the wnote folder, run `install-claude-skill` again: the skill
holds the path to `wnote.py`.

## Where your notes are kept

Everything is in `%APPDATA%\wnote` (tray menu → **Open data folder**):

| File | Holds |
| --- | --- |
| `notes.json` | Every note: its content, position, size, color and state |
| `settings.json` | The shell for Run, and other settings |
| `images\` | Pasted and inserted images |

wnote saves about half a second after each change, and when it quits. To
back up your notes, copy the folder. To keep them somewhere else, such as a
synced folder, set the environment variable `WNOTE_DATA` to that folder.

## Update and uninstall

**Update:** quit wnote from the tray, then `git pull` in its folder (or
download the ZIP again), and start it.

**Uninstall:**

1. Tray menu → untick **Start at login**, then **Quit**.
2. Delete the wnote folder and, if you made it, the Start menu shortcut
   (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\wnote.lnk`).
3. Remove the folder from your PATH, if you added it.
4. Delete `%USERPROFILE%\.claude\skills\wnote`, if you installed the skill.
5. Delete `%APPDATA%\wnote` **only if you no longer want your notes**.
6. Optionally: `python -m pip uninstall PySide6 cryptography`

## Troubleshooting

**Double-clicking `wnote.cmd` opens a window that closes, or nothing
happens.** Run `python wnote.py` in a terminal to see the error. Usually
PySide6 is missing: repeat [step 3](#3-install-the-two-libraries).

**Double-clicking `wnote.cmd` opens it in an editor, or Windows asks how to
open it.** The `.cmd` file type association is broken. Restore it for your
user, without admin rights, in PowerShell:

```powershell
$c = 'HKCU:\Software\Classes'
New-Item "$c\.cmd" -Force | Out-Null
Set-ItemProperty "$c\.cmd" '(default)' 'cmdfile'
New-Item "$c\cmdfile\shell\open\command" -Force | Out-Null
Set-ItemProperty "$c\cmdfile\shell\open\command" '(default)' '"%1" %*'
```

**wnote runs but no note is visible.** All notes are hidden: click the tray
icon. If you cannot find the icon, open the **^** next to the clock.

**`'wnote' is not recognized`.** Use `.\wnote.cmd` in the wnote folder, or
add the folder to your PATH ([step 7](#7-optional-the-wnote-command-in-every-terminal)).

**`wnote is not running and could not be started`.** Start it once by hand
with `python wnote.py` to see why it fails.

**Run does nothing, or the script is blocked.** wnote runs PowerShell code
with `-ExecutionPolicy Bypass` for that one script. If your organization's
policy blocks this, choose cmd.exe or Git Bash in tray menu → **Run code
with**.

**A note is off screen** (after unplugging a monitor). Quit wnote from the
tray and start it again: notes saved on a monitor that is gone are moved onto
your main screen.

## License

Copyright (c) 2026 Gabor Markon. All rights reserved.

wnote is not open source. Allianz Technology SE, Hungarian Branch, may
use, install and modify it for internal purposes; nobody else
may use, copy or distribute it without written permission. See
[LICENSE](LICENSE) for the full terms.
