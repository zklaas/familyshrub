# FamilyShrub on Windows

## What you need

- **Python 3.10 or newer.** If you don't have it, type this in **PowerShell**:
  `winget install --id Python.Python.3.13 -e --scope user`
- **For Research with Claude only — Docker Desktop**, in which Claude runs inside a locked-down
  container. In **PowerShell**: `winget install --id Docker.DockerDesktop -e`, or download it from
  [docker.com](https://docs.docker.com/desktop/setup/install/windows-install/).
- **For Research with Claude only — WSL2** (the Windows Subsystem for Linux, version 2). **Docker
  Desktop on Windows depends on it**: Docker's containers run inside WSL2. Docker Desktop's installer
  sets it up; if it doesn't, type `wsl --install` in PowerShell and restart Windows. WSL2 needs
  Windows 10 (version 22H2) or Windows 11, with virtualization switched on.
- **For Research with Claude only — a Claude account** (Pro, Max, Team or Enterprise).
- **This FamilyShrub folder**, copied anywhere you like, for example `Documents\FamilyShrub-app`
  (without git: **Code ▸ Download ZIP** on the project's GitHub page, then unzip it).

## Install

In **PowerShell**, go to the FamilyShrub folder and run:

```
powershell -ExecutionPolicy Bypass -File install.ps1
```

It doesn't need administrator rights. It installs PyQt6 into a `.venv` folder inside FamilyShrub,
adds a `familyshrub` command, installs `claude-familyshrub-docker` (the container Claude runs in for
Research with Claude), and puts **FamilyShrub** in the Start menu. At the end it says whether Docker
Desktop and WSL2 are still missing. Everything except Research with Claude works without them.

## First start

Open FamilyShrub from the Start menu, or type `familyshrub` in a **new** PowerShell or Command Prompt
window. Your tree starts empty in `Documents\FamilyShrub\family.ged`. **File ▸ Open** opens any other
GEDCOM file (from Gramps, RootsMagic, Ancestry, FamilySearch…), and **File ▸ Add people from another
GEDCOM** merges one into your tree.

- **Where things are kept:** your tree in `Documents\FamilyShrub` (the previous version beside it as
  `.bak`), settings in `%APPDATA%\FamilyShrub`.
- **WikiTree** search, import and *Check everyone against WikiTree* work as on Linux.
- **Research with Claude** (Person ▸ Research with Claude…) opens Claude in a console window of its own,
  inside FamilyShrub's locked-down Docker container. Docker Desktop has to be running; start it first
  if it isn't. The first research builds Claude's container, which takes a few minutes. Close the
  window by typing `/exit` in it.
- **Signing in to Claude:** *Sign in to Claude…* in the research window opens a Claude window. In it,
  press Enter to choose your Claude account, open the link it shows in your browser, approve, paste
  the code the page gives you back into the Claude window, press Enter, then type `/exit` and press
  Enter. The sign-in is saved for FamilyShrub only.
- **The container's sign-in and settings** are kept in `%APPDATA%\claude-familyshrub-docker` and
  `%LOCALAPPDATA%\claude-familyshrub-docker`.
- If Docker Desktop reports a WSL problem, type `wsl --update` in PowerShell and start it again.

## From the command line

```
familyshrub                   your last tree
familyshrub some-file.ged     open a particular file
familyshrub --check           run the built-in checks (add --online to try the live WikiTree API)
claude-familyshrub-docker --selftest
                              check the container's protections one by one (needs Docker Desktop)
```

If something doesn't work, please write to zklaastest-testing@yahoo.com.
