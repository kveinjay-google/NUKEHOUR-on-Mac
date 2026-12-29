"""Read-only inventory for the original NUKE HOUR macOS 1.0.25 source and a win-x64 port.

Use Python 3.9+ with -B. No extraction, subprocesses, downloads, builds or game launches.
Exit 0 = listed reference inputs present, 1 = gaps, 2 = invalid input.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile


SOURCE_SHA = "b84d9eb4a509f31a8a5e578ebf2255e1cbaadd8f3e411b17aae01da7415739cc"
ROOT = "NUKE-HOUR-macOS-1.0.25-arm64-source/"
LAUNCHER = "engine/OpenRA.WindowsLauncher/"
# Reference source hashes are normalized to LF so Windows Git checkouts work too.
EXTERNAL = {
    "App.config": "613aa03fadbae392bd180126fe3867dde0a957d571d38e39b9ff9b69f09b4ec1",
    "OpenRA.WindowsLauncher.csproj": "edcaaea7506cda140d28bf14845c3e599deac58f48d02a46cf0d766a6cdd03c5",
    "Program.cs": "1bf9ea87342bbfe1f6896b744a4f82e1922fc19240c4349aef420efd99d7587f",
}
# Local reference from the four pinned NuGet packages. These are not Mac release hashes.
NATIVE = {
    "openra-eluant/1.0.22": {
        "lua51.dll": "a8f0a535d3e70213d9a07dd1db8381611f9462b0a1fa76c81a1e295b3232af0c"},
    "openra-freetype6/1.0.11": {
        "freetype6.dll": "01fa0910c00291d5862ad24f431103dbe37ef2455c99c4a2761fa8d240004ec8"},
    "openra-openal-cs/1.0.22": {
        "soft_oal.dll": "4e2d830d2a3aa85bf17033aa50745e7c1a8bb11ae350fe14fedd2a1292a6e0e8"},
    "openra-sdl2-cs/1.0.42": {
        "SDL2.dll": "ee2a49a5b731b6a8d955ab3bc4e7c86af57006aadc72f5362916e26ae3bb7b44",
        "libEGL.dll": "b33812ead48dc5b53ed0c7acd41242bf7acf39c36bc9cef0699ca453538547c2",
        "libGLESv2.dll": "32ba3a86d474add7be321b8c6c7e20022c595759178d6093584d8488ae5ebc7b"},
}


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def x64_pe(path):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        if stream.read(2) != b"MZ":
            return False
        stream.seek(60)
        stream.seek(int.from_bytes(stream.read(4), "little"))
        return stream.read(6) == b"PE\x00\x00\x64\x86"


def inspect(args):
    # Validate before reading paths from the ZIP. Do not accept a modified archive.
    if digest(args.source_zip) != SOURCE_SHA:
        raise ValueError("Use the original PublicClean 1.0.25 source ZIP")
    with ZipFile(args.source_zip) as source:
        names = {n[len(ROOT):] for n in source.namelist() if n.startswith(ROOT)}
        profile = json.loads(source.read(ROOT + "release-inputs.json"))
        sdk = json.loads(source.read(ROOT + "global.json"))["sdk"]
        packages = json.loads(source.read(ROOT + "nuget-dependencies.json"))["packages"]
    projects = profile["projects"] + profile["projectReferences"]
    gaps = []
    report = {
        "scope": "Original inputs only. No Win build, runtime test, or release approval.",
        "source_sha256": SOURCE_SHA,
        "mac_compiler_options": profile["compilerOptions"],
        "sdk_pin": sdk,
        "product_projects": projects,
        "external_to_zip": [LAUNCHER + name for name in EXTERNAL if LAUNCHER + name not in names],
        "mac_data_outside_zip": len(set(profile["data"]) - names),
        "windows_candidate": {
            "rid": "win-x64", "TargetPlatform": "win-x64", "configuration": "Release",
            "launcher_properties": ["LauncherName", "LauncherIcon", "DisplayName", "ModID=ra2", "FaqUrl"],
            "manual_steps": ["Python 3 inventory hook", "Windows public manifest", "Windows import UI",
                             "runtime and save compatibility", "signing and real-device QA"],
        },
        "gaps": gaps,
    }
    if args.tree:
        # Only inspect the existence of data paths, never read player content.
        missing = sum(not (args.tree / name).is_file() for name in profile["data"])
        report["mac_reference_data_missing_from_tree"] = missing
        if missing:
            gaps.append("Mac reference data incomplete. Recheck Windows manifest separately.")
        for name in projects + ["packaging/check_unit_inventory.py", "engine/Directory.Build.props"]:
            if not (args.tree / name).is_file():
                gaps.append("Missing source " + name)
    else:
        gaps.append("Extracted source and reference data inventory skipped. Supply --tree.")
    launcher = args.launcher_dir or (args.tree / LAUNCHER if args.tree else None)
    for name, expected in EXTERNAL.items():
        if not launcher or not (launcher / name).is_file():
            gaps.append("Missing " + LAUNCHER + name)
        elif hashlib.sha256((launcher / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != expected:
            gaps.append("Changed launcher source, review " + name)
    if not x64_pe(args.dotnet_root / "dotnet.exe"):
        gaps.append("Windows x64 dotnet.exe not detected")
    if not (args.dotnet_root / "sdk" / sdk["version"] / "dotnet.dll").is_file():
        gaps.append("Missing pinned SDK " + sdk["version"])
    # Reproducibility inventory for the original net6.0 target, not a production runtime choice.
    for pack, suffix in [
        ("Microsoft.NETCore.App.Ref", "ref/net6.0/System.Runtime.dll"),
        ("Microsoft.NETCore.App.Host.win-x64", "runtimes/win-x64/native/apphost.exe"),
        ("Microsoft.NETCore.App.Runtime.win-x64", "runtimes/win-x64/native/coreclr.dll"),
    ]:
        if not any((base / "6.0.36" / suffix).is_file() for base in
                   [args.dotnet_root / "packs" / pack, args.nuget / pack.lower()]):
            gaps.append("Missing historical self-contained reference input " + pack + "/6.0.36")
    # Compare NuGet's contentHash metadata, not the raw signed NUPKG hash.
    missing_packages, changed_packages = [], []
    for package, expected in packages.items():
        metadata = args.nuget / package.lower() / ".nupkg.metadata"
        if not metadata.is_file():
            missing_packages.append(package)
        elif json.loads(metadata.read_bytes()).get("contentHash") != expected:
            changed_packages.append(package)
    report["nuget_metadata"] = {"reference_count": len(packages), "missing": missing_packages,
                                "changed": changed_packages}
    if missing_packages or changed_packages:
        gaps.append("Review NuGet metadata. Recheck actual project.assets.json after restore.")
    checked = []
    for package, libraries in NATIVE.items():
        for name, expected in libraries.items():
            path = args.nuget / package / "native" / "win-x64" / name
            if not x64_pe(path) or digest(path) != expected:
                gaps.append("Missing or changed x64 native DLL " + name)
            else:
                checked.append(name)
    report["verified_native_x64"] = checked
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_zip", type=Path)
    parser.add_argument("--tree", type=Path, help="Extracted source root with release-inputs.json")
    parser.add_argument("--launcher-dir", type=Path, help="Directory with the three original WindowsLauncher files")
    default_sdk = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "dotnet" if os.name == "nt" else Path.home() / ".dotnet"
    parser.add_argument("--dotnet-root", type=Path, default=Path(os.environ.get("DOTNET_ROOT", default_sdk)))
    parser.add_argument("--nuget", type=Path, default=Path(os.environ.get("NUGET_PACKAGES", Path.home() / ".nuget/packages")))
    try:
        report = inspect(parser.parse_args())
    except (OSError, BadZipFile, KeyError, ValueError) as error:
        print("Invalid or unreadable input: " + type(error).__name__, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 1 if report["gaps"] else 0


if __name__ == "__main__":
    sys.exit(main())
