"""Build an allowlisted, credential-free source archive for Cloud Shell upload."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    assets = {
        'motion/playback.mp4':('ml/motion-demo-assets/playback.mp4','video/mp4'),
        'motion/reference.mp4':('ml/motion-demo-assets/reference.mp4','video/mp4'),
        'motion/manifest.json':('ml/motion-demo-assets/manifest.json','application/json'),
        'motion/prepared.json':('ml/motion-demo-assets/prepared.json','application/json'),
        'telegram/demo-scene.mp4':('backend/evidence/demo-scene.mp4','video/mp4'),
        'telegram/manifest.json':('backend/evidence/manifest.json','application/json'),
    }
    # Ship only the synthetic entry, never other operator-registered evidence.
    evidence = json.loads((ROOT/'backend/evidence/manifest.json').read_text())['demo-scene']
    if not evidence.get('simulationOnly') or evidence.get('file')!='demo-scene.mp4':
        raise ValueError('Only registered synthetic demo evidence may be packaged')
    blobs = {key:(json.dumps({'demo-scene':evidence}).encode() if key=='telegram/manifest.json' else (ROOT/path).read_bytes())
             for key,(path,mime) in assets.items()}
    manifest = {key:{'sha256':hashlib.sha256(blobs[key]).hexdigest(),'size':len(blobs[key]),'type':mime}
                for key,(path,mime) in assets.items()}
    (ROOT/'deploy/google/assets.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    files = list((ROOT/'backend').glob('*.py'))+[ROOT/'backend/requirements.lock',ROOT/'backend/data/demo-herd.json']
    files += [ROOT/'ml'/name for name in ('demo_service.py','motion_pipeline.py','motion_tracking.py')]
    files += sorted((ROOT/'ml/model_runtime').rglob('*.py'))
    files += [ROOT/'ml/models/motion'/name for name in ('vitpose-s-apt36k.onnx','yolo11n-seg.pt')]
    files += [p for p in (ROOT/'deploy/google').iterdir() if p.is_file() and (p.suffix in ('.py','.sh','.md','.json','.yaml','.in') or p.name=='Dockerfile')]
    output = ROOT/'outputs/holycow-google.zip'
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in files:
            bundle.write(path,'holycow-google/'+path.relative_to(ROOT).as_posix())
        for key, data in blobs.items():
            bundle.writestr('holycow-google/deploy/google/upload/'+key,data)
        bundle.writestr('holycow-google/.gcloudignore',
            '.git\n.env\n.env.*\n**/.env\n**/.env.*\n**/__pycache__/\n**/*.pyc\ndeploy/google/upload/\noutputs/\n')
    print(str(output))
    print(f'{output.stat().st_size/1024/1024:.1f} MiB; explicit source/assets allowlist; no environment or credential files')


if __name__=='__main__':
    main()
