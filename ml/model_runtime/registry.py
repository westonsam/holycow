"""Framework-independent model catalog and explicit runtime configuration."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping


@dataclass(frozen=True)
class ModelSpec:
    id: str
    task: str
    version: str
    description: str


@dataclass(frozen=True)
class ModelContext:
    root: Path
    device: str = 'cpu'
    options: Mapping[str, Any] = field(default_factory=dict)


Loader = Callable[[ModelContext], Any]


class ModelRegistry:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._entries: dict[str, tuple[ModelSpec, Loader]] = {}

    def register(self, spec: ModelSpec, loader: Loader) -> None:
        if not spec.id or not spec.task or not spec.version:
            raise ValueError('Models require an ID, task and version')
        if spec.id in self._entries:
            raise ValueError(f'Model already registered: {spec.id}')
        self._entries[spec.id] = (spec, loader)

    def list(self, task: str | None = None) -> tuple[ModelSpec, ...]:
        return tuple(spec for spec, _ in self._entries.values()
                     if task is None or spec.task == task)

    def load(self, model_id: str, *, task: str | None = None,
             device: str = 'cpu', options: Mapping[str, Any] | None = None) -> Any:
        try:
            spec, loader = self._entries[model_id]
        except KeyError:
            raise ValueError(f'Unknown model: {model_id}. Available: '
                             + ', '.join(self._entries)) from None
        if task is not None and spec.task != task:
            raise ValueError(f'{model_id} provides {spec.task}, not {task}')
        # Callers own model lifetime. No global GPU memory or cross-job cache.
        return loader(ModelContext(self.root, device, dict(options or {})))
