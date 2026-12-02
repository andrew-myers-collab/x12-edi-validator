"""Load a JSON rule configuration that turns rules on or off and changes their severity.

File format:
    {"rules": {"QTY005": {"severity": "error"}, "DUP001": {"enabled": false}},
     "options": {"QTY002": {"mode": "absolute"}, "QTY004": {"count": "item"}}}
"""
import json

from .validator import RULES

SEVERITIES = ("error", "warning")
# Rule ID -> option name -> allowed values.
OPTIONS = {
    "QTY002": {"mode": ("ordered_minus_shipped", "shipped_minus_ordered", "absolute")},
    "QTY004": {"count": ("all", "item")},
}


def load_config(path):
    """Return {rule ID: (enabled, severity)} for every rule. Raise ValueError for a bad file."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: not valid JSON: {exc}") from exc
    return parse_config(data, str(path))


class Config(dict):
    """Rule ID -> (enabled, severity). The options attribute holds the per-rule options."""
    options = {}


def parse_options(data, name):
    """Return {rule ID: {option: value}} after a strict check against OPTIONS."""
    if not isinstance(data, dict):
        raise ValueError(f"{name}: 'options' must be an object")
    options = {}
    for rule, entry in data.items():
        if rule not in OPTIONS:
            raise ValueError(f"{name}: rule '{rule}' has no options")
        if not isinstance(entry, dict) or set(entry) - set(OPTIONS[rule]):
            raise ValueError(f"{name}: rule {rule} allows only the options {sorted(OPTIONS[rule])}")
        for key, value in entry.items():
            if value not in OPTIONS[rule][key]:
                raise ValueError(f"{name}: rule {rule} option '{key}' must be one of {list(OPTIONS[rule][key])}")
        options[rule] = dict(entry)
    return options


def parse_config(data, name="config"):
    if not isinstance(data, dict) or not isinstance(data.get("rules", {}), dict):
        raise ValueError(f"{name}: expected an object with a 'rules' object")
    config = Config({rule: (True, severity) for rule, (severity, _) in RULES.items()})
    config.options = parse_options(data.get("options", {}), name)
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
