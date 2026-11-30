"""Load a JSON rule configuration that turns rules on or off and changes their severity.

File format:
    {"rules": {"QTY005": {"severity": "error"}, "DUP001": {"enabled": false}}}
"""
import json

from .validator import RULES

SEVERITIES = ("error", "warning")


def load_config(path):
    """Return {rule ID: (enabled, severity)} for every rule. Raise ValueError for a bad file."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: not valid JSON: {exc}") from exc
    return parse_config(data, str(path))


def parse_config(data, name="config"):
    if not isinstance(data, dict) or not isinstance(data.get("rules", {}), dict):
        raise ValueError(f"{name}: expected an object with a 'rules' object")
    config = {rule: (True, severity) for rule, (severity, _) in RULES.items()}
    for rule, entry in data.get("rules", {}).items():
        if rule not in RULES:
            raise ValueError(f"{name}: unknown rule ID '{rule}'")
        if not isinstance(entry, dict) or set(entry) - {"enabled", "severity"}:
            raise ValueError(f"{name}: rule {rule} allows only 'enabled' and 'severity'")
        enabled, severity = config[rule]
        enabled = entry.get("enabled", enabled)
        severity = entry.get("severity", severity)
        if not isinstance(enabled, bool):
            raise ValueError(f"{name}: rule {rule} 'enabled' must be true or false")
        if severity not in SEVERITIES:
            raise ValueError(f"{name}: rule {rule} severity must be 'error' or 'warning'")
        config[rule] = (enabled, severity)
    return config
