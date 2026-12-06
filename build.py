"""Package Station Mix for a static AudioMuse-AI plugin catalog."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent
PLUGIN = ROOT / 'plugins/StationMix'
DESCRIPTOR = PLUGIN / 'plugin.json'
RAW = 'https://raw.githubusercontent.com/nguyentn1197/audiomuse-ai-station-mix-plugin/refs/heads/main'


def checksum(path):
    return hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()


def build(check):
    manifest = json.loads(DESCRIPTOR.read_text())
    out = ROOT / 'dist'
    out.mkdir(exist_ok=True)
    for i, release in enumerate(manifest['versions']):
        name = f"{manifest['id']}-{release['version']}.zip"
        bundle = out / name
        url = f'{RAW}/dist/{name}'
        if release.get('checksum'):
            if not bundle.is_file() or checksum(bundle) != release['checksum'] or release.get('sourceUrl') != url:
                raise SystemExit(f'Published package does not match metadata: {name}')
            if i == 0 and not check:
                raise SystemExit('Newest release is already published; add a new version first')
        elif i != 0:
            raise SystemExit(f'Historical release has no checksum: {name}')
        elif not check:
            if bundle.exists():
                raise SystemExit(f'Refusing to overwrite {name}')
            with ZipFile(bundle, 'x') as zf:
                for file in sorted(PLUGIN.rglob('*')):
                    rel = file.relative_to(PLUGIN)
                    if file.is_file() and file.suffix in ('.py', '.html') and '__pycache__' not in rel.parts:
                        zf.writestr(ZipInfo(rel.as_posix()), file.read_bytes(), ZIP_DEFLATED)
            release.update(sourceUrl=url, checksum=checksum(bundle))
    catalog = {'plugins': [{k: manifest[k] for k in ('id', 'name', 'author', 'description')}
                           | {'pluginUrl': f'{RAW}/plugins/StationMix/plugin.json'}]}
    catalog_text = json.dumps(catalog, indent=2) + '\n'
    if check:
        if (ROOT / 'manifest.json').read_text() != catalog_text:
            raise SystemExit('Root manifest does not match plugin descriptor')
    else:
        DESCRIPTOR.write_text(json.dumps(manifest, indent=2) + '\n')
        (ROOT / 'manifest.json').write_text(catalog_text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    build(parser.parse_args().check)
