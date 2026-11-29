# FamilyShrub on Windows

## What you need

- **Python 3.10 or newer.** If you don't have it, type this in **PowerShell**:
  `winget install --id Python.Python.3.13 -e --scope user`
- **This FamilyShrub folder**, copied anywhere you like, for example `Documents\FamilyShrub-app`
  (without git: **Code ▸ Download ZIP** on the project's GitHub page, then unzip it).

## Install

In **PowerShell**, go to the FamilyShrub folder and run:

```
powershell -ExecutionPolicy Bypass -File install.ps1
```

It doesn't need administrator rights. It installs PyQt6 into a `.venv` folder inside FamilyShrub,
adds a `familyshrub` command, and puts **FamilyShrub** in the Start menu.

## First start

Open FamilyShrub from the Start menu, or type `familyshrub` in a **new** PowerShell or Command Prompt
window. Your tree starts empty in `Documents\FamilyShrub\family.ged`. **File ▸ Open** opens any other
GEDCOM file (from Gramps, RootsMagic, Ancestry, FamilySearch…), and **File ▸ Add people from another
GEDCOM** merges one into your tree.

- **Where things are kept:** your tree in `Documents\FamilyShrub` (the previous version beside it as
  `.bak`), settings in `%APPDATA%\FamilyShrub`.
- **WikiTree** search, import and *Check everyone against WikiTree* work as on Linux.
- **Research with Claude** runs on Linux only: it opens Claude inside a locked-down Docker container in
  a Linux terminal window. Findings from a research done on Linux can be reviewed on Windows
  (**Person ▸ Claude's findings…**) when the `research` folder is copied beside your family file.

## From the command line

```
familyshrub                   your last tree
familyshrub some-file.ged     open a particular file
familyshrub --check           run the built-in checks (add --online to try the live WikiTree API)
```

If something doesn't work, please write to zklaastest-testing@yahoo.com.
