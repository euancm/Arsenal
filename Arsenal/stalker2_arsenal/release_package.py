"""Prepare a verified release copy of a completed ZoneKit Windows package."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import uuid

CONFIG = None
FRAMEWORK = 'PP_weapon_framework'
PARTS = {'.pak', '.utoc', '.ucas', '.sig'}


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def read_descriptor(path):
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or data.get('Mod') is not True:
        raise RuntimeError(f'Not a mod descriptor: {path}')
    entries = data.get('Plugins', [])
    if not isinstance(entries, list) or any(
            not isinstance(entry, dict) or not isinstance(entry.get('Name'), str)
            for entry in entries):
        raise RuntimeError(f'Invalid Plugins list: {path}')
    matches = [entry for entry in entries if entry['Name'].casefold() == FRAMEWORK.casefold()]
    if len(matches) > 1:
        raise RuntimeError(f'Duplicate {FRAMEWORK} dependencies: {path}')
    return data, matches


def ensure_idle():
    command = (
        "Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object { "
        "$_.Name -in @('UnrealPak.exe','AutomationTool.exe',"
        "'Stalker2ModEditor-Win64-Shipping-Cmd.exe') -or "
        "($_.Name -eq 'dotnet.exe' -and $_.CommandLine -like '*AutomationTool.dll*') "
        "} | Select-Object ProcessId,Name | ConvertTo-Json -Compress")
    result = subprocess.run(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
        capture_output=True, text=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.stdout.strip():
        raise RuntimeError('ZoneKit cooking/packaging or UnrealPak is still running. '
                           'Wait for Package Mod to finish, then retry Prepare Release.')


def run_tool(tool, arguments, log):
    command = [str(tool), *(str(value) for value in arguments)]
    result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8',
                            errors='replace', creationflags=subprocess.CREATE_NO_WINDOW)
    with log.open('a', encoding='utf-8') as handle:
        handle.write(subprocess.list2cmdline(command) + '\n' + result.stdout + result.stderr + '\n')
    if result.returncode or re.search(r': (?:Error|Fatal):', result.stdout + result.stderr):
        raise RuntimeError(f'Native archive tool failed (exit {result.returncode}). See {log}')
    return result.stdout


def pak_listing(tool, archive, log):
    output = run_tool(tool, [archive, '-List'], log)
    mounts = re.findall(r'with mount point "([^"]+)"', output)
    entries = re.findall(r'^.*?: Display: "([^"]+)" offset:.*$', output, re.MULTILINE)
    counts = re.findall(r': Display: (\d+) files \(', output)
    if len(mounts) != 1 or not counts or len(entries) != int(counts[-1]):
        raise RuntimeError(f'Unrecognised or incomplete UnrealPak listing: {archive}. See {log}')
    mount = mounts[0]
    if not mount.startswith('../../../') or '\\' in mount:
        raise RuntimeError(f'Unsupported pak mount: {mount}')
    safe_relative(mount[len('../../../'):].rstrip('/'))
    folded = set()
    for entry in entries:
        safe_relative(entry)
        if entry.casefold() in folded:
            raise RuntimeError(f'Duplicate pak path: {entry}')
        folded.add(entry.casefold())
    return mount, entries


def safe_relative(value):
    parts = value.split('/')
    if (not parts or value.startswith('/') or '\\' in value
            or any(not part or part in ('.', '..') or any(char in part for char in ':*"<>|?\r\n')
                   or part.endswith((' ', '.'))
                   or re.fullmatch(r'CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]', part.split('.')[0], re.I)
                   for part in parts)):
        raise RuntimeError(f'Unsafe archive path: {value!r}')
    return Path(*PurePosixPath(value).parts)


def extracted_files(folder, entries):
    expected = {safe_relative(entry) for entry in entries}
    actual = {path.relative_to(folder) for path in folder.rglob('*') if path.is_file()}
    if actual != expected or any(path.is_symlink() for path in folder.rglob('*')):
        raise RuntimeError('Extracted pak contents do not match its listing.')
    return {entry: digest(folder / safe_relative(entry)) for entry in entries}


def rewrite_pak(tool, archive, destination, work, mod, has_framework, log):
    run_tool(tool, [archive, '-Test'], log)
    mount, entries = pak_listing(tool, archive, log)
    descriptors = [entry for entry in entries if entry.lower().endswith('.uplugin')]
    if not descriptors:
        shutil.copyfile(archive, destination)
        if digest(archive) != digest(destination):
            raise RuntimeError(f'Package copy verification failed: {archive}')
        return 0
    if (len(descriptors) != 1
            or mount + descriptors[0] != f'../../../Stalker2/Mods/{mod}/{mod}.uplugin'):
        raise RuntimeError(f'Unexpected mod descriptor in {archive}: {descriptors}')
    extracted = work / 'extracted'
    run_tool(tool, [archive, '-Extract', extracted], log)
    before = extracted_files(extracted, entries)
    descriptor = extracted / safe_relative(descriptors[0])
    data, matches = read_descriptor(descriptor)
    if bool(matches) != has_framework:
        raise RuntimeError('Packaged dependencies differ from the editor project. Run Package Mod again.')
    if matches:
        matches[0].update(Name=FRAMEWORK, Enabled=False, Activate=True)
    descriptor.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    expected = dict(before, **{descriptors[0]: digest(descriptor)})
    response = work / 'response.txt'
    response.write_text(''.join(
        f'"{extracted / safe_relative(entry)}" "{mount}{entry}"\n' for entry in entries),
        encoding='utf-8')
    run_tool(tool, [destination, f'-Create={response}', '-compress'], log)
    run_tool(tool, [destination, '-Test'], log)
    new_mount, new_entries = pak_listing(tool, destination, log)
    if new_mount != mount or set(new_entries) != set(entries):
        raise RuntimeError('Rebuilt pak paths or mount changed.')
    verified = work / 'verified'
    run_tool(tool, [destination, '-Extract', verified], log)
    if extracted_files(verified, entries) != expected:
        raise RuntimeError('Rebuilt pak payload verification failed.')
    checked, checked_matches = read_descriptor(verified / safe_relative(descriptors[0]))
    if checked != data or (checked_matches and checked_matches[0]['Enabled'] is not False):
        raise RuntimeError('Packaged release descriptor verification failed.')
    return 1


def prepare_release(config):
    project = Path(config['project']).resolve(strict=True)
    descriptor = Path(config['descriptor']).resolve(strict=True)
    mod = descriptor.stem
    if (project.name != 'Stalker2.uproject' or not re.fullmatch(r'[A-Za-z0-9_]+', mod)
            or descriptor != project.parent / 'Mods' / mod / (mod + '.uplugin')):
        raise RuntimeError('Prepare Release requires a mod-owned ZoneKit Mods descriptor.')
    editor_bytes = descriptor.read_bytes()
    _data, dependencies = read_descriptor(descriptor)
    if dependencies and (dependencies[0].get('Enabled') is not True
                         or dependencies[0].get('Activate') is not True):
        raise RuntimeError('Keep the editor framework dependency enabled. Run the fresh Arsenal importer.')
    tool = project.parent.parent / 'Engine' / 'Binaries' / 'Win64' / 'UnrealPak.exe'
    if not tool.is_file():
        raise RuntimeError(f'Cannot find ZoneKit UnrealPak: {tool}')
    source = project.parent / 'SavedMods' / 'Staged' / mod / 'Windows'
    ensure_idle()
    parts = sorted(path for path in source.rglob('*') if path.suffix.lower() in PARTS and path.is_file())
    if not parts or not any(path.suffix.lower() == '.pak' for path in parts):
        raise RuntimeError('No staged Windows packages. First run Package Mod successfully in ZoneKit.')
    names = set()
    for part in parts:
        if (not part.resolve().is_relative_to(source.resolve()) or part.is_symlink()
                or not part.stat().st_size or part.name.casefold() in names):
            raise RuntimeError(f'Invalid, empty or duplicate staged package: {part}')
        if part.suffix.lower() == '.sig':
            raise RuntimeError('Signed packages cannot be rewritten safely; use unsigned ZoneKit output.')
        if part.suffix.lower() in ('.utoc', '.ucas') and not part.with_suffix(
                '.ucas' if part.suffix.lower() == '.utoc' else '.utoc').is_file():
            raise RuntimeError(f'Incomplete IoStore pair: {part}')
        names.add(part.name.casefold())
    if not any(path.name.casefold().endswith('-newcontent.pak') for path in parts):
        raise RuntimeError('No completed native NewContent package. Run Package Mod successfully first.')
    originals = {path: digest(path) for path in parts}
    arsenal = descriptor.parent / 'Arsenal'
    releases = arsenal / 'Releases'
    releases.mkdir(parents=True, exist_ok=True)
    log = arsenal / 'prepare_release.log'
    lock = arsenal / 'prepare_release.lock'
    with lock.open('x') as handle:
        handle.write(str(os.getpid()))
    try:
        log.write_text('Arsenal Prepare Release\n', encoding='utf-8')
        with tempfile.TemporaryDirectory(prefix='.prepare-', dir=releases) as directory:
            work = Path(directory)
            output = work / 'release'
            output.mkdir()
            found = 0
            for index, part in enumerate(parts):
                print(f'Preparing {index + 1}/{len(parts)}: {part.name}', flush=True)
                target = output / part.name
                if part.suffix.lower() == '.pak':
                    scratch = work / str(index)
                    scratch.mkdir()
                    found += rewrite_pak(tool, part, target, scratch, mod, bool(dependencies), log)
                else:
                    shutil.copyfile(part, target)
                    if digest(target) != originals[part]:
                        raise RuntimeError(f'IoStore copy verification failed: {part}')
            if found != 1:
                raise RuntimeError(f'Expected exactly one packaged mod descriptor; found {found}.')
            ensure_idle()
            current = {path for path in source.rglob('*') if path.suffix.lower() in PARTS and path.is_file()}
            if (current != set(parts) or descriptor.read_bytes() != editor_bytes
                    or any(digest(path) != value for path, value in originals.items())):
                raise RuntimeError('Editor project or staged packages changed during preparation. Retry after packaging.')
            report = {'mod': mod, 'framework_required': bool(dependencies),
                      'source': {str(path.relative_to(source)): value for path, value in originals.items()},
                      'release': {path.name: digest(path) for path in output.iterdir()}}
            (output / 'verification.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            destination = releases / (datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:8])
            output.rename(destination)
        return destination
    finally:
        lock.unlink()


def install(project, descriptor, source):
    project, descriptor = Path(project).resolve(), Path(descriptor).resolve()
    folder = descriptor.parent / 'Arsenal'
    folder.mkdir(exist_ok=True)
    config = {'project': str(project), 'descriptor': str(descriptor)}
    script = folder / 'prepare_release.py'
    script.write_text(source.replace('CONFIG = None', f'CONFIG = {ascii(config)}', 1), encoding='utf-8')
    return script


def in_editor():
    return 'unreal' in sys.modules or 'bpy' in sys.modules


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-open', action='store_true', help='Do not open the finished release folder.')
    args = parser.parse_args([] if argv is None and in_editor() else argv)
    try:
        if CONFIG is None:
            raise RuntimeError('Run the generated Arsenal/prepare_release.py in your mod folder.')
        destination = prepare_release(CONFIG)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        if in_editor():
            raise RuntimeError(f'Arsenal release preparation FAILED: {error}') from error
        print(f'Arsenal release preparation FAILED: {error}', flush=True)
        return 1
    print(f'Verified release ready: {destination}', flush=True)
    print('Editor settings and original ZoneKit packages were not changed.')
    print('If used, list PP Weapon Framework as a required Workshop/mod.io item.')
    if not args.no_open:
        os.startfile(destination)
    return 0


def run():
    result = main()
    if not in_editor():
        raise SystemExit(result)


if __name__ == '__main__' or (CONFIG is not None and in_editor()):
    run()
