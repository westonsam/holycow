"""Registry and motion-loader regression tests, without downloads or ML packages."""
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from model_runtime import ModelRegistry, ModelSpec, create_registry
from model_runtime.adapters.motion import load_pose, load_segmentation
from model_runtime.registry import ModelContext
import motion_pipeline


class RegistryTests(unittest.TestCase):
    def test_catalog_does_not_import_frameworks(self):
        source = '''
import sys
from model_runtime import create_registry
assert len(create_registry().list()) == 2
assert not {'torch', 'ultralytics', 'rtmlib', 'onnxruntime'} & sys.modules.keys()
'''
        subprocess.run([sys.executable, '-c', source],
                       cwd=Path(__file__).resolve().parent, check=True)

    def test_new_model_configuration_and_task_filter(self):
        registry = ModelRegistry(Path('/artifacts'))
        loader = Mock(return_value=object())
        spec = ModelSpec('cow-face-v1', 'embedding', '1', 'Test adapter')
        registry.register(spec, loader)
        self.assertEqual(registry.list('embedding'), (spec,))
        self.assertEqual(registry.list('pose'), ())
        loaded = registry.load('cow-face-v1', task='embedding', device='cuda',
                               options={'size': 224})
        self.assertIs(loaded, loader.return_value)
        context = loader.call_args.args[0]
        self.assertEqual((context.root, context.device, context.options),
                         (Path('/artifacts'), 'cuda', {'size': 224}))
        with self.assertRaisesRegex(ValueError, 'already registered'):
            registry.register(spec, loader)

    def test_invalid_selection_never_loads(self):
        registry = create_registry()
        with self.assertRaisesRegex(ValueError, 'Unknown model'):
            registry.load('not-installed')
        with self.assertRaisesRegex(ValueError, 'provides segmentation'):
            registry.load('yolo11n-seg', task='embedding')

    def test_motion_adapters_preserve_paths_and_pose_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cache = root / 'models' / 'motion'
            cache.mkdir(parents=True)
            (cache / 'vitpose-s-apt36k.onnx').touch()
            yolo, pose = Mock(), Mock()
            with patch.dict(sys.modules, {
                'ultralytics': types.SimpleNamespace(YOLO=yolo),
                'rtmlib': types.SimpleNamespace(ViTPose=pose),
            }), patch.dict('os.environ'), patch('urllib.request.urlretrieve') as download:
                load_segmentation(ModelContext(root))
                load_pose(ModelContext(root))
                download.assert_not_called()
            yolo.assert_called_once_with(str(cache / 'yolo11n-seg.pt'))
            pose.assert_called_once_with(str(cache / 'vitpose-s-apt36k.onnx'),
                model_input_size=(192, 256), backend='onnxruntime',
                device='cpu', to_openpose=False)

    def test_motion_compatibility_loader_uses_both_task_slots(self):
        registry = Mock()
        registry.load.side_effect = ['detector', 'pose']
        with patch.object(motion_pipeline, 'create_registry', return_value=registry):
            self.assertEqual(motion_pipeline.models(), ('detector', 'pose'))
        self.assertEqual(registry.load.call_args_list,
                         [unittest.mock.call('yolo11n-seg', task='segmentation'),
                          unittest.mock.call('vitpose-s-apt36k', task='pose')])


if __name__ == '__main__':
    unittest.main()
