# Working in this repository

Reid's fork of DCS Retribution (rmac7664/dcs-retribution). Reid has no coding
background: explain things plainly, without jargon.

## Branches

- **Never commit to `dev`.** It mirrors upstream dcs-retribution/dcs-retribution.
- **`logistics`** holds the logistics mod. It is what goes to the Retribution devs,
  and is kept entirely separate from the personal build.
- **`personal/my-tweaks`** holds Reid's own additions (the AI commander and UI from
  DCS Escalation, DCS-ATC radio presets, Carrier Deck Clear, ATO timeline, KC-135
  speed, state.json path). It is built on `dev` and does not contain the logistics
  system; don't bring logistics changes into it.
- Personal changes never go into `logistics` or upstream.
- Keep to these two working branches. A temporary branch is fine for a large job,
  but fold it back and delete it afterwards.

## How to work

- Batch small fixes into a queue and ship them together, unless Reid says to ship
  now or "run the queue".
- Ask before anything destructive: deleting branches or files, force-pushing,
  rewriting history.
- Don't change git settings without asking.
- Run black and mypy (`mypy game`, `mypy tests`) and the tests before pushing.
- Test a theory by generating a mission or running a turn on one of Reid's saves,
  not by reasoning alone.
- Answer DCS and Retribution questions from the code and data files, not from
  memory. Search the web if those don't settle it.
- After a mission, check the DCS log, state.json and the Retribution log before
  Reid accepts the results.

## Writing

- Use plain, professional language in comments, docstrings, commit messages and
  pull request descriptions.
- Changelog entries: one or two short lines each, no line breaks, with separate
  sections for features and fixes.
- Anything public (commits, pull requests, changelog) is written for any reader:
  no messages to Reid and no stories about test campaigns.

## Setting up on Reid's PC

This repository is worked on with Claude Code on Reid's Windows PC. The first
session sets it up; check each step and skip what is already done:

1. Python 3.11 (`py -3.11 --version`). If missing, install it with
   `winget install Python.Python.3.11` after asking Reid.
2. `py -3.11 -m venv venv`, then `venv\Scripts\python -m pip install -r requirements.txt`
   (the same steps CI runs).
3. Node.js 24 (`node --version`) for the map in `client/`: `cd client`, `npm ci`,
   `npm run build`. Only needed for `npm test` and for running the app from source.
4. Check `git config user.name` / `user.email` are set before the first commit;
   ask Reid for the values rather than inventing them.

Commands, from the repository folder:

- Format and type-check: `venv\Scripts\black game tests qt_ui`,
  `venv\Scripts\mypy game`, `venv\Scripts\mypy tests`
- Tests: `venv\Scripts\pytest tests` (map: `cd client` then `npm test`)
- Run the app from source: `venv\Scripts\python qt_ui\main.py`
- Generate a mission from a save:
  `venv\Scripts\python tools\dev\generate_mission.py SAVE OUT.miz [--next-turn]`

## Reid's files on this PC

- Installed build (what Reid plays): `C:\Users\Reid\Desktop\dcs-escalation`, started
  by the "DCS Escalation" desktop shortcut (`escalation_main.exe`). To install a new
  build: download the Build run's artifact, unzip it (the download holds another
  zip), rename the old folder to `dcs-escalation-previous`, put the new
  `dcs-escalation` folder in its place and copy `kneeboards` and `logs` across.
  Check the app is closed first.
- Saves: `C:\Users\Reid\Saved Games\DCS\Retribution\Saves`
- Mission results: `C:\Users\Reid\Saved Games\DCS\Missions\state.json`
- DCS log: `C:\Users\Reid\Saved Games\DCS\Logs\dcs.log`
- DCS-ATC settings: `C:\Users\Reid\Saved Games\DCS-ATC` (`frequencies.jsonc`,
  `config.jsonc`). Read only: Reid maintains these for his group's server.

## Notes

- Background on the fork, past decisions and what has been tested is in
  @docs/claude/fork-notes.md. Keep it up to date when something significant changes.
- GitHub Actions on the fork can get switched off; if pushes don't start a Build
  run, ask Reid to check the Actions tab. Turning Actions back on does not build
  earlier pushes: push again.
- `AGENTS.md` and `REVIEW.md` are Retribution's own rules for agents. Follow them
  for work meant to go upstream (`logistics`, upstream fixes); the personal build
  follows this file.
- GitHub's Windows runners run the full test suite; a build is under the run's
  Artifacts ("dcs-escalation").
