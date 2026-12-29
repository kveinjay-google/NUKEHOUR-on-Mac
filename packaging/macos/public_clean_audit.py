#!/usr/bin/env python3
"""Fail-closed audit for NUKE HOUR macOS PublicClean artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import subprocess
import zipfile
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from packaging import public_bundle_audit as public_assets


# OpenRA-authored support art, verified against the existing provenance ledger.
REVIEWED_SUPPORT_ART = {'mods/ra2/bits/ammopips.shp': '0fc71f5dc70cdf675a68009823184532122e123c88f653d2de82a56125a94a6a', 'mods/ra2/bits/animations/clock.shp': 'a9ba0f3375674c19886baeedae6b7cf62240d42147cd417e2ff835481a2c8117', 'mods/ra2/bits/assaultmove.shp': '61bab48852e042e01dde99a49beed564ee1be4e8f3606c7d2b2fdc869b84e3ce', 'mods/ra2/bits/cameos/acnsicon.shp': '289c6b1d51718f015858c900017f90e3cc83232c1c33d56c207a47c730f39485', 'mods/ra2/bits/cameos/scnsicon.shp': '82da3fd39738ac526710cbab9c774eba5211fd65a80b06672027c1ab2c372cda', 'mods/ra2/bits/camera.shp': 'f07850b1c52f4722578fccabac07760c8fbe66b09d4505964ba9985631f66cb0', 'mods/ra2/bits/isodepth.shp': 'bd1cdb5d8286d389d01e865d97dddddf9ad8ab330915997f330c791b36de73d2', 'mods/ra2/bits/mpspawn.shp': '549d7825b160990e5d85ed8b3add457ca7499736c5acc24cc61504974440d867', 'mods/ra2/bits/pip-disguise.shp': '8d707d8f3970f21b64fc41a4b94efd4488405ac5153333cb3bab0d01c200b102', 'mods/ra2/bits/pipsra.shp': '97f782920a91070682925885b97da1f07630602a0b2cb3f679c0f59dd6ac7472', 'mods/ra2/bits/projectiles/zbomb.shp': '8bf939364cb923c4edc16dcbbbf7681843175d10cc888bc94b3604b8618dacb2', 'mods/ra2/bits/structures/cgwash06_a.shp': '27f70e47ae5e5c9b0fda5e17043b0e9ab5b1204cceed1428340bd724c9409d34', 'mods/ra2/bits/structures/cgwt01.shp': '67093843cda2133326ebf2ee46ca6058b4e73f8f0dbfae94a4cf37e8032a2618', 'mods/ra2/bits/structures/gaweth.shp': 'a9458724c21e2e92e18d6f1f07b6b2bb59166dcbf98fa5a73dc65fa1d01f729a', 'mods/ra2/bits/structures/ngweapbb.shp': '5b5abbf5e2232b536ca151c6146b4cd1109c44043ec15ce751746a0d30822809', 'mods/ra2/bits/undeploy.shp': '9348b415e3f513036892e94a31057ddb34b62c58af14957ed2aa80a9a00130b4', 'mods/ra2/bits/waypoint.shp': '160f3dbd2ce103ce8de0c6a17147c45d25d0bae53a21de63ddd8a40655b24776'}

# Exact original Longmen artwork from the independently reviewed 2026-12-17 ledger
REVIEWED_SUPPORT_ART.update({
    "mods/ra2/bits/longmen/cn-bunker.shp": "488101b14fd1bcae4670254b20cbfe3d0cf49d9cea32546dcda630ae359d56a2",
    "mods/ra2/bits/longmen/cn-gaairc.shp": "e04b332bef34f62308e1f812f6362d39c97083eaa857b0a63629cc32e69423dc",
    "mods/ra2/bits/longmen/cn-naclon.shp": "133206aeede46282179d8f83d7d03e2a7ae7d8145706ac4de8c52b77779c1cc3",
    "mods/ra2/bits/longmen/cn-nacnst.shp": "3c485f95938dd7767ffb0839415e89f54ea0f0a1b1eb96c1e3b9fee2e43c0eff",
    "mods/ra2/bits/longmen/cn-nadept.shp": "972f66bc63e1b23ade1104fff3937f3d10aed0b9ccbe376a24eeac9271323529",
    "mods/ra2/bits/longmen/cn-naflak.shp": "34ea34c765ba20b0b9f65060a1bdd3b74a526b84fab373ccc2a5f715f617c705",
    "mods/ra2/bits/longmen/cn-nahand.shp": "12d81407320f785f3393a2c550dffc33a8533bf67987cc5c513131938f6ee26a",
    "mods/ra2/bits/longmen/cn-nairon.shp": "2a405c950d73160044ff9050fdf079903cacd2aced3bdf3ab6baa8e8077062d2",
    "mods/ra2/bits/longmen/cn-nalasr.shp": "f7102dbc4150bf94beff63785d45c53a9dbaed5c8215bb12a5031f6ead16becd",
    "mods/ra2/bits/longmen/cn-namisl.shp": "53ff2fbe7d5e5c886749a4b70a0f1ec1246c9fea6fa7a74dfbe6fec96dcf5480",
    "mods/ra2/bits/longmen/cn-nanrct.shp": "68bd2859e7a364605704d4be6628d948b9b524959f78406a5895c5a21bb13663",
    "mods/ra2/bits/longmen/cn-napowr.shp": "9d846ddd3765d1e6ada257ba431a201ed87916105ab8254c672a8662c3e3d46c",
    "mods/ra2/bits/longmen/cn-naradr.shp": "f784adb278a4f850b82977611da3e3586df4f7d2c7e3d23919d0a8b0c60226ab",
    "mods/ra2/bits/longmen/cn-narefn.shp": "cd466f5db76dc98ac371eae0e10e78ff2869e00e6eb83a003253aff800b932a0",
    "mods/ra2/bits/longmen/cn-natech.shp": "965079870b09f47a64b2caad33ed660ae92811bb92192fad4a8777893f8f2fe7",
    "mods/ra2/bits/longmen/cn-nawall.shp": "1f62899ba758828e6f875db69f5cc687d6dfce49a48f9668393ce7d7b808b6cc",
    "mods/ra2/bits/longmen/cn-naweap.shp": "ff029bd0f349172cc7c270b414cae2861a07b1c89067622cb41e6b197114a50f",
    "mods/ra2/bits/longmen/cn-nayard.shp": "d54c3830cd51deb483ea4ad590d1f0292b529774d68f0592a157861f4a36e93d",
    "mods/ra2/bits/longmen/cn-sense56.shp": "38a77153c7877878f41dd69b5084832c56d85cb0984331ab605d93a071d03b1f",
    "mods/ra2/bits/longmen/cn-shelter56.shp": "25c8347f5b6e25a98d872081a0651c60820bfd04c5000fb1223d0d6562aec6d8",
    "mods/ra2/bits/longmen/cn-tesla.shp": "ef56634748ab844a32d643509506e052b77868f0b1ccbb2cc934e5ba17385cd7"
})

RUNTIME_PREFIX = "Contents/Resources/runtime/"
EASTASIA_NOTICE_SOURCE = "ios/OpenRA.iOS/" + public_assets.EASTASIA_NOTICE


def is_faction_asset(name):
    return (public_assets._frontier_path(name)
            or name.casefold().startswith(public_assets.EASTASIA_SCOPE + "/")
            or name.casefold() == public_assets.EASTASIA_NOTICE.casefold())


def reviewed_faction_art():
    """Build canonical macOS copy records from the same independent ledgers as iOS."""
    approved = {}
    for name, record in public_assets._frontier_records().items():
        entry = record.copy()
        entry["destination"] = entry.pop("path")
        entry["source"] = name
        approved[name] = entry
    for name, record in public_assets._eastasia_records().items():
        entry = {key: record[key] for key in ("path", "size", "sha256", "license", "origin")}
        entry["category"] = ("redistributable-third-party" if record["origin"] == "adapted-photo-and-model"
                             else "project-original")
        entry.update(public=True, sourceReference="packaging/eastasia/asset-ledger.json",
                     provenance=" | ".join(record[key] for key in ("attribution", "sourceReference", "evidence")))
        if not public_assets._eastasia_entry_matches(entry, record, name):
            raise ValueError(f"unreviewed East Asia resource: {name}")
        entry["destination"] = entry.pop("path")
        entry["source"] = name
        approved[name] = entry
    notice = public_assets.EASTASIA_NOTICE
    approved[notice] = {
        "source": EASTASIA_NOTICE_SOURCE, "destination": notice,
        "category": "project-original", "origin": "notice", "public": True,
        "license": "East Asia Storm credits and license notices",
        "sourceReference": "packaging/eastasia/asset-ledger.json",
        "sha256": public_assets.EASTASIA_NOTICE_SHA256, "size": 3985,
    }
    return approved


def is_reviewed_support_art(relative, digest, approved=None):
    if is_faction_asset(relative):
        if approved is None:
            approved = reviewed_faction_art()
        record = approved.get(relative)
        return record is not None and record["sha256"] == digest
    return bool(digest) and REVIEWED_SUPPORT_ART.get(relative.removeprefix(RUNTIME_PREFIX)) == digest


def _missing_faction_art(approved, seen, *, frontiers=False, eastasia=False):
    frontiers |= any(public_assets._frontier_path(name) for name in seen)
    eastasia |= public_assets.EASTASIA_NOTICE in seen or any(
        name.startswith(public_assets.EASTASIA_SCOPE + "/") for name in seen)
    for name in sorted(approved.keys() - seen):
        required = frontiers if public_assets._frontier_path(name) else eastasia
        if required:
            yield name


def validate_faction_manifest(manifest, approved=None):
    """Require the full reviewed sets, original paths, attribution and byte-identical copies."""
    if approved is None:
        approved = reviewed_faction_art()
    seen = set()
    full_release = manifest.get("profile") == "macOS PublicClean"
    frontiers = full_release
    for entry in manifest.get("files", []):
        source, target = entry.get("source", ""), entry["destination"]
        names = [os.path.normpath(name).casefold() for name in (source, target)]
        if any(name.startswith(public_assets.FRONTIER_SCOPE + "/") for name in names):
            frontiers = True
        if not (any(is_faction_asset(name) for name in names) or EASTASIA_NOTICE_SOURCE.casefold() in names):
            continue
        record = approved.get(target)
        if (not record or target in seen or type(entry.get("size")) is not int
                or entry.get("public") is not True or entry.get("bundle", True) is not True
                or any(key in entry for key in ("transform", "sourceSize", "sourceSha256"))
                or any(entry.get(key) != value for key, value in record.items())):
            raise ValueError(f"unreviewed faction source or destination: {target}")
        seen.add(target)
    missing = list(_missing_faction_art(approved, seen, frontiers=frontiers, eastasia=full_release))
    if missing:
        raise ValueError(f"missing faction assets ({len(missing)}): {missing[:5]}")


def _faction_symlink(relative):
    # rglob will not descend into a linked directory. Reject the ancestor itself.
    name = relative.casefold()
    return is_faction_asset(name) or any((scope.casefold() + "/").startswith(name + "/")
        for scope in (public_assets.FRONTIER_SCOPE, public_assets.EASTASIA_SCOPE, public_assets.EASTASIA_NOTICE))


def _safe_link(path, relative, resolved_root, *, app=False):
    """No aliases into or out of a reviewed pack, including symlinked parent folders."""
    def protected(name):
        if app and RUNTIME_PREFIX.startswith(name + "/"):
            return True
        return _faction_symlink(name.removeprefix(RUNTIME_PREFIX) if app else name)

    if protected(relative):
        return False
    try:
        target = path.resolve(strict=True).relative_to(resolved_root).as_posix()
    except (OSError, ValueError, RuntimeError):
        return False
    return not protected(target)


def _verify_faction_file(path, relative, approved):
    record = approved.get(relative)
    return (record is not None and path.stat().st_size == record["size"]
            and sha256_file(path) == record["sha256"])


RETAIL_EXTENSIONS = frozenset({
    ".aud", ".bag", ".bik", ".hva", ".idx", ".mix", ".shp", ".vqa",
    ".vxl", ".wsa",
})
MAP_EXTENSIONS = frozenset({".map", ".mpr", ".oramap", ".yrm", ".zip"})
PYINSTALLER_STDLIB_ARCHIVE = "Contents/Resources/base_library.zip"
FIRST_PARTY_DEMO_PATHS = frozenset({
    "demo/NukeHourDemo.zip", "Contents/Resources/runtime/demo/NukeHourDemo.zip",
})
# Explicit project-original data exception. A same-name replacement remains denied.
FIRST_PARTY_DEMO_SHA256 = "b8bf27df84cdb21b84382816b5de805b831f8049be4f94a61f55694907be9a99"
GENERATED_PREFIXES = ("engine/bin/", "dotnet/", "NUKE HOUR GAME.app/")
GENERATED_FILES = frozenset({"engine/global mix database.dat",
    "metal/openra.metallib", "metal/build-identity-arm64.json"})
FORBIDDEN_COMPONENTS = frozenset({
    ".git", "__pycache__", "Content", "Logs", "Replays", "Saves", "maps",
})
PUBLIC_CATEGORIES = frozenset({
    "engine-source", "project-original", "redistributable-third-party",
    "user-reference-restored",
})
EXPECTED_DMG_ENTRIES = frozenset({
    "NUKE HOUR.app", "Applications", ".background", ".VolumeIcon.icns", ".fseventsd",
})


@dataclass(frozen=True)
class AuditError:
    code: str
    path: str
    detail: str = ""


@dataclass(frozen=True)
class AuditedFile:
    path: str
    size: int
    sha256: str
    category: str
    license: str


@dataclass(frozen=True)
class AuditResult:
    errors: tuple[AuditError, ...] = ()
    files: tuple[AuditedFile, ...] = ()

    @property
    def passed(self):
        return not self.errors


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def native_metal_gate():
    # Support both module invocation and this file's direct command-line entry.
    import importlib.util
    spec = importlib.util.spec_from_file_location('native_metal_gate',
        Path(__file__).resolve().parents[1] / 'audit_native_metal.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_manifest(path):
    with Path(path).open(encoding="utf-8") as stream:
        manifest = json.load(stream)
    _manifest_entries(manifest)
    return manifest


def _manifest_entries(manifest):
    if manifest.get("schemaVersion") != 1:
        raise ValueError("PublicClean manifest must use schemaVersion 1")
    validate_faction_manifest(manifest)
    entries = {}
    for entry in manifest.get("files", []):
        destination = PurePosixPath(entry["destination"]).as_posix()
        if destination.startswith("../") or destination.startswith("/"):
            raise ValueError(f"manifest destination escapes runtime: {destination}")
        if destination in entries:
            raise ValueError(f"duplicate manifest destination: {destination}")
        if entry.get("category") not in PUBLIC_CATEGORIES:
            raise ValueError(f"non-public manifest category: {destination}")
        entries[destination] = entry
    return entries


def _is_generated(relative):
    return relative in GENERATED_FILES or any(
        relative.startswith(prefix) for prefix in GENERATED_PREFIXES)


def audit_runtime(root, manifest):
    root = Path(root)
    resolved_root = root.resolve()
    entries = _manifest_entries(manifest)
    approved = reviewed_faction_art()
    errors = []
    files = []
    seen = set()

    if not root.is_dir():
        return AuditResult((AuditError("runtime-missing", str(root)),), ())

    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root).as_posix()
        parts = PurePosixPath(relative).parts
        if path.is_symlink() and not _safe_link(path, relative, resolved_root):
            errors.append(AuditError("unsafe-symlink", relative))
            continue
        if path.is_dir():
            continue
        if not path.is_file():
            errors.append(AuditError("special-file", relative))
            continue

        suffix = path.suffix.lower()
        if is_faction_asset(relative):
            if not _verify_faction_file(path, relative, approved):
                errors.append(AuditError("unreviewed-faction-art", relative))
                continue
        elif suffix in RETAIL_EXTENSIONS and not is_reviewed_support_art(relative, sha256_file(path)):
            errors.append(AuditError("retail-resource", relative, suffix))
            continue
        if suffix in MAP_EXTENSIONS and not _is_first_party_demo(path, relative):
            errors.append(AuditError("bundled-map", relative, suffix))
            continue
        if any(component in FORBIDDEN_COMPONENTS for component in parts):
            errors.append(AuditError("developer-resource", relative))
            continue

        entry = entries.get(relative)
        if entry is None:
            if not _is_generated(relative):
                errors.append(AuditError("unlisted-resource", relative))
            continue

        seen.add(relative)
        actual_size = path.stat().st_size
        if actual_size != entry.get("size"):
            errors.append(AuditError(
                "size-mismatch", relative,
                f"expected {entry.get('size')!r}, got {actual_size}"))
            continue
        actual_hash = sha256_file(path)
        if actual_hash != str(entry.get("sha256", "")).lower():
            errors.append(AuditError("hash-mismatch", relative))
            continue
        files.append(AuditedFile(
            relative, actual_size, actual_hash, entry["category"], entry.get("license", "")))

    for relative in sorted(set(entries) - seen):
        errors.append(AuditError("manifest-file-missing", relative))

    return AuditResult(tuple(errors), tuple(files))


def _merge(*results):
    return AuditResult(
        tuple(error for result in results for error in result.errors),
        tuple(file for result in results for file in result.files),
    )


def audit_prohibited_tree(root):
    root = Path(root)
    resolved_root = root.resolve()
    approved = reviewed_faction_art()
    seen = set()
    errors = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root).as_posix()
        runtime_path = relative.removeprefix(RUNTIME_PREFIX)
        if path.is_symlink():
            if not _safe_link(path, relative, resolved_root, app=True):
                errors.append(AuditError("unsafe-symlink", relative))
            continue
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if is_faction_asset(runtime_path):
            if relative.startswith(RUNTIME_PREFIX) and _verify_faction_file(path, runtime_path, approved):
                seen.add(runtime_path)
            else:
                errors.append(AuditError("unreviewed-faction-art", relative))
        elif suffix in RETAIL_EXTENSIONS and not is_reviewed_support_art(relative, sha256_file(path)):
            errors.append(AuditError("retail-resource", relative, suffix))
        elif (suffix in MAP_EXTENSIONS and not _is_pyinstaller_stdlib_archive(path, relative)
              and not _is_first_party_demo(path, relative)):
            errors.append(AuditError("bundled-map", relative, suffix))
        elif any(component in FORBIDDEN_COMPONENTS for component in path.relative_to(root).parts):
            errors.append(AuditError("developer-resource", relative))
    for missing in _missing_faction_art(approved, seen):
        errors.append(AuditError("manifest-file-missing", RUNTIME_PREFIX + missing))
    return AuditResult(tuple(errors), ())


def _is_first_party_demo(path, relative):
    if relative not in FIRST_PARTY_DEMO_PATHS or path.stat().st_size != 26233:
        return False
    return hashlib.sha256(path.read_bytes()).hexdigest() == FIRST_PARTY_DEMO_SHA256


def _is_pyinstaller_stdlib_archive(path, relative):
    if relative != PYINSTALLER_STDLIB_ARCHIVE or path.stat().st_size > 16 * 1024 * 1024:
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            names = set()
            for entry in archive.infolist():
                name = entry.filename
                parts = PurePosixPath(name).parts
                if (entry.is_dir() or not parts or name.startswith("/") or
                        "\\" in name or ".." in parts or
                        PurePosixPath(name).suffix != ".pyc" or
                        name in names or entry.file_size > 4 * 1024 * 1024):
                    return False
                names.add(name)
            return bool(names)
    except (OSError, zipfile.BadZipFile):
        return False


def audit_app(app, manifest, version, require_executable=True, native_metal_receipt=None):
    app = Path(app)
    errors = []
    plist_path = app / "Contents" / "Info.plist"
    try:
        with plist_path.open("rb") as stream:
            plist = plistlib.load(stream)
    except (OSError, plistlib.InvalidFileException) as exc:
        return AuditResult((AuditError("invalid-plist", str(plist_path), str(exc)),), ())

    for key in ("CFBundleDisplayName", "CFBundleName"):
        value = str(plist.get(key, ""))
        if "RA2" in value.upper():
            errors.append(AuditError("visible-ra2-brand", key, value))
        if value.casefold() != "Nuke Hour".casefold():
            errors.append(AuditError("unexpected-brand", key, value))
    if str(plist.get("CFBundleShortVersionString", "")) != str(version):
        errors.append(AuditError(
            "version-mismatch", "CFBundleShortVersionString",
            str(plist.get("CFBundleShortVersionString", ""))))

    executable_name = plist.get("CFBundleExecutable", "NUKE HOUR")
    executable = app / "Contents" / "MacOS" / executable_name
    if require_executable:
        if not executable.is_file() or not os.access(executable, os.X_OK):
            errors.append(AuditError("executable-missing", str(executable)))
        else:
            inspected = subprocess.run(
                ["file", str(executable)], capture_output=True, text=True, check=False)
            if inspected.returncode or "arm64" not in inspected.stdout:
                errors.append(AuditError("wrong-architecture", str(executable), inspected.stdout.strip()))

    import importlib.util
    spec = importlib.util.spec_from_file_location("hd_cameo_gate", Path(__file__).resolve().parents[1] / "audit_hd_production_icons.py")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    try:
        gate.audit(app / "Contents/Resources/runtime/mods/ra2")
        from packaging.audit_building_registration import audit as audit_registration
        audit_registration(app / "Contents/Resources/runtime/mods/ra2")
        from packaging.audit_network_payload import audit as audit_network
        audit_network(app / "Contents/Resources/runtime/mods/ra2")
    except (ValueError, OSError, KeyError) as exc:
        errors.append(AuditError("hd-production-icons", str(app), str(exc)))
    try:
        from packaging.audit_save_compatibility import audit as audit_saves
        audit_saves(app / "Contents/Resources/runtime/engine/bin")
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        errors.append(AuditError("save-compatibility", str(app), str(exc)))
    runtime = app / "Contents/Resources/runtime"
    from packaging.audit_resource_dependencies import audit_files, tree_files
    dependencies = audit_files(tree_files(runtime), Path(__file__).resolve().parents[2], 'macos')
    errors.extend(AuditError('resource-dependency', error.get('path', str(runtime)), json.dumps(error))
                  for error in dependencies['errors'])
    runtime_result = audit_runtime(app / "Contents" / "Resources" / "runtime", manifest)
    if native_metal_receipt is not None:
        errors.extend(AuditError('native-metal-identity', str(app), message)
                      for message in native_metal_gate().audit_receipt(app, native_metal_receipt))
    return _merge(AuditResult(tuple(errors), ()), audit_prohibited_tree(app), runtime_result)


def audit_dmg_inventory(entries):
    names = set(entries)
    errors = [
        AuditError("unexpected-dmg-entry", name)
        for name in sorted(names - EXPECTED_DMG_ENTRIES)
    ]
    errors.extend(
        AuditError("missing-dmg-entry", name)
        for name in sorted({"NUKE HOUR.app", "Applications"} - names)
    )
    return AuditResult(tuple(errors), ())


def write_reports(result, json_path, markdown_path):
    json_path = Path(json_path)
    markdown_path = Path(markdown_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "passed": result.passed,
        "errors": [asdict(error) for error in result.errors],
        "files": [asdict(file) for file in result.files],
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# macOS PublicClean Audit", "",
        f"Result: **{'PASS' if result.passed else 'FAIL'}**", "",
        f"Audited manifest files: {len(result.files)}", f"Errors: {len(result.errors)}", "",
    ]
    if result.errors:
        lines.extend(["## Errors", ""])
        lines.extend(
            f"- `{error.code}` `{error.path}` {error.detail}" for error in result.errors)
        lines.append("")
    markdown_path.write_text("\n".join(lines), encoding="utf-8")


def _audit_dmg(dmg, manifest, version, native_metal_receipt=None):
    # macOS may deny mounting HFS images inside another external filesystem.
    # Use DiskImages' normal mount location and obtain it from structured output.
    attached = subprocess.run([
        "hdiutil", "attach", "-readonly", "-nobrowse", "-plist", str(dmg),
    ], check=True, capture_output=True)
    payload = plistlib.loads(attached.stdout)
    mountpoints = [Path(e["mount-point"]) for e in payload.get("system-entities", [])
                   if "mount-point" in e]
    if len(mountpoints) != 1:
        raise ValueError("Expected exactly one mounted public DMG volume")
    mountpoint = mountpoints[0]
    try:
        inventory = audit_dmg_inventory(path.name for path in mountpoint.iterdir())
        return _merge(inventory, audit_app(mountpoint / "NUKE HOUR.app", manifest, version,
            native_metal_receipt=native_metal_receipt))
    finally:
        subprocess.run(["hdiutil", "detach", str(mountpoint)], check=True,
                       capture_output=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--runtime", type=Path)
    target.add_argument("--app", type=Path)
    target.add_argument("--dmg", type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--version", default="1.0.3")
    parser.add_argument("--json-report", type=Path)
    parser.add_argument("--markdown-report", type=Path)
    arguments = parser.parse_args(argv)
    manifest = load_manifest(arguments.manifest)
    if arguments.runtime:
        result = audit_runtime(arguments.runtime, manifest)
    elif arguments.app:
        result = audit_app(arguments.app, manifest, arguments.version)
    else:
        result = _audit_dmg(arguments.dmg, manifest, arguments.version)
    if arguments.json_report and arguments.markdown_report:
        write_reports(result, arguments.json_report, arguments.markdown_report)
    if result.passed:
        print("macOS PublicClean audit PASS")
        return 0
    for error in result.errors:
        print(f"{error.code}: {error.path} {error.detail}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
