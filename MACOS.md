# FamilyShrub on macOS

## What you need

- **Python 3.10 or newer**, from [python.org](https://www.python.org/downloads/macos/) or Homebrew
  (`brew install python@3.13`).
- **For Research with Claude only — Docker Desktop**, in which Claude runs inside a locked-down
  container: from [docker.com](https://docs.docker.com/desktop/setup/install/mac-install/) or Homebrew
  (`brew install --cask docker`). Open it once after installing, so it can finish setting up.
- **For Research with Claude only — a Claude account** (Pro, Max, Team or Enterprise).
- **This FamilyShrub folder**, copied anywhere you like, for example `Documents/FamilyShrub-app`
  (without git: **Code ▸ Download ZIP** on the project's GitHub page, then unzip it).

## Install

In **Terminal**, go to the FamilyShrub folder and run:

```
bash install-macos.sh
```

It doesn't need administrator rights. It installs PyQt6 into a `.venv` folder inside FamilyShrub,
adds a `familyshrub` command in `~/.local/bin`, installs `claude-familyshrub-docker` (the container
Claude runs in for Research with Claude) beside it, and puts **FamilyShrub** in `~/Applications`, so it
opens from Launchpad, Spotlight or the Dock. Everything except Research with Claude works without Docker.

## First start

Open FamilyShrub from Launchpad, or type `familyshrub` in Terminal. Your tree starts empty in
`Documents/FamilyShrub/family.ged`. **File ▸ Open** opens any other GEDCOM file (from Gramps,
RootsMagic, Ancestry, FamilySearch…), and **File ▸ Add people from another GEDCOM** merges one into
your tree.

- **Where things are kept:** your tree in `Documents/FamilyShrub` (the previous version beside it as
  `.bak`), settings in `~/Library/Application Support/FamilyShrub`.
- **WikiTree** search, import and *Check everyone against WikiTree* work as on Linux.
- **Research with Claude** (Person ▸ Research with Claude…) opens Claude in a **Terminal** window,
  inside FamilyShrub's locked-down Docker container. The first time, macOS asks whether FamilyShrub may
  control Terminal: allow it. Docker Desktop has to be running; start it first if it isn't. The first
  research builds Claude's container, which takes a few minutes. Close it by typing `/exit`.
- **Signing in to Claude:** *Sign in to Claude…* in the research window shows a sign-in link and a box
  for the code the page gives you, the same three steps as on Linux. The sign-in is saved for
  FamilyShrub only, with the container's settings, in
  `~/Library/Application Support/claude-familyshrub-docker`.
- **First launch warning:** if macOS says the app can't be checked, right-click FamilyShrub in
  Applications and choose **Open**.

## From the command line

```
familyshrub                   your last tree
familyshrub some-file.ged     open a particular file
familyshrub --check           run the built-in checks (add --online to try the live WikiTree API)
claude-familyshrub-docker --selftest
                              check the container's protections one by one (needs Docker Desktop)
```

If something doesn't work, please write to zklaastest-testing@yahoo.com.
