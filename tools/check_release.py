"""Validate release descriptors using fixture archives, without native execution."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from lmp_release import package, merge


class ReleaseChecks(unittest.TestCase):
    def test_platform_packaging_and_merge(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            output, definitions = root / 'dist', root / 'definitions'
            output.mkdir()
            definitions.mkdir()
            (root / 'lmp-package.json').write_text(json.dumps({'repository': 'someone/Example', 'name': 'Example'}))
            (definitions / 'Example.d.lua').write_text('---@meta\nfunction example() end\n')
            for platform, extension in [('windows-x86', '.dll'), ('linux-x86', '.so')]:
                newline = '\r\n' if platform == 'windows-x86' else '\n'
                (definitions / 'Example.d.lua').write_bytes(('---@meta\nfunction example() end\n').replace('\n', newline).encode())
                with zipfile.ZipFile(output / f'Example-{platform}.zip', 'w') as archive:
                    archive.writestr('Example' + extension, b'fixture-not-a-real-binary')
                    archive.writestr('examples/main.lua', 'print("example")')
                package(root, output, platform, definitions)
            merge(output, 'v1.0.1')
            result = json.loads((output / 'lmp.json').read_text())
            self.assertEqual(result['version'], '1.0.1')
            self.assertEqual(result['sdkApi'], 1)
            self.assertEqual(len(result['artifacts']), 2)
            self.assertTrue(any(item['kind'] == 'definition' for item in result['artifacts'][0]['files'] if 'kind' in item))
            # A later mismatched platform build must fail rather than publish conflicting hints.
            fragment = output / 'lmp-linux-x86.json'
            data = json.loads(fragment.read_text())
            data['definitionSha256'] = '0' * 64
            fragment.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'signatures differ'):
                merge(output, 'v1.0.1')


if __name__ == '__main__':
    unittest.main()
