"""Register supported adapters here; keep untrained models out of the catalog."""
from pathlib import Path
from .registry import ModelRegistry, ModelSpec
from .adapters.motion import load_pose, load_segmentation


def create_registry(root: Path | None = None) -> ModelRegistry:
    registry = ModelRegistry(root if root is not None else Path(__file__).resolve().parents[1])
    registry.register(ModelSpec(
        'yolo11n-seg', 'segmentation', 'yolo11n', 'COCO cattle segmentation'),
        load_segmentation)
    registry.register(ModelSpec(
        'vitpose-s-apt36k', 'pose', 'apt36k', '17-keypoint animal pose'),
        load_pose)
    return registry
