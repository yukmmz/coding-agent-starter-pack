# Claude Code / Codex Starter Pack

*English / [日本語](README_ja.md)*

**Get started: https://yukmmz.github.io/coding-agent-starter-pack/** (the page and the pack are in Japanese)

A free starter pack that helps people who are not programmers use Claude Code or Codex for everyday work:
making documents, organizing files, and turning repeated tasks into one-line requests.

## Features

- One ZIP for both Claude Code and Codex (desktop apps, Windows / Mac)
- Turns repeated tasks into reusable automations, and fixes them when you point something out
- Remembers your preferences, keeps backups, and can undo changes
- Optional add-ons: voice input cleanup, PDF tools, Discord notifications, to-do lists
- The **FB** button on the page sends comments and bug reports to the developer

This is an early version. On Mac, only the installer has been tested; Windows and the setup inside the apps are still being tested.

## How to use

Open the page above and follow the steps: download the ZIP, then send one message to the app. The AI guides you through the rest.

## Run locally

```sh
python3 -m http.server 8000
```

The pack's source is in `starter-pack/` (plus `guide.html`). After editing it, rebuild the ZIP with `uv run python build.py`.

## Saved data

The page keeps your choices (computer, app) in your browser only. Nothing is sent to the developer except what you write
in the FB window, plus the page name, version and display language, when you press Send.
The pack itself sends nothing to the developer.

## License

[CC BY-ND 4.0](LICENSE). Free to use, including at work, and anything you make with the pack is yours.
You may not share modified versions of the page or the pack.

This is a personal project, not an official product of Anthropic or OpenAI.
