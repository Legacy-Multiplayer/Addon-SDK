"""Attach generated editor definitions and produce LMP release metadata."""
from pathlib import Path
import argparse
import hashlib
import io
import json
import re
import tarfile
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def package(root, output, platform, definitions):
    config = json.loads((root / 'lmp-package.json').read_text(encoding='utf-8'))
    repository, name = config['repository'], config['name']
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repository):
        raise ValueError('Set repository to owner/repository in lmp-package.json')
    matches = list(output.glob(f'{name}-{platform}.zip')) + list(output.glob(f'{name}-{platform}.tar.gz'))
    if len(matches) != 1:
        raise ValueError('Expected one platform archive for ' + name)
    archive = matches[0]
    definition = next(iter(definitions.glob(f'**/{name}.d.lua')), None)
    if definition is None:
        raise ValueError('Generated Lua definitions are missing; build with SDK_GENERATE_LUA=ON')
    data = definition.read_bytes().replace(b'\r\n', b'\n')
    entry = 'definitions/' + name + '.d.lua'
    if archive.suffix == '.zip':
        with zipfile.ZipFile(archive) as source:
            files = {info.filename: source.read(info) for info in source.infolist() if not info.is_dir()}
        files[entry] = data
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as target:
            for filename, content in sorted(files.items()):
                target.writestr(filename, content)
        format_name = 'zip'
    else:
        with tarfile.open(archive, 'r:gz') as source:
            files = {}
            for member in source:
                if member.isfile():
                    files[member.name] = source.extractfile(member).read()
                elif not member.isdir():
                    raise ValueError('Release archives cannot contain links')
        files[entry] = data
        with tarfile.open(archive, 'w:gz') as target:
            for filename, content in sorted(files.items()):
                info = tarfile.TarInfo(filename)
                info.size = len(content)
                info.mode = 0o755 if filename.endswith('.so') else 0o644
                target.addfile(info, io.BytesIO(content))
        format_name = 'tar.gz'
    extension = '.dll' if platform == 'windows-x86' else '.so'
    binaries = [filename for filename in files if Path(filename).name == name + extension]
    if len(binaries) != 1:
        raise ValueError('Expected one native addon binary')
    mappings = [{'from': binaries[0], 'to': 'addons/' + name + extension},
                {'from': entry, 'to': name + '.d.lua', 'kind': 'definition'}]
    for filename in sorted(files):
        pieces = filename.split('/')
        if 'examples' in pieces:
            suffix = '/'.join(pieces[pieces.index('examples') + 1:])
            mappings.append({'from': filename, 'to': f'examples/{name}/{suffix}', 'kind': 'example'})
    checksum = digest(archive.read_bytes())
    (output / (archive.name + '.sha256')).write_text(f'{checksum}  {archive.name}\n', encoding='utf-8')
    fragment = {'schema': 1, 'repository': repository, 'kind': 'addon', 'sdkApi': 1,
                'dependencies': config.get('dependencies', {}), 'definitionSha256': digest(data),
                'artifact': {'platform': platform, 'format': format_name, 'filename': archive.name,
                             'sha256': checksum, 'files': mappings}}
    (output / f'lmp-{platform}.json').write_text(json.dumps(fragment, indent=2) + '\n', encoding='utf-8')
    print('Prepared LMP metadata and definitions for', platform)


def merge(folder, tag):
    if not re.fullmatch(r'v?\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?', tag):
        raise ValueError('Use a release version such as v1.0.1')
    fragments = [json.loads(file.read_text(encoding='utf-8')) for file in sorted(folder.glob('lmp-*.json'))]
    if {part['artifact']['platform'] for part in fragments} != {'windows-x86', 'linux-x86'}:
        raise ValueError('Windows and Linux artifacts must both succeed before releasing')
    reference = fragments[0]
    for part in fragments:
        for key in ('repository', 'kind', 'sdkApi', 'dependencies', 'definitionSha256'):
            if part[key] != reference[key]:
                raise ValueError('Platform metadata/signatures differ: ' + key)
    result = {key: reference[key] for key in ('schema', 'repository', 'kind', 'sdkApi', 'dependencies')}
    result['version'] = tag.removeprefix('v')
    result['artifacts'] = []
    for part in fragments:
        artifact = dict(part['artifact'])
        filename = artifact.pop('filename')
        file = folder / filename
        if digest(file.read_bytes()) != artifact['sha256']:
            raise ValueError('Package checksum mismatch: ' + filename)
        artifact['url'] = f"https://github.com/{result['repository']}/releases/download/{tag}/{filename}"
        result['artifacts'].append(artifact)
    (folder / 'lmp.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--package', type=Path)
    parser.add_argument('--platform', choices=['windows-x86', 'linux-x86'])
    parser.add_argument('--definitions', type=Path, default=Path('build/lua'))
    parser.add_argument('--merge', type=Path)
    parser.add_argument('--tag')
    args = parser.parse_args()
    if args.merge:
        merge(args.merge, args.tag)
    else:
        package(args.root, args.package, args.platform, args.definitions)


if __name__ == '__main__':
    main()
