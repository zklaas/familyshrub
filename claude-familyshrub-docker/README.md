# claude-familyshrub-docker

FamilyShrub's own copy of claude-docker: Claude Code in a locked-down Docker container, used by
**Person ▸ Research with Claude…**. Forked 2026-11-28 and maintained here; it does not depend on any
other claude-docker install. It has its own images (`claude-familyshrub-docker:latest`,
`claude-familyshrub-docker-proxy:latest`), settings (`~/.config/claude-familyshrub-docker`), sign-in,
sessions and held memory (`~/.local/share/claude-familyshrub-docker`).

What a session can do: read its launch folder (a research folder), write only the folder given with
`--write` (`out/`), reach only Anthropic and the hosts given with `--allow-host` (through a proxy
container), under a policy it cannot change (no hooks, no MCP servers, no connectors). Web search runs
at Anthropic; opening a page needs its host on the list.

    bash install.sh                        # install the launcher and build files
    claude-familyshrub-docker --rebuild    # build the two images (FamilyShrub's first research does this)
    claude-familyshrub-docker --selftest   # check each protection (32 checks)
    claude-familyshrub-docker --help       # everything else

Changes from the original: names and paths, FamilyShrub's window class and icon, windows fitted to
small screens, the Claude terminal started once (GNOME on Wayland shows a window twice), the self-test
uses www.wikitree.com as its allowed host, and the image no longer installs python3-openpyxl.
