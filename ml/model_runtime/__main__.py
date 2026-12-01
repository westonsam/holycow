"""Inspect available models without loading frameworks or downloading weights."""
import json
from dataclasses import asdict
from .catalog import create_registry

print(json.dumps([asdict(spec) for spec in create_registry().list()], indent=2))
