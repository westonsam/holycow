"""Existing motion models, preserving their artifact paths and CPU defaults."""
import os
from pathlib import Path
from ..registry import ModelContext

POSE_URL = 'https://huggingface.co/JunkyByte/easy_ViTPose/resolve/main/onnx/apt36k/vitpose-s-apt36k.onnx'


def _cache(context: ModelContext) -> Path:
    cache = context.root / 'models' / 'motion'
    cache.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('YOLO_CONFIG_DIR', str(context.root / 'work' / 'yolo-config'))
    os.environ.setdefault('TORCH_HOME', str(cache))
    return cache


def load_segmentation(context: ModelContext):
    cache = _cache(context)
    from ultralytics import YOLO
    return YOLO(str(cache / 'yolo11n-seg.pt'))


def load_pose(context: ModelContext):
    cache = _cache(context)
    from rtmlib import ViTPose
    pose_path = cache / 'vitpose-s-apt36k.onnx'
    if not pose_path.exists():
        from urllib.request import urlretrieve
        # Unique temporary files permit independent inference workers.
        import tempfile
        with tempfile.NamedTemporaryFile(dir=cache, suffix='.downloading', delete=False) as file:
            temporary = Path(file.name)
        try:
            print('Downloading APT-36K pose weights...', flush=True)
            urlretrieve(POSE_URL, temporary)
            temporary.replace(pose_path)
        finally:
            temporary.unlink(missing_ok=True)
    return ViTPose(str(pose_path), model_input_size=(192, 256),
                   backend='onnxruntime', device=context.device, to_openpose=False)
