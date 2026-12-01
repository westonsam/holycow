# Cow face identification

Status: recommended architecture; no face detector, trained identity weights,
enrollment gallery, or dashboard identity integration is installed yet.

## Recommended first model

Use a cattle-face detector followed by **ConvNeXt-Tiny trained with ArcFace**
to produce normalized embeddings. ArcFace is a training loss; inference uses
the backbone's embeddings and cosine similarity against an enrolled gallery.
Start with a YOLO11n face detector fine-tuned on cow-face boxes to fit the
existing YOLO stack. The current COCO segmentation model detects cow bodies,
not cow faces, and cannot provide individual identities.

This is a starting architecture to validate on our herd, not an accuracy
guarantee. The [CattleFaceMuzzle reference implementation](https://github.com/asaygili/CattleFaceMuzzle)
provides ConvNeXt-Tiny/ArcFace training and evaluation with unknown animals.
Its dataset capture conditions differ from free-moving/drone footage.
[ReCowGnition](https://github.com/marcohuber/recowgnition) provides a realistic
cow-face benchmark and a face/muzzle detector by request; its dataset has
non-commercial access terms and its recognition weights are not provided.

## Pipeline boundary

```text
frame -> face detector -> quality/pose check -> aligned face crop
      -> embedding model -> enrolled gallery -> cow ID or unknown
```

Add separate `face-detection` and `embedding` adapters under
`model_runtime/adapters/`, then register only adapters with usable weights.
Keep face preprocessing with the embedding adapter: crop/alignment rules,
RGB conversion, input size, normalization, and output dimension must match
training exactly. Store artifacts under `models/face-identification/<version>/`.
Keep training dependencies separate from the current inference requirements.

The future identification pipeline should accept a detector and embedder by
injection, as the motion pipeline already accepts models. It should output
the face box, cow ID (nullable), similarity, model version, and gallery version.
Cosine similarity is not a calibrated probability.

## Data and validation before enabling identities

- Collect labeled enrollment and query images per cow across different days,
  angles, and lighting. Split capture sessions so neighboring video frames
  cannot leak between training and evaluation.
- Include cows absent from enrollment. Choose an unknown-rejection threshold
  using a development set, freeze it, then measure false accepts, false rejects,
  and identification accuracy on held-out sessions and unknown animals.
- Version galleries with the exact embedding weights and preprocessing.
  Recompute enrollment embeddings when either changes; do not mix versions.
- Keep temporary tracker IDs separate from persistent cattle-register IDs.
  Confirm matches across multiple good frames before attaching identities.
- Inspect actual face visibility in drone clips first. When faces are too
  small or obscured, return unknown. For predominantly overhead footage,
  evaluate a separate body/coat re-identification workflow instead.

Training/export, gallery persistence, threshold calibration, and application
integration are the next implementation work once labeled herd imagery is available.
