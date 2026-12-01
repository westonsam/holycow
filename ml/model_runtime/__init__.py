"""Lazy model loading; importing this package never imports ML frameworks."""
from .registry import ModelRegistry, ModelSpec
from .catalog import create_registry

__all__ = ['ModelRegistry', 'ModelSpec', 'create_registry']
