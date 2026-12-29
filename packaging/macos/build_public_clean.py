#!/usr/bin/env python3
"""Build the self-contained NUKE HOUR macOS PublicClean release."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import struct
from pathlib import Path, PurePosixPath

if __package__:
    from . import public_clean_audit
else:
    import public_clean_audit


PROHIBITED_SOURCE_EXTENSIONS = frozenset({
    ".aud", ".bag", ".bik", ".hva", ".idx", ".map", ".mix", ".mpr",
    ".oramap", ".shp", ".vqa", ".vxl", ".wsa", ".yrm",
})
PUBLIC_CATEGORIES = frozenset({
    "engine-source", "project-original", "redistributable-third-party",
    "user-reference-restored",
})


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_source_manifest(path):
    with Path(path).open(encoding="utf-8") as stream:
        manifest = json.load(stream)
    if manifest.get("schemaVersion") != 1:
        raise ValueError("PublicClean source manifest must use schemaVersion 1")
    approved = public_clean_audit.reviewed_faction_art()
    destinations = set()
    for entry in manifest.get("files", []):
        for key in ("source", "destination", "sha256", "size", "category", "license"):
            if key not in entry:
                raise ValueError(f"manifest entry is missing {key}: {entry!r}")
        source = PurePosixPath(entry["source"]).as_posix()
        destination = PurePosixPath(entry["destination"]).as_posix()
        if source.startswith("../") or source.startswith("/"):
            raise ValueError(f"source path escapes checkout: {source}")
        if destination.startswith("../") or destination.startswith("/"):
            raise ValueError(f"destination path escapes runtime: {destination}")
        if destination in destinations:
            raise ValueError(f"duplicate destination: {destination}")
        destinations.add(destination)
        if entry["category"] not in PUBLIC_CATEGORIES:
            raise ValueError(f"unreviewed category: {entry['category']}")
        if (Path(destination).suffix.lower() in PROHIBITED_SOURCE_EXTENSIONS
                and not public_clean_audit.is_reviewed_support_art(destination, entry["sha256"], approved)):
            raise ValueError(f"prohibited public destination: {destination}")
    public_clean_audit.validate_faction_manifest(manifest, approved)
    return manifest


def public_source_paths(root, manifest):
    public_clean_audit.validate_faction_manifest(manifest)
    root = Path(root).resolve()
    paths = []
    for entry in manifest["files"]:
        path = root / entry["source"]
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
        except (FileNotFoundError, ValueError) as exc:
            raise ValueError(f"unsafe or missing public source: {entry['source']}") from exc
        if (public_clean_audit.is_faction_asset(entry["destination"])
                and resolved != path):
            raise ValueError(f"linked faction source: {entry['source']}")
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"public source must be a regular file: {entry['source']}")
        paths.append(path)
    return tuple(paths)


def verify_source_manifest(root, manifest):
    errors = []
    for path, entry in zip(public_source_paths(root, manifest), manifest["files"]):
        expected_size = entry.get("sourceSize", entry["size"])
        expected_hash = entry.get("sourceSha256", entry["sha256"])
        actual_size = path.stat().st_size
        actual_hash = sha256_file(path)
        if actual_size != expected_size:
            errors.append(
                f"source size drift: {entry['source']} expected {expected_size}, got {actual_size}")
        if actual_hash != expected_hash:
            errors.append(f"source hash drift: {entry['source']}")
    return tuple(errors)


def _public_clean_mod(data):
    text = data.decode("utf-8")
    excluded_lines = {
        "\t\t$ts: ts",
        
        
        
        
        
        "\tra2|maps: System",
        "\tra2|showcases: System",
    }
    lines = [line for line in text.splitlines() if line not in excluded_lines]
    lines = [
        "\tcommon|chrome/assetbrowser.yaml" if line == "\tts|chrome/assetbrowser.yaml" else
        "MapFolders:\n\tra2|presentation: System" if line == "MapFolders:" else line
        for line in lines
    ]
    text = "\n".join(lines) + "\n"
    text = text.replace("\tContentInstallerMod: ra2-content\n", "\tContentInstallerMod: ra2-content\n\tRequiredContentFiles:\n\t\tcontent|ra2md.mix\n\t\tcontent|langmd.mix\n")
    return text.encode("utf-8")


def _public_clean_content_mod(data):
    """Do not launch expansion rules with an incomplete retail resource set."""
    text = data.decode("utf-8")
    start = text.index("\t\tContentPackage@yuri:\n")
    end = text.index("\t\tContentPackage@yuri-music:\n", start)
    block = text[start:end]
    if "Required: true" not in block:
        block += "\t\t\tRequired: true\n"
    return (text[:start] + block + text[end:]).encode("utf-8")


def _public_clean_cursors(data):
    text = data.decode("utf-8")
    marker = "\n\tundeploy.shp: mouse\n"
    head, separator, tail = text.partition(marker)
    if not separator or "\n\tassaultmove.shp: mouse\n" not in tail:
        raise ValueError("unexpected RA2 cursor layout")

    retail_aliases = (
        "\n\t\tundeploy:\n"
        "\t\t\tStart: 120\n"
        "\t\t\tLength: 9\n"
        "\t\tassaultmove:\n"
        "\t\t\tStart: 404\n"
        "\t\t\tLength: 9\n"
        "\t\tassaultmove-minimap:\n"
        "\t\t\tStart: 434\n"
        "\t\tassaultmove-blocked:\n"
        "\t\t\tStart: 384\n"
        "\t\tassaultmove-blocked-minimap:\n"
        "\t\t\tStart: 384\n"
    )
    return (head + retail_aliases).encode("utf-8")


def _macos_display_settings(data):
    """Expose desktop video controls first without changing mobile chrome or bindings."""
    text = data.decode("utf-8")
    profile = "\t\t\t\tBackground@PROFILE_SECTION_HEADER:\n"
    video = "\t\t\t\tBackground@VIDEO_SECTION_HEADER:\n"
    spacer = "\t\t\t\tContainer@SPACER:\n"
    if text.count(profile) != 1 or text.count(video) != 1:
        raise ValueError("unexpected RA2 display settings section layout")
    prefix, content = text.split(profile, 1)
    previous, graphics = content.split(video, 1)
    if not previous.endswith(spacer):
        raise ValueError("unexpected RA2 display settings video separator")
    # Transfer the existing section separator with the moved block. Every widget,
    # expression and callback identifier remains intact for DisplaySettingsLogic.
    return (prefix + video + graphics + spacer + profile + previous[:-len(spacer)]).encode("utf-8")


def _public_clean_sequences(data):
    """Use user-imported retail art where extension artwork cannot be distributed."""
    text = data.decode("utf-8")
    icons = {"ytnkicon": "ytnk", "diskicon": "disk", "yhvricon": "yhvr", "slavicon": "slav", "ggunicon": "yaggun", "gtncicon": "yagntc"}
    for custom, unit in icons.items():
        replacement = "uibits/classic-remaster/yuri/" + unit + ".png"
        if unit == "slav":
            replacement = "cameomd|initicon.shp"
        text = text.replace("bits/cameos/" + custom + ".shp", replacement)
    import re
    root = Path(__file__).resolve().parents[2]
    for target, source, filename in (("yadept", "gadept", "allied-structures.yaml"), ("yadome", "napsis", "soviet-structures.yaml")):
        pattern = r"(?m)^" + target + r":\n.*?(?=^\S|\Z)"
        if re.search(pattern, text, re.S):
            original = (root / "mods/ra2/sequences" / filename).read_text()
            block = re.search(r"(?m)^" + source + r":\n.*?(?=^\S|\Z)", original, re.S).group()
            block = target + block[len(source):]
            # Make completion grants/revokes simulation conditions (including
            # Sellable). Replacement artwork must retain the canonical duration.
            canonical = re.search(pattern, text, re.S).group()
            make_pattern = r"(?m)^\tmake:\n.*?(?=^\t[^\t]|\Z)"
            canonical_make = re.search(make_pattern, canonical, re.S).group()
            replacement_make = re.search(make_pattern, block, re.S).group()
            for field in ("Length", "Tick"):
                timing = re.search(r"(?m)^\t\t" + field + r": .+$", canonical_make)
                if timing:
                    replacement_make = re.sub(r"(?m)^\t\t" + field + r": .+\n", "", replacement_make)
                    replacement_make = replacement_make.rstrip("\n") + "\n" + timing.group() + "\n"
            block = re.sub(make_pattern, lambda _: replacement_make, block, flags=re.S)
            if target == "yadept":
                block = block.replace("idle-side:", "idle-normal:").replace("damaged-idle-side:", "damaged-idle-normal:")
            text = re.sub(pattern, lambda _: block, text, flags=re.S)
    return text.encode("utf-8")


def _public_clean_hd_production_sequences(data):
    root = Path(__file__).resolve().parents[2]
    return (root / 'packaging/ios/public-resources/sequences/production-cameos-hd.yaml').read_bytes()


TRANSFORMS = {
    'public-clean-hd-production-sequences': _public_clean_hd_production_sequences,
    "public-clean-content-mod": _public_clean_content_mod,
    "public-clean-sequences": _public_clean_sequences,
    "macos-display-settings": _macos_display_settings,
    "public-clean-cursors": _public_clean_cursors,
    "public-clean-mod": _public_clean_mod,
}


def stage_public_runtime(root, destination, manifest):
    root = Path(root).resolve()
    destination = Path(destination)
    errors = verify_source_manifest(root, manifest)
    if errors:
        raise ValueError("; ".join(errors))
    destination.mkdir(parents=True, exist_ok=True)
    for source_path, entry in zip(public_source_paths(root, manifest), manifest["files"]):
        target = destination / entry["destination"]
        if (public_clean_audit.is_faction_asset(entry["destination"])
                and target.resolve() != destination.resolve() / entry["destination"]):
            raise ValueError(f"linked faction destination: {entry['destination']}")
        target.parent.mkdir(parents=True, exist_ok=True)
        transform = entry.get("transform")
        if transform:
            try:
                data = TRANSFORMS[transform](source_path.read_bytes())
            except KeyError as exc:
                raise ValueError(f"unknown public transform: {transform}") from exc
            if len(data) != entry["size"] or sha256_bytes(data) != entry["sha256"]:
                raise ValueError(f"transformed output drift: {entry['destination']}")
            target.write_bytes(data)
            shutil.copymode(source_path, target)
        else:
            shutil.copy2(source_path, target, follow_symlinks=False)
    return destination


def public_app_plist(version, build):
    return {
        "CFBundleDisplayName": "Nuke Hour",
        "CFBundleExecutable": "NUKE HOUR",
        "CFBundleIconFile": "NUKE-HOUR.icns",
        "CFBundleIdentifier": "com.nukehour.macos.publicclean",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleName": "Nuke Hour",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": str(version),
        "CFBundleVersion": str(build),
        "LSApplicationCategoryType": "public.app-category.games",
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
    }


def public_dmg_name(version):
    return f"NUKE-HOUR-PublicClean-{version}-arm64.dmg"


def build_sbom(root, manifest):
    root = Path(root)
    by_destination = {entry["destination"]: entry for entry in manifest["files"]}
    files = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root).as_posix()
        entry = by_destination.get(relative)
        files.append({
            "path": relative,
            "size": path.stat().st_size,
            "sha256": sha256_file(path),
            "category": entry["category"] if entry else "generated-runtime",
            "license": entry.get("license", "") if entry else "See bundled notices",
        })
    return {"schemaVersion": 1, "product": "NUKE HOUR", "files": files}


def pyinstaller_command(pyinstaller, root, work):
    root = Path(root)
    work = Path(work)
    return [
        str(pyinstaller), "--noconfirm", "--clean", "--windowed", "--onedir",
        "--target-architecture", "arm64", "--name", "NUKE HOUR",
        "--icon", str(root / "launcher_assets/icon.icns"),
        "--distpath", str(work / "dist"),
        "--workpath", str(work / "pyinstaller-work"),
        "--specpath", str(work / "spec"),
        str(root / "launcher.py"),
    ]


def release_metadata(version, build, signing_identity=None, notarized=False):
    return {
        "schemaVersion": 1,
        "product": "NUKE HOUR",
        "profile": "macOS PublicClean",
        "version": str(version),
        "build": int(build),
        "architecture": "arm64",
        "signing": "signed" if signing_identity else "ad-hoc",
        "notarization": "accepted-and-stapled" if notarized else "not-submitted",
        "builtAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


def _run(command, **kwargs):
    print("+", " ".join(str(item) for item in command))
    return subprocess.run([str(item) for item in command], check=True, **kwargs)


def _find_pyinstaller(explicit=None):
    candidates = [
        explicit,
        os.environ.get("PYINSTALLER"),
        shutil.which("pyinstaller"),
        Path(sys.executable).with_name("pyinstaller"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return Path(candidate)
    raise RuntimeError("PyInstaller 6 is required; set PYINSTALLER to its executable")


def _load_version(root):
    with (Path(root) / "packaging/nukehour-version.json").open(encoding="utf-8") as stream:
        payload = json.load(stream)
    return str(payload["version"]), int(payload["build"])


def _latest_version_directory(parent):
    directories = [path for path in Path(parent).iterdir() if path.is_dir()]
    if not directories:
        raise RuntimeError(f"no runtime version found under {parent}")
    return sorted(directories, key=lambda path: tuple(
        int(part) if part.isdigit() else part for part in re.split(r"[.-]", path.name)),
                  reverse=True)[0]


def copy_dotnet_runtime(dotnet_source, destination):
    dotnet_source = Path(dotnet_source)
    destination = Path(destination)
    fxr = _latest_version_directory(dotnet_source / "host/fxr")
    shared = _latest_version_directory(dotnet_source / "shared/Microsoft.NETCore.App")
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(dotnet_source / "dotnet", destination / "dotnet")
    shutil.copytree(fxr, destination / "host/fxr" / fxr.name, symlinks=True)
    shutil.copytree(shared, destination / "shared/Microsoft.NETCore.App" / shared.name,
                    symlinks=True)
    for notice in ("LICENSE.txt", "ThirdPartyNotices.txt"):
        source = dotnet_source / notice
        if source.is_file():
            shutil.copy2(source, destination / notice)


def build_game_app(root, runtime, version, build):
    root = Path(root)
    app = Path(runtime) / "NUKE HOUR GAME.app"
    macos = app / "Contents/MacOS"
    resources = app / "Contents/Resources"
    macos.mkdir(parents=True)
    resources.mkdir(parents=True)
    _run([
        "clang", str(root / "packaging/macos/apphost_ra2.c"),
        "-o", str(macos / "NuclearCrisis"), "-target", "arm64-apple-macos12",
    ])
    plist = public_app_plist(version, build)
    plist.update({
        "CFBundleExecutable": "NuclearCrisis",
        "CFBundleIdentifier": "com.nukehour.macos.publicclean.game",
    })
    with (app / "Contents/Info.plist").open("wb") as stream:
        plistlib.dump(plist, stream, sort_keys=True)
    shutil.copy2(root / "packaging/macos/artwork/NUKE-HOUR.icns", resources / "NUKE-HOUR.icns")
    return app


def build_direct_app(root, app, version, build):
    app = Path(app)
    macos = app / "Contents/MacOS"
    resources = app / "Contents/Resources"
    macos.mkdir(parents=True)
    resources.mkdir(parents=True)
    _run(["clang", str(Path(root) / "packaging/macos/direct_entry.c"),
          "-o", str(macos / "NUKE HOUR"), "-target", "arm64-apple-macos12"])
    with (app / "Contents/Info.plist").open("wb") as stream:
        plistlib.dump(public_app_plist(version, build), stream, sort_keys=True)
    shutil.copy2(Path(root) / "packaging/macos/artwork/NUKE-HOUR.icns", resources / "NUKE-HOUR.icns")
    return app


def _supplement_mix_database(data, root):
    # MIX directories store hashes. Add configuration names, never retail bytes.
    names = set()
    for path in (Path(root) / "mods/ra2/sequences").rglob("*.yaml"):
        names.update(re.findall(r"[A-Za-z0-9_+.-]+\.(?:shp|vxl|hva|pal|mix)", path.read_text()))
    if not names:
        return data
    return data + struct.pack("<I", len(names)) + b"".join(
        name.encode("ascii") + b"\0\0" for name in sorted(names))


def _copy_engine_bin(root, runtime):
    source = Path(root) / "engine/bin"
    required = (
        "OpenRA.dll",
        "OpenRA.Mods.RA2.dll",
        "OpenRA.Platforms.Default.dll",
        "global mix database.dat",
    )
    missing = [name for name in required if not (source / name).is_file()]
    if missing:
        raise RuntimeError("missing built OpenRA files: " + ", ".join(missing))
    shutil.copytree(
        source,
        Path(runtime) / "engine/bin",
        symlinks=True,
        ignore=shutil.ignore_patterns("mods", "*.pdb"),
    )
    (Path(runtime) / "engine/global mix database.dat").write_bytes(
        _supplement_mix_database((source / "global mix database.dat").read_bytes(), root))


def _find_developer_identity():
    # Local source builds always use ad hoc signatures.
    return None


MACH_O_MAGICS = frozenset({
    b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca",
    b"\xca\xfe\xba\xbf", b"\xbf\xba\xfe\xca",
})
NESTED_CODE_BUNDLE_SUFFIXES = frozenset({".app", ".appex", ".framework", ".xpc"})


def _is_mach_o(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        return False
    try:
        with path.open("rb") as stream:
            return stream.read(4) in MACH_O_MAGICS
    except OSError:
        return False


def _nested_signing_targets(app):
    app = Path(app)
    mach_o_files = [path for path in app.rglob("*") if _is_mach_o(path)]
    nested_bundles = [
        path for path in app.rglob("*")
        if path.is_dir() and path.suffix in NESTED_CODE_BUNDLE_SUFFIXES
    ]
    depth_first = lambda path: (-len(path.relative_to(app).parts), path.as_posix())
    return tuple(sorted(mach_o_files, key=depth_first) +
                 sorted(nested_bundles, key=depth_first))


def _require_arm64_code(app):
    """Signing alone accepts Intel-only dependencies in an Apple silicon app."""
    app = Path(app)
    engine = app / "Contents/Resources/runtime/engine/bin"
    for name in ("SDL2.dylib", "freetype6.dylib", "lua51.dylib", "soft_oal.dylib"):
        if not _is_mach_o(engine / name):
            raise RuntimeError(f"Missing or invalid native engine library: {name}")

    for target in _nested_signing_targets(app):
        if target.is_dir():
            continue
        try:
            result = subprocess.run(
                ["/usr/bin/lipo", "-archs", str(target)], check=True,
                capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RuntimeError(f"Cannot inspect architectures: {target.relative_to(app)}") from exc
        if "arm64" not in result.stdout.split():
            raise RuntimeError(
                f"Missing arm64 slice in {target.relative_to(app)} ({result.stdout.strip()}). "
                "Rebuild native dependencies with -p:TargetPlatform=osx-arm64.")


def _sign_app(app, identity):
    targets = (*_nested_signing_targets(app), Path(app))
    for target in targets:
        if identity:
            command = ["codesign", "--force", "--options", "runtime", "--timestamp"]
            if target == Path(app):
                command += ["--entitlements", str(Path(__file__).with_name("dotnet-jit.entitlements"))]
            _run(command + ["--sign", identity, str(target)])
        else:
            _run(["codesign", "--force", "--sign", "-", str(target)])
    _run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)])


def _sign_dmg(dmg, identity):
    if identity:
        _run(["codesign", "--force", "--timestamp", "--sign", identity, str(dmg)])
        _run(["codesign", "--verify", "--verbose=2", str(dmg)])


def _notarize_if_configured(dmg):
    return False


def _write_json(path, payload):
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def build_release(root, output, manifest, pyinstaller=None, dotnet_root=None):
    try:
        from . import public_clean_audit
    except ImportError:
        import public_clean_audit

    root = Path(root).resolve()
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    version, build = _load_version(root)
    dotnet_root = Path(dotnet_root or os.environ.get("DOTNET_ROOT", "/usr/local/share/dotnet"))
    if not (dotnet_root / "dotnet").is_file():
        raise RuntimeError(f".NET runtime not found: {dotnet_root}")

    manifest_errors = verify_source_manifest(root, manifest)
    if manifest_errors:
        raise RuntimeError("; ".join(manifest_errors))

    with tempfile.TemporaryDirectory(prefix="nukehour-public-clean-", dir=output) as temporary:
        work = Path(temporary)
        app = build_direct_app(root, work / "dist/NUKE HOUR.app", version, build)

        contents = app / "Contents"
        resources = contents / "Resources"
        runtime = resources / "runtime"
        resources.mkdir(parents=True, exist_ok=True)
        with (contents / "Info.plist").open("wb") as stream:
            plistlib.dump(public_app_plist(version, build), stream, sort_keys=True)
        shutil.copy2(root / "packaging/macos/artwork/NUKE-HOUR.icns", resources / "NUKE-HOUR.icns")

        stage_public_runtime(root, runtime, manifest)
        from packaging.audit_resource_dependencies import require_dependencies, tree_files
        require_dependencies(tree_files(runtime), root, 'macos', output / 'resource-dependencies-preflight.json')
        _copy_engine_bin(root, runtime)
        native_metal = output / 'native-metal-macosx-arm64'
        _run([sys.executable, root / 'packaging/build_native_metal.py',
              '--sdk', 'macosx', '--arch', 'arm64', '--output', native_metal])
        _run([sys.executable, root / 'packaging/audit_native_metal.py', native_metal,
              '--source-root', root, '--sdk', 'macosx', '--arch', 'arm64',
              '--library-dir', runtime / 'engine/bin', '--resource-dir', runtime / 'metal'])
        copy_dotnet_runtime(dotnet_root, runtime / "dotnet")
        _require_arm64_code(app)

        result = public_clean_audit.audit_app(app, manifest, version)
        if not result.passed:
            public_clean_audit.write_reports(
                result, output / "public-clean-audit.json", output / "public-clean-audit.md")
            raise RuntimeError(f"staged app audit failed with {len(result.errors)} errors")

        identity = _find_developer_identity()
        _sign_app(app, identity)
        metal_receipt = public_clean_audit.native_metal_gate().audit_package(native_metal, root, 'macosx', 'arm64',
            app, runtime / 'engine/bin', runtime / 'metal', signed=True)
        _write_json(output / 'native-metal-signed-receipt.json', metal_receipt)
        signed_result = public_clean_audit.audit_app(app, manifest, version,
            native_metal_receipt=metal_receipt)
        if not signed_result.passed:
            raise RuntimeError("signed app failed PublicClean audit")

        dmg_root = work / "dmg"
        dmg_root.mkdir()
        shutil.copytree(app, dmg_root / "NUKE HOUR.app", symlinks=True)
        os.symlink("/Applications", dmg_root / "Applications")
        dmg = output / public_dmg_name(version)
        _run([
            "hdiutil", "create", "-ov", "-format", "UDZO", "-fs", "HFS+",
            "-volname", "NUKE HOUR", "-srcfolder", str(dmg_root), str(dmg),
        ])
        _sign_dmg(dmg, identity)
        notarized = _notarize_if_configured(dmg)
        final_result = public_clean_audit._audit_dmg(dmg, manifest, version,
            native_metal_receipt=metal_receipt)
        public_clean_audit.write_reports(
            final_result, output / "public-clean-audit.json", output / "public-clean-audit.md")
        if not final_result.passed:
            raise RuntimeError(f"DMG audit failed with {len(final_result.errors)} errors")

        sbom = build_sbom(runtime, manifest)
        _write_json(output / "public-clean-sbom.json", sbom)
        _write_json(output / "build-metadata.json", release_metadata(
            version, build, signing_identity=identity, notarized=notarized))
        digest = sha256_file(dmg)
        (output / f"{dmg.name}.sha256").write_text(
            f"{digest}  {dmg.name}\n", encoding="utf-8")
        return dmg


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--pyinstaller", type=Path)
    parser.add_argument("--dotnet-root", type=Path)
    arguments = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    manifest_path = arguments.manifest or root / "packaging/macos/public_clean_manifest.json"
    manifest = load_source_manifest(manifest_path)
    try:
        dmg = build_release(
            root, arguments.output, manifest,
            pyinstaller=arguments.pyinstaller, dotnet_root=arguments.dotnet_root)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"PublicClean build failed: {exc}", file=sys.stderr)
        return 2
    print(f"PublicClean build complete: {dmg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
