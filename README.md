<p align="center"><img src="assets/icon.png" width="140" alt="Terminal Velocity logo: an orange comet with a cream center"></p>

<h1 align="center">Terminal Velocity</h1>

**Talk to your Mac and Claude does it. Tuned for speed.** A macOS app that runs on your own Claude account. No API key.

<p><img src="assets/panel.png" width="340" alt="The Terminal Velocity panel"> <img src="assets/setup.png" width="440" alt="The first setup page"></p>

Press ⌃Space and say what you want. It happens on your screen. Press again to stop.

- **Tuned for speed.** It starts moving about a second after it gets your words, and a sentence is sent while you are still
  saying the next one.
- **Runs on Claude Code.** One live session on Claude Haiku stays ready in the background, on your own Claude account.
- **Hands-free.** Press once, then talk and pause. It sends each sentence and keeps listening. You can type instead.
- **Learns your requests.** When a job takes 3 or more steps, it remembers how it did it, so the next time is faster.
  What it learns is saved on your Mac.
- **Your voice stays on your Mac.** Speech becomes text on the Mac itself. Only the text goes to Claude.
- **Shows its work.** Turn on overlays for bright boxes, arrows and progress cards.
- **Asks first.** Sending, deleting, buying, paying and passwords need your yes. Press Esc twice to stop everything.

## Set it up

You need macOS 14 or newer, Python 3.12 or 3.13 (or [uv](https://docs.astral.sh/uv/)), Swift 6 (`xcode-select --install`)
and a Claude account that includes Claude Code.

```sh
git clone https://github.com/jared-mesa-made-tech/terminal-velocity.git
cd terminal-velocity
make app
open app/build/TerminalVelocity.app
```

The app walks you through the rest:

1. **Claude Code:** finds it, or installs it and signs you in, then runs a quick test.
2. **Permissions:** Accessibility, Screen Recording and Microphone.
3. **Voice:** pick a speech model. Parakeet v3 is the recommended one.

If another app uses ⌃Space, pick a different shortcut in Settings > Shortcuts.

## Background or Drive

| Mode | What it does |
|---|---|
| Background | Works inside the app in front. Your pointer stays put. It cannot open other apps. |
| Drive | Uses your real mouse and keyboard, so it can open and switch apps. Move your mouse to take over. |

## What leaves your Mac

While it works on a request, your screen and the text of the app you are using go to Anthropic, through Claude Code.
Private mode shares one app only. Password fields are blacked out before a picture is sent. There is no tracking.

## How it works

```
you talk  ->  speech to text on the Mac  ->  live Claude Code session (Haiku)
                                                   |
screen    <-  safety check  <-  clicks and keys  <-+
```

- `app/`: the Mac app (Swift).
- `src/terminal_velocity/talk/`: the live Claude Code session, its instructions and what it has learned.
- `src/terminal_velocity/`: the screen, input and safety engine (Python).

You can also drive it from your own Claude Code session while the app is open:

```sh
claude mcp add terminal_velocity -- "$(pwd)/.venv/bin/terminal-velocity" mcp
mkdir -p ~/.claude/skills && cp -R claude-code/skills/terminal-velocity ~/.claude/skills/
```

## Limits

- It uses your Claude plan's limits.
- Haiku is fast, but it can misread small or crowded text.
- A misheard word can start the wrong thing. Say "stop" or press Esc twice.

## Credits

Created by [@jared-mesa-made-tech](https://github.com/jared-mesa-made-tech), who designs and directs it.

Built on [Freefall](https://github.com/walidboulanouar/freefall) by Walid Boulanouar and contributors, under the MIT
License. Made with [Claude](https://claude.com/claude-code). See [NOTICE.md](NOTICE.md) and [AUTHORS.md](AUTHORS.md). Not affiliated with or endorsed by Anthropic.
