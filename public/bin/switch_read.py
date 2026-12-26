import os
import json

MODES = ("observe", "active", "silent", "orchestrator")


def read_switch(home: str) -> tuple:
    path = os.path.join(home, "preferences.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return (True, "active")

    if not isinstance(doc, dict):
        return (True, "active")

    if "switch" not in doc:
        return (True, "active")

    switch = doc["switch"]
    if not isinstance(switch, dict):
        return (True, "active")

    if "enabled" not in switch or not isinstance(switch["enabled"], bool):
        return (True, "active")

    if "mode" not in switch or switch["mode"] not in MODES:
        return (True, "active")

    return (switch["enabled"], switch["mode"])
