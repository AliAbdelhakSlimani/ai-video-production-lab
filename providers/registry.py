"""Chooses a provider and enforces the free-only rule in one place."""
import importlib

from videolab.errors import LabError, ProviderBlocked
from videolab.store import read_json

RANK = {"free": 0, "free_tier": 1, "paid": 2}


def load_config(root):
    return read_json(root / "config" / "providers.json")


def gate(name, entry, policy, cost_class):
    """Raise unless policy allows this provider. Unknown cost counts as paid."""
    if cost_class not in RANK:
        cost_class = "paid"
    if cost_class == "paid" and policy.get("free_only", True):
        raise ProviderBlocked(f"{name} costs money and the free-only rule is on")
    if not entry.get("enabled", False):
        raise ProviderBlocked(f"{name} is disabled in config/providers.json")
    if cost_class != "free" and not entry.get("user_approval"):
        raise ProviderBlocked(f"{name} needs the user's approval recorded in user_approval first")


def get(root, name, kind):
    config = load_config(root)
    entry = config.get("providers", {}).get(name)
    if entry is None:
        raise LabError(f"Unknown provider {name!r}")
    policy = config.get("policy", {})
    gate(name, entry, policy, entry.get("cost_class"))
    if not entry.get("adapter"):
        raise ProviderBlocked(f"{name} has no adapter yet")
    module, cls = entry["adapter"].split(":")
    provider_class = getattr(importlib.import_module(module), cls)
    # The adapter's own claim counts too, so a wrong label in config cannot unlock a paid tool.
    gate(name, entry, policy, provider_class.cost_class)
    if provider_class.kind != kind:
        raise LabError(f"{name} makes {provider_class.kind}, not {kind}")
    provider = provider_class(entry.get("options"))
    provider.root = root
    return provider


def probe(root, name):
    """Connection test for a provider that may still be disabled. It can only call check()."""
    entry = load_config(root)["providers"].get(name)
    if not entry or not entry.get("adapter"):
        raise LabError(f"{name!r} has no adapter to test")
    module, cls = entry["adapter"].split(":")
    provider = getattr(importlib.import_module(module), cls)(entry.get("options"))
    provider.root = root
    ready, message = provider.check()
    return {"name": name, "enabled": entry["enabled"], "approved": bool(entry.get("user_approval")),
            "ready": ready, "status": message}


def report(root):
    config, rows = load_config(root), []
    for name, entry in config["providers"].items():
        row = {"name": name, **{k: entry.get(k) for k in
               ("cost_class", "cost", "limits", "auth", "runs_on", "notes")}}
        try:
            adapter = entry.get("adapter")
            kind = adapter and getattr(importlib.import_module(adapter.split(":")[0]),
                                       adapter.split(":")[1]).kind
            ready, message = get(root, name, kind).check()
        except LabError as e:
            ready, message = False, str(e)
        rows.append({**row, "ready": ready, "status": message})
    return rows
