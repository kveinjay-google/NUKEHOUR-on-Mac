"""Build an isolated Windows x64 QA tree. Never launch, sign, publish or install it."""
# NUKE HOUR, 2026-12-29. SPDX-License-Identifier: GPL-3.0-only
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

OVERLAY = Path(__file__).resolve().parent
ROOT = OVERLAY.parent
SOURCE_LIST = "ee1e44df973eedf8b17ada283e6d158ba666ddfc17f72987a1bba2d4a432f6b8"
LAUNCHER = "engine/OpenRA.WindowsLauncher/OpenRA.WindowsLauncher.csproj"
DATABASE = "engine/global mix database.dat"
MOD = "mods/ra2/mod.yaml"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def child(root, name):
    key = PurePosixPath(name)
    require(name and str(key) == name and not key.is_absolute() and ".." not in key.parts
            and ":" not in name and "\\" not in name, f"Unsafe relative path {name}")
    path = root / key
    require(path.resolve() == path and not path.is_symlink(), f"Linked path {name}")
    return path


def copy_checked(base, name, expected, target=None, size=None):
    path = child(base, name)
    require(path.is_file() and (size is None or size == path.stat().st_size)
            and digest(path) == expected, f"Input differs or missing: {name}")
    if target is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        with path.open("rb") as source, target.open("xb") as output:
            shutil.copyfileobj(source, output)
        require(digest(target) == expected, f"Copy differs: {name}")


def original_sources(src):
    name = "SOURCE-SHA256.txt"
    copy_checked(ROOT, name, SOURCE_LIST, src / name)
    entries = (src / name).read_text(encoding="utf-8").splitlines()
    require(len(entries) == 2498, "Source inventory changed")
    for line in entries:
        expected, name = line.split("  ", 1)
        copy_checked(ROOT, name, expected, child(src, name))


def restore(src, inputs, app, profile, builder):
    manifest = src / "packaging/macos/public_clean_manifest.json"
    require(digest(manifest) == profile["manifest"], "Release manifest changed")
    plan = builder.load_source_manifest(manifest)
    if app:
        info = plistlib.loads(child(app, "Contents/Info.plist").read_bytes())
        require(profile["bundle"].items() <= info.items(), "Expected PublicClean 1.0.25 (25)")
    rows = {r["source"]: r for r in plan["files"] + profile["extras"]}
    require(len(profile["data"]) == 2306, "Release data inventory changed")
    for name in profile["data"]:
        row = rows[name]
        require("transform" not in row and "sourceSha256" not in row, "Unexpected binary transform")
        relative = row.get("appPath", "Contents/Resources/runtime/" + row["destination"]) if app else name
        copy_checked(app or inputs, relative, row["sha256"], child(src, name), row["size"])
    errors = builder.verify_source_manifest(src, plan)
    require(not errors, str(errors[:3]))
    return plan


def run(src, title, args, timeout=300):
    log = src.parent / "logs" / (title + ".log")
    print(title, flush=True)
    with log.open("xb") as output:
        proc = subprocess.Popen(args, cwd=src, stdout=output, stderr=subprocess.STDOUT,
                                start_new_session=os.name != "nt")
        try:
            code = proc.wait(timeout=timeout)
        except BaseException:
            if proc.poll() is None:
                if os.name == "nt":
                    stop = Path(os.environ["SystemRoot"]) / "System32/taskkill.exe"
                    subprocess.run([stop, "/PID", str(proc.pid), "/T", "/F"], timeout=20, check=True)
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=15)
            raise
    if code:
        raise RuntimeError(f"{title} failed ({code}), see {log}")


def patch(src, spec):
    origin = read(OVERLAY / "origin.json")
    ui = read(OVERLAY / "import-origin.json")
    hashes = {**origin["overlay"], **ui["patch"], "windows-audit.patch": spec["auditPatch"]}
    for name, sha in hashes.items():
        target = child(src, name) if name.startswith("engine/OpenRA.WindowsLauncher/") else None
        copy_checked(OVERLAY, name, sha, target)
    for name, sha in ui["original"].items():
        if sha is None:
            require(not child(src, name).exists(), f"Expected fresh sources {name}")
        else:
            copy_checked(src, name, sha)
    patches = [OVERLAY / name for name in hashes if name.endswith(".patch")]
    require(len(patches) == 3, "Expected three overlays")
    command = ["git", "-c", "core.autocrlf=false", "apply", "--whitespace=error-all"]
    run(src, "patch-check", [*command, "--check", *patches], 30)
    run(src, "patch", [*command, *patches], 30)
    result = {**ui["overlay"], **spec["auditResults"], "engine/OpenRA.Game/Platform.cs": origin["patchedPlatform"]}
    for name, sha in result.items():
        copy_checked(src, name, sha)


def build(src, profile, spec):
    exe = shutil.which("dotnet")
    require(exe and Path(exe).is_absolute(), "Put the pinned x64 SDK on PATH")
    os.environ["DOTNET_ROOT"] = str(Path(exe).resolve().parent)
    run(src, "sdk", [exe, "--version"], 30)
    require((src.parent / "logs/sdk.log").read_text(encoding="utf-8-sig").strip().splitlines()[-1]
            == read(src / "global.json")["sdk"]["version"], "Unexpected .NET SDK")
    output = src / "engine/bin"
    common = ["-c", "Release", "-r", "win-x64", "--no-self-contained", "-m:1", "-nodeReuse:false",
              "-p:UseSharedCompilation=false", "-p:BuildInParallel=false", "-p:RestoreDisableParallel=true",
              "-p:TargetPlatform=win-x64", "-p:AppendRuntimeIdentifierToOutputPath=false", "-p:RollForward=Major",
              "-p:NukeHourWindowsQA=true", "-p:NukeHourEngineOutputPath=" + str(output),
              "-p:PathMap=" + str(src) + "=/_/nukehour"]
    projects = profile["projects"] + [LAUNCHER]
    for project in projects:
        run(src, Path(project).stem, [exe, "build", project, *common], 900)
    verify_nuget(src, profile, spec)
    copy_checked(src, DATABASE, next(x["sha256"] for x in profile["extras"] if x["source"] == DATABASE),
                 output / Path(DATABASE).name)


def verify_nuget(src, profile, spec):
    expected = {**read(src / "nuget-dependencies.json")["packages"], **spec["nugetAdditions"]}
    resolved = {}
    for project in profile["projects"] + [LAUNCHER] + profile["projectReferences"]:
        libs = read((src / project).parent / "obj/project.assets.json")["libraries"]
        for key, row in libs.items():
            if row["type"] == "package":
                require(expected.get(key) == row["sha512"], f"Changed NuGet package {key}")
                resolved[key] = row["sha512"]
    require(resolved == expected and len(expected) == 50, "Unexpected dependency inventory")


def stage(src, dest, plan, builder, spec):
    from check_windows import NATIVE, x64_pe

    pending = set()
    for row in plan["files"]:
        name = row["destination"]
        if not (name.startswith(("mods/", "engine/", "licenses/")) or name == "LICENSE"):
            continue
        target = child(dest, name)
        target.parent.mkdir(parents=True, exist_ok=True)
        if "transform" in row:
            data = builder.TRANSFORMS[row["transform"]](child(src, row["source"]).read_bytes())
            require(len(data) == row["size"] and hashlib.sha256(data).hexdigest() == row["sha256"],
                    f"Changed transformation: {name}")
            pending.add(name)
            if name == MOD:
                original = b"DisplayVersion: NUKE HOUR macOS 1.0.25 (Build 25)"
                require(data.count(original) == 1, "Unexpected display version")
                data = data.replace(original, b"DisplayVersion: NUKE HOUR Windows x64 QA (25)")
            with target.open("xb") as output:
                output.write(data)
        else:
            copy_checked(src, row["source"], row["sha256"], target, row["size"])
    require(len(pending) == 7 and MOD in pending, "Missing public transforms")
    mod = (dest / MOD).read_text(encoding="utf-8")
    require("Version: nukehour-storage-v1\n" in mod, "Save namespace changed")
    installer = (dest / "mods/ra2-content/mod.yaml").read_text(encoding="utf-8")
    for package, files in (("base", ("ra2.mix", "language.mix")), ("yuri", ("ra2md.mix", "langmd.mix"))):
        section = installer.split("ContentPackage@" + package + ":\n", 1)[1].split("ContentPackage@", 1)[0]
        require("Required: true" in section and all("Content/ra2/" + name in section for name in files),
                "Missing required content checks")
    bin_dir = dest / "engine/bin"
    bin_dir.mkdir()
    for name in spec["bin"]:
        require(Path(name).name == name, "Binary path must be flat")
        copy_checked(src / "engine/bin", name, digest(src / "engine/bin" / name), child(bin_dir, name))
    for name in ("NukeHour.exe", "OpenRA.exe", "OpenRA.Server.exe", "OpenRA.Utility.exe"):
        require(x64_pe(bin_dir / name), "Expected x64 PE: " + name)
    for group in NATIVE.values():
        for name, expected in group.items():
            require(x64_pe(bin_dir / name) and digest(bin_dir / name) == expected, "Unexpected library: " + name)
    require("NUKE HOUR QA".encode("utf-16le") in (bin_dir / "NukeHour.dll").read_bytes()
            and b"IFileDialog" in (bin_dir / "OpenRA.Mods.Common.dll").read_bytes(), "QA overlay missing")
    db = bin_dir / Path(DATABASE).name
    require(digest(db) == digest(src / DATABASE), "Name table changed")
    with (dest / DATABASE).open("xb") as out:
        out.write(builder._supplement_mix_database(db.read_bytes(), src))
    for name in ("engine/VERSION", "engine/glsl/combined.vert", "engine/mods/common/metrics.yaml",
                 "engine/mods/common-content/chrome.yaml", "mods/ra2-content/content.yaml"):
        require((dest / name).is_file(), "Missing runtime input: " + name)
    return bin_dir


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--inputs", type=Path, help="Local 1.0.25 restored data root")
    source.add_argument("--app", type=Path, help="Local extracted 1.0.25 PublicClean .app root")
    parser.add_argument("--out", type=Path, required=True, help="New short output path outside the checkout")
    args = parser.parse_args()
    require(sys.version_info >= (3, 11) and sys.flags.utf8_mode, "Use Python 3.11+ with -X utf8 -B")
    out = args.out.resolve()
    data = (args.inputs or args.app).resolve(strict=True)
    require(data.is_dir() and not out.exists() and out.parent.is_dir()
            and not out.is_relative_to(ROOT) and not out.is_relative_to(data), "Use an independent new output path")
    require(not any(c in str(out) for c in ' ,;&%()=') and len(str(out)) < 75, "Use a short simple build path")
    require(shutil.disk_usage(out.parent).free > 8_000_000_000, "Need 8 GB free on the build volume")
    os.environ.update(DOTNET_PROCESSOR_COUNT="1", MSBUILDDISABLENODEREUSE="1", PYTHONDONTWRITEBYTECODE="1",
                      DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1",
                      DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="true", DOTNET_NOLOGO="1", PYTHONUTF8="1")
    out.mkdir()
    (out / "logs").mkdir()
    src = out / "src"
    src.mkdir()
    print("Verifying source and data", flush=True)
    original_sources(src)
    sys.path[:0] = [str(src), str(ROOT)]
    from packaging.macos import build_public_clean as builder

    spec = read(OVERLAY / "qa-manifest.json")
    profile = read(src / "release-inputs.json")
    plan = restore(src, data if args.inputs else None, data if args.app else None, profile, builder)
    patch(src, spec)
    py = [sys.executable, "-X", "utf8", "-B"]
    run(src, "inventory", [*py, "packaging/check_unit_inventory.py"])
    build(src, profile, spec)
    dest = out / "pending"
    dest.mkdir()
    managed = stage(src, dest, plan, builder, spec)
    run(src, "saves", [*py, "packaging/audit_save_compatibility.py", managed, "--source-root", src])
    run(src, "compatibility", [*py, "packaging/nukehour_version.py", "check-compatibility", "--mod", dest / MOD])
    run(src, "network", [*py, "packaging/audit_network_payload.py", dest / "mods/ra2"])
    files = {p.relative_to(dest).as_posix(): digest(p) for p in sorted(dest.rglob("*")) if p.is_file()}
    require(not any(name.lower().endswith((".mix", ".orasav", ".pdb", ".dylib", ".zip")) for name in files),
            "Unexpected data in QA directory")
    report = dict(host=sys.platform, rid="win-x64", runtimeTested=False, sha256=files)
    (out / "qa.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    dest.rename(out / "qa")
    print("Local QA build only. No launch or Windows runtime test.", len(files), "files.")
    print(out / "qa/engine/bin/NukeHour.exe")


if __name__ == "__main__":
    main()
