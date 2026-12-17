# Stewart — Agent Guide

How Stewart works is in [ARCHITECTURE.md](ARCHITECTURE.md). Stewart speaks Russian and English: a third language is not
expected, so do not design for one. Whisper is in use: keep it working.

Test without touching the user's computer: run Stewart, its tests included, inside
`.agents/skills/stewart-analyze/scripts/sealed` (no sound, screen or devices), and the desktop app headless
(`QT_QPA_PLATFORM=offscreen`). Never make a sound, launch anything on the user's screen or take screenshots of it.

## Git

1. **No AI attribution**: Never add `Co-Authored-By` lines, "Generated with" footers, or any other agent attribution to commit messages or pull request descriptions.
2. **Always commit and push**: When a change is finished and its checks pass, commit it and push it straight to `master`, without asking.
3. **Then rebuild**: the desktop app runs its own build of Stewart, so after pushing a change run
   `nix-build default.nix -o ~/.local/share/stewart-desktop/stewart`, and `nix-build desktop -o
   ~/.local/share/stewart-desktop/app` if `desktop/` changed. It is used from the next start.

## Improve This File

When the user corrects you, states a preference or explains how the project works, decide before finishing whether it belongs here. Most messages change nothing.

- **Write it down** if it holds for the whole codebase or a large part of it, and would change what an agent does in a later, unrelated task. Look for the assumption behind the correction and write that, not the case that revealed it or the user's literal words.
- **Leave it out** if it is about one task, file, bug or feature, or if the code already shows it. How a part of Stewart works goes in `ARCHITECTURE.md`; detail that only matters for one kind of work goes in the matching skill under `.agents/skills/`.
- **Correct in place**: if something here is wrong, outdated or misled you, fix or remove that sentence. Do not add an exception beside it. The user's newest statement replaces the older one.
- **Keep it short**: every line is read in every session. Sharpen a sentence rather than add one, merge overlapping rules, and remove what has stopped helping.
- **Do not invent rules**: preferences come from the user, facts from the code. Check a fact before writing it, and ask if it is unclear whether something was meant as a general rule.

Tell the user in one line what you changed here, and commit it with the rest. This repository is public: write nothing personal.
