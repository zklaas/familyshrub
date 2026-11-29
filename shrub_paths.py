"""Where FamilyShrub keeps its settings and, by default, your family file (per OS)."""
import json
import os
import sys

APP = "FamilyShrub"


def config_dir():
    if os.environ.get("FAMILYSHRUB_CONFIG"):           # the checks use a throwaway folder
        return os.environ["FAMILYSHRUB_CONFIG"]
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~\\AppData\\Roaming")
        return os.path.join(base, APP)
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/" + APP)
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "familyshrub")


def documents_dir():
    d = os.path.expanduser("~/Documents")
    return os.path.join(d if os.path.isdir(d) else os.path.expanduser("~"), APP)


def default_file():
    return os.path.join(documents_dir(), "family.ged")


def settings_path():
    return os.path.join(config_dir(), "settings.json")


def load_settings():
    try:
        with open(settings_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_settings(s):
    os.makedirs(config_dir(), exist_ok=True)
    tmp = settings_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=2)
    os.replace(tmp, settings_path())
