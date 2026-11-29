# FamilyShrub on macOS

## What you need

- **Python 3.10 or newer**, from [python.org](https://www.python.org/downloads/macos/) or Homebrew
  (`brew install python@3.13`).
- **This FamilyShrub folder**, copied anywhere you like, for example `Documents/FamilyShrub-app`
  (without git: **Code ▸ Download ZIP** on the project's GitHub page, then unzip it).

## Install

In **Terminal**, go to the FamilyShrub folder and run:

```
bash install-macos.sh
```

It doesn't need administrator rights. It installs PyQt6 into a `.venv` folder inside FamilyShrub,
adds a `familyshrub` command in `~/.local/bin`, and puts **FamilyShrub** in `~/Applications`, so it
opens from Launchpad, Spotlight or the Dock.

## First start

Open FamilyShrub from Launchpad, or type `familyshrub` in Terminal. Your tree starts empty in
`Documents/FamilyShrub/family.ged`. **File ▸ Open** opens any other GEDCOM file (from Gramps,
RootsMagic, Ancestry, FamilySearch…), and **File ▸ Add people from another GEDCOM** merges one into
your tree.

- **Where things are kept:** your tree in `Documents/FamilyShrub` (the previous version beside it as
  `.bak`), settings in `~/Library/Application Support/FamilyShrub`.
- **WikiTree** search, import and *Check everyone against WikiTree* work as on Linux.
- **Research with Claude** runs on Linux only: it opens Claude inside a locked-down Docker container in
  a Linux terminal window. Findings from a research done on Linux can be reviewed on a Mac
  (**Person ▸ Claude's findings…**) when the `research` folder is copied beside your family file.
- **First launch warning:** if macOS says the app can't be checked, right-click FamilyShrub in
  Applications and choose **Open**.

## From the command line

```
familyshrub                   your last tree
familyshrub some-file.ged     open a particular file
familyshrub --check           run the built-in checks (add --online to try the live WikiTree API)
```

If something doesn't work, please write to zklaastest-testing@yahoo.com.
