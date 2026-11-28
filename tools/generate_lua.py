"""Generate LuaLS signatures from SDK CPlugin registrations, without loading plugins."""
from __future__ import annotations

import argparse
import glob
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from clang import cindex

LUA_KEYWORDS = set('and break do else elseif end false for function goto if in local nil not or repeat return then true until while'.split())

if os.environ.get('LIBCLANG_FILE'):
    cindex.Config.set_library_file(os.environ['LIBCLANG_FILE'])
elif sys.platform == 'win32':
    installed = Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'LLVM/bin/libclang.dll'
    if installed.exists():
        cindex.Config.set_library_file(str(installed))


def walk(cursor):
    yield cursor
    for child in cursor.get_children():
        yield from walk(child)


def template_arguments(value):
    start = value.find('<')
    if start < 0:
        return []
    depth, parts, begin = 0, [], start + 1
    for index in range(start + 1, len(value)):
        token = value[index]
        if token == '<':
            depth += 1
        elif token == '>':
            if depth == 0:
                parts.append(value[begin:index].strip())
                return parts
            depth -= 1
        elif token == ',' and depth == 0:
            parts.append(value[begin:index].strip())
            begin = index + 1
    raise ValueError('Unbalanced compiler type: ' + value)


def lua_type(spelling):
    value = re.sub(r'\b(const|volatile|class|struct)\b', '', spelling).replace('&', '').strip()
    if value.startswith(('std::optional<', 'optional<')):
        return lua_type(template_arguments(value)[0]) + '|nil'
    if value.startswith(('std::tuple<', 'tuple<')):
        return ', '.join(lua_type(part) for part in template_arguments(value))
    if value == 'void':
        return ''
    if value == 'bool':
        return 'boolean'
    if value in ('float', 'double', 'long double'):
        return 'number'
    if 'basic_string<char' in value or value in ('std::string', 'string', 'std::string_view') or value.replace(' ', '') in ('char*', 'signedchar*'):
        return 'string'
    if value.endswith(('CTable', 'CTableView')):
        return 'table'
    if value.endswith('CCallback'):
        return 'fun(...: any)'
    if value.endswith(('CValue', 'Value')):
        return 'any'
    if re.fullmatch(r'(unsigned |signed )?(long long|long|short|int|char)( int)?', value) or re.fullmatch(r'(std::)?(u?int\d+_t|size_t|ptrdiff_t)', value):
        return 'integer'
    raise ValueError('Unmapped C++ type ' + spelling + '; provide a lua-api.json override')


def platform_arguments():
    if sys.platform != 'win32':
        # The Python libclang wheel contains the library but no Clang resource
        # headers. Use the native toolchain's builtin headers (stdbool/stddef/
        # stdarg) alongside Clang's normal C++ and system-header discovery.
        compiler = os.environ.get('CXX', 'g++')
        builtin = subprocess.check_output([compiler, '-m32', '-print-file-name=include'], text=True).strip()
        if not (Path(builtin) / 'stdbool.h').is_file():
            raise RuntimeError('Cannot locate native compiler headers; install g++-multilib or set CXX')
        return ['-m32', '-isystem', builtin]
    args = ['--target=i686-pc-windows-msvc', '-fms-extensions', '-fms-compatibility', '-fms-compatibility-version=19.40']
    installer = Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'Microsoft Visual Studio/Installer/vswhere.exe'
    result = subprocess.check_output([str(installer), '-latest', '-products', '*', '-property', 'installationPath'], text=True).strip()
    includes = sorted(glob.glob(str(Path(result) / 'VC/Tools/MSVC/*/include')))
    if not includes:
        raise RuntimeError('Install the Visual Studio C++ build tools before generating Lua definitions')
    args.extend(['-isystem', includes[-1]])
    kits = Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'Windows Kits/10/Include'
    versions = sorted(kits.glob('*'))
    if not versions:
        raise RuntimeError('Windows SDK headers are required')
    for folder in ('ucrt', 'shared', 'um', 'winrt'):
        args.extend(['-isystem', str(versions[-1] / folder)])
    return args


def declarations(source, arguments):
    unit = cindex.Index.create().parse(str(source), args=['-std=c++17', *platform_arguments(), *arguments])
    errors = [str(item) for item in unit.diagnostics if item.severity >= cindex.Diagnostic.Error]
    if errors:
        raise RuntimeError('\n'.join(errors))
    # Only visit project declarations, never traverse the standard library.
    def project_walk(cursor):
        file = cursor.location.file
        if file and ('/SDK/include/' in str(file).replace('\\', '/') or str(file).replace('\\', '/').endswith('/include/SDK/Plugin.h')):
            return
        yield cursor
        for child in cursor.get_children():
            if child.location.file and Path(str(child.location.file)).resolve() != source.resolve():
                continue
            yield from project_walk(child)
    for node in project_walk(unit.cursor):
        if node.kind != cindex.CursorKind.CALL_EXPR or not node.referenced:
            continue
        referenced = node.referenced
        if referenced.spelling not in ('Function', 'RawFunction', 'Builtin') or referenced.semantic_parent.spelling != 'CPlugin':
            continue
        args = list(node.get_arguments())
        literal = next((child for child in walk(args[0]) if child.kind == cindex.CursorKind.STRING_LITERAL), None)
        if literal is None:
            raise ValueError(f'{source}:{node.location.line}: dynamic registration name needs a literal for generation')
        # libclang supplies the parsed literal; use its tokens to handle escaped names correctly.
        name = json.loads(literal.spelling)
        if not re.fullmatch(r'[A-Za-z_]\w*', name) or name in LUA_KEYWORDS:
            raise ValueError('Lua function names must be identifiers: ' + name)
        if referenced.spelling != 'Function':
            yield name, None
            continue
        closure = next((child for child in walk(args[1]) if child.kind == cindex.CursorKind.LAMBDA_EXPR), None)
        method = None
        callable_type = closure.type if closure else args[1].type
        if callable_type.get_declaration():
            # get_definition on the closure type exposes the deduced operator() result.
            declaration = callable_type.get_declaration()
            method = next((child for child in declaration.get_children() if child.spelling == 'operator()'), None)
        if method is None:
            for child in walk(args[1]):
                declaration = child.type.get_declaration()
                method = next((member for member in declaration.get_children() if member.spelling == 'operator()'), None)
                if method is not None:
                    break
        if method is None:
            method = next((child.referenced for child in walk(args[1]) if child.kind == cindex.CursorKind.DECL_REF_EXPR and child.referenced and child.referenced.kind == cindex.CursorKind.FUNCTION_DECL), None)
        if method is None:
            raise ValueError(f'{source}:{node.location.line}: cannot resolve callable for {name}')
        parameters = []
        used_names = set()
        for index, parameter in enumerate(method.get_arguments()):
            spelling = parameter.type.get_canonical().spelling
            argument_name = parameter.spelling or f'argument{index + 1}'
            if argument_name in LUA_KEYWORDS:
                argument_name += '_'
            while argument_name in used_names:
                argument_name += '_'
            used_names.add(argument_name)
            parameters.append({'name': argument_name, 'type': lua_type(spelling), 'optional': 'optional<' in spelling})
        returns = lua_type(method.result_type.get_canonical().spelling)
        yield name, {'parameters': parameters, 'returns': returns}


def generate(sources, arguments, overrides):
    result = {}
    for source in sources:
        for name, declaration in declarations(Path(source), arguments):
            if name in result:
                raise ValueError('Duplicate Lua registration: ' + name)
            override = overrides.get(name)
            if declaration is None and override is None:
                raise ValueError(f'{name}: RawFunction/Builtin requires a lua-api.json signature override')
            result[name] = override or declaration
    unknown = set(overrides) - set(result)
    if unknown:
        raise ValueError('Overrides without registrations: ' + ', '.join(sorted(unknown)))
    lines = ['---@meta', '']
    for name, signature in sorted(result.items()):
        parameters = signature.get('parameters', [])
        for parameter in parameters:
            argument = parameter['name'] + ('?' if parameter.get('optional') else '')
            lines.append(f"---@param {argument} {parameter['type']}")
        if signature.get('returns'):
            lines.append('---@return ' + signature['returns'])
        lines.append(f"function {name}({', '.join(parameter['name'] for parameter in parameters)}) end")
        lines.append('')
    if not result:
        raise ValueError('No SDK registrations found in target sources')
    return '\n'.join(lines), result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', required=True)
    parser.add_argument('--sources', required=True, help='CMake-generated newline-delimited source list')
    parser.add_argument('--arguments', required=True, help='CMake-generated newline-delimited compiler arguments')
    parser.add_argument('--metadata', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--relocate-from', help='Original source root when analysis follows a container build')
    args = parser.parse_args()
    overrides = json.loads(args.metadata.read_text(encoding='utf-8')).get('functions', {}) if args.metadata and args.metadata.exists() else {}
    sources = Path(args.sources).read_text(encoding='utf-8').splitlines()
    arguments = [value for value in Path(args.arguments).read_text(encoding='utf-8').splitlines() if value not in ('', '-D', '-I')]
    if args.relocate_from:
        sources = [value.replace(args.relocate_from, str(Path.cwd())) for value in sources]
        arguments = [value.replace(args.relocate_from, str(Path.cwd())) for value in arguments]
    text, signatures = generate(sources, arguments, overrides)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / (args.target + '.d.lua')).write_text(text, encoding='utf-8', newline='\n')
    (args.output / (args.target + '.api.json')).write_text(json.dumps({'schema': 1, 'functions': signatures}, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(f'{args.target}: generated {len(signatures)} Lua signatures')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, RuntimeError) as error:
        sys.exit(str(error))
