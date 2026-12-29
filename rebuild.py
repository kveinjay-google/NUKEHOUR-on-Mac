#!/usr/bin/env python3
"""Rebuild the macOS 1.0.25 PublicClean app using the same release's local data files."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import shutil
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
MAC = ROOT / 'packaging/macos/public_clean_manifest.json'
PROFILE = json.loads((ROOT / 'release-inputs.json').read_bytes())


def checked(base, relative):
    key = PurePosixPath(relative)
    if key.is_absolute() or str(key) != relative or '..' in key.parts or '\\' in relative:
        raise ValueError(f'Invalid manifest path: {relative}')
    path = base / key
    if path.resolve() != path:
        raise ValueError(f'Linked path rejected: {relative}')
    return path


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def checked_data(path, size, expected):
    if not path.is_file() or not 0 < size <= 48 * 1024 * 1024 or path.stat().st_size != size:
        raise ValueError(f'Missing input or unexpected size: {path}')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f'Unexpected SHA-256: {path}')
    return data


def check_app(app, restore):
    # The app is only a data source. No code from the app is loaded or executed.
    app = app.resolve(strict=True)
    info = plistlib.loads(checked(app, 'Contents/Info.plist').read_bytes())
    if any(info.get(k) != v for k, v in PROFILE['bundle'].items()):
        raise ValueError('Use the official macOS PublicClean 1.0.25 (25) application')
    if digest(MAC) != PROFILE['manifest']:
        raise ValueError('The release resource list was changed')
    from packaging.macos import build_public_clean as builder
    manifest = builder.load_source_manifest(MAC)
    rows = manifest['files']
    counts = dict(releaseEntries=len(rows), restoredOrChecked=0, dataBytes=0, transforms=0, unchangedText=0)
    seen = set()
    deferred = set(PROFILE['data'])
    for row in rows + PROFILE['extras']:
        relative = row['source']
        if relative in seen:
            raise ValueError(f'Duplicate source: {relative}')
        seen.add(relative)
        dest = checked(ROOT, relative)
        original = checked(app, row.get('appPath', 'Contents/Resources/runtime/' + row['destination']))
        data = checked_data(original, row['size'], row['sha256'])
        if relative in deferred:
            if 'transform' in row or 'sourceSha256' in row:
                raise ValueError(f'Expected an untransformed data file: {relative}')
            if restore and not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open('xb') as out:
                    out.write(data)
            if dest.exists() and digest(dest) != row['sha256']:
                raise ValueError(f'Local file differs, refusing to overwrite: {relative}')
            counts['restoredOrChecked'] += 1
            counts['dataBytes'] += len(data)
        else:
            source = checked_data(dest, row.get('sourceSize', row['size']), row.get('sourceSha256', row['sha256']))
            if 'transform' in row:
                source = builder.TRANSFORMS[row['transform']](source)
                counts['transforms'] += 1
            else:
                counts['unchangedText'] += 1
            if data != source:
                raise ValueError(f'Source does not reproduce packaged bytes: {relative}')
    base = 'Contents/Resources/runtime/engine/'
    db = checked(app, base + 'bin/global mix database.dat')
    expected = builder._supplement_mix_database(db.read_bytes(), ROOT)
    if checked(app, base + 'global mix database.dat').read_bytes() != expected:
        raise ValueError('Supplemented public name table differs')
    counts['nameTableVerified'] = True
    for name in PROFILE['nativeLibraries']:
        arm64(checked(app, base + 'bin/' + name))
    counts['nativeArm64Libraries'] = len(PROFILE['nativeLibraries'])
    if not deferred <= seen:
        raise ValueError('Missing some expected data files')
    if restore:
        errors = builder.verify_source_manifest(ROOT, manifest)
        if errors:
            raise ValueError(errors)
    return counts


def arm64(path):
    # These four release libraries are thin arm64 Mach-O files.
    with path.open('rb') as f:
        if f.read(8) != bytes.fromhex('cffaedfe0c000001'):
            raise ValueError(f'Architecture mismatch: expected arm64 in {path.name}')


def verify_dependencies(base):
    # NuGet assets are selected by TargetPlatform. Check the exact four inputs before signing.
    expected = json.loads((ROOT / 'nuget-dependencies.json').read_bytes())['packages']
    found = {}
    for project in PROFILE['projects'] + PROFILE['projectReferences']:
        assets = checked(base, str(PurePosixPath(project).parent / 'obj/project.assets.json'))
        for key, row in json.loads(assets.read_bytes())['libraries'].items():
            if row['type'] != 'package':
                continue
            if expected.get(key) != row['sha512']:
                raise ValueError(f'NuGet version or content differs: {key}')
            found[key] = row['sha512']
    if found != expected:
        raise ValueError('NuGet dependency inventory differs')
    for name, lib in PROFILE['nativeLibraries'].items():
        path = checked(base, 'engine/bin/' + name)
        arm64(path)
        checked_data(path, lib['size'], lib['sha256'])
    for name in ('OpenRA', 'OpenRA.Server', 'OpenRA.Utility'):
        arm64(checked(base, 'engine/bin/' + name))


def run(args, timeout):
    proc = subprocess.Popen([str(a) for a in args], cwd=ROOT, start_new_session=True)
    try:
        if proc.wait(timeout=timeout):
            raise RuntimeError(f'Failed: {args[0]}')
    except BaseException:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=8)
        raise


def build(output):
    dotnet = Path(os.environ.get('DOTNET_ROOT', Path.home() / '.dotnet')).resolve(strict=True)
    if ' ' in str(ROOT) or ' ' in str(output):
        raise ValueError('Use short paths without spaces for source and build output')
    exe = dotnet / 'dotnet'
    os.environ.update(PATH=str(dotnet) + os.pathsep + os.environ['PATH'], DOTNET_ROOT=str(dotnet), DOTNET_PROCESSOR_COUNT='1', MSBUILDDISABLENODEREUSE='1',
                      DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true',
                      PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
    if not exe.is_file() or (output is not None and output.exists()) or (ROOT / 'engine/bin').exists():
        raise ValueError('Use a clean extraction, a valid DOTNET_ROOT and a new output directory')
    if subprocess.check_output([exe, '--version'], cwd=ROOT, text=True, timeout=25).strip() != PROFILE['sdk']:
        raise ValueError("Use .NET SDK " + PROFILE['sdk'] + " for this release")
    from packaging.macos import build_public_clean as builder
    for folder in ('host/fxr', 'shared/Microsoft.NETCore.App'):
        if builder._latest_version_directory(dotnet / folder).name != '8.0.29':
            raise ValueError('Use a standalone arm64 .NET installation with 8.0.29 as the highest runtime version')
    run([sys.executable, '-B', 'packaging/nukehour_version.py', 'check'], 45)
    run([sys.executable, '-B', 'packaging/check_unit_inventory.py'], 45)
    for project in PROFILE['projects']:
        run([exe, 'build', project, '-c', 'Release', '-m:1', '-nodeReuse:false',
             '-p:UseSharedCompilation=false', '-p:BuildInParallel=false', '-p:PathMap=' + str(ROOT) + '=/_/nukehour', '-p:RestoreDisableParallel=true',
             '-p:NukeHourEngineOutputPath=' + str(ROOT / 'engine/bin'), *PROFILE['compilerOptions']], 600)
    verify_dependencies(ROOT)
    database = 'global mix database.dat'
    shutil.copyfile(ROOT / 'engine' / database, ROOT / 'engine/bin' / database)
    run([sys.executable, '-B', 'packaging/audit_save_compatibility.py', ROOT / 'engine/bin',
         '--source-root', ROOT], 240)
    if output is None:
        print('All managed projects, NuGet packages, native dependencies and save compatibility verified.')
        return
    output.mkdir(parents=True)
    run([sys.executable, '-B', '-m', 'packaging.macos.build_public_clean', '--output', output,
         '--dotnet-root', dotnet], 1400)


def main():
    os.umask(0o022)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('app', type=Path, help='Path to the original 1.0.25 .app')
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--restore', action='store_true', help='Materialize reviewed data in this source tree')
    mode.add_argument('--compile', action='store_true', help='Restore, compile the managed projects and audit dependencies and saves')
    mode.add_argument('--build', type=Path, help='Restore data, build, sign locally ad hoc and audit into this new folder')
    args = ap.parse_args()
    report = check_app(args.app, bool(args.restore or args.compile or args.build))
    print(json.dumps(report, sort_keys=True), flush=True)
    if args.build or args.compile:
        build(args.build.resolve() if args.build else None)


if __name__ == '__main__':
    main()
