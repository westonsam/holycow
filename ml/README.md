# Machine learning workflows

## Model organization

`model_runtime/` owns the model catalog and lazy adapters. Pipelines own frame
processing, tracking, and output formatting; model weights stay in ignored
`models/` folders. Existing script entry points and artifact paths still work.

```text
ml/
  model_runtime/
    registry.py          Model metadata, task validation, runtime context
    catalog.py           Supported models and their loader functions
    adapters/            Framework-specific initialization (currently motion.py)
  motion_pipeline.py     Segmentation + pose + temporary tracking workflow
  motion_tracking.py     Short-term track association
  face-identification/   Recommended architecture and implementation checklist
  models/                Ignored downloaded/trained weights, grouped by workflow
  top-view/              Earlier scene-specific segmentation workflow
  side-view/             Pose-training notebook and instructions
```

From the repository root, inspect the catalog without loading models or downloading:

```powershell
python -m ml.model_runtime
python -m unittest discover -s ml -p 'test_*.py'
```

To add a model:

1. Add a loader in `model_runtime/adapters/`. Import optional ML frameworks
   inside the loader, so unrelated workflows need not install them. The loader
   takes a `ModelContext` (`root`, `device`, `options`) and returns the model.
2. Register a unique `ModelSpec` and loader in `catalog.py`. Use a new ID/version
   for incompatible weights or preprocessing. Record weight source, checksum,
   license, preprocessing, and output shapes in that model's documentation.
3. Select it in a pipeline with `registry.load(id, task=...)`. Task checks prevent
   selecting a pose model for an embedding slot. Models within a task must also
   implement the calling pipeline's API; the registry does not convert tensors
   or standardize predictions. Wrap differing APIs in the adapter.
4. Keep weights under `models/<workflow>/`; put large datasets in `data/`.
   Add optional dependencies to a workflow-specific requirements file and add
   adapter/preprocessing tests before using the model in the dashboard.
5. For hosted inference, update the deployment's explicit weight allowlist and
   dependencies. Python adapter files are included by the source packager and
   Dockerfile. Deployments still require a rebuild.

The catalog currently includes only the active motion models. Legacy workflows
remain standalone until explicitly adapted. No face model is installed or
enabled yet; see [the face identification plan](face-identification/README.md).

## Active dashboard motion demo

The active pipeline is documented in [DEMO.md](../DEMO.md).
`motion_pipeline.py` adapts the supplied Streamlit prototype into timestamped
YOLO segmentation and ViTPose results for the dashboard. `motion_tracking.py`
retains its short-term IoU tracker. The original source is preserved in
`reference/herd_motion_streamlit.py`.

The dashboard launcher continues to use `ml/demo_service.py` and the motion
assets at `ml/motion-demo-assets/`. Install its dependencies from
`ml/requirements.txt`. The displayed scores are illustrative, not measured gait
or lameness scores.

## Top-view segmentation

For the earlier scene-specific cow segmentation demo, setup, and inference
instructions, see [top-view/README.md](top-view/README.md). Its service, model
files and saved predictions live separately under `top-view/` and are not
selected by the dashboard launcher.

## Side-view pose training

For the cattle pose training workflow, see [side-view/README.md](side-view/README.md)
and [cattle_keypoint_detection.ipynb](side-view/cattle_keypoint_detection.ipynb).
It uses the reference livestock dataset and the Python 3.11/PyTorch environment.
