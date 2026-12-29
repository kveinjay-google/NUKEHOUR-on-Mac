"""Offline, single-stream Windows frame pacing summary. Python 3.11+, standard library.
SPDX-License-Identifier: GPL-3.0-or-later
"""
import argparse
import csv
import json
import math
from pathlib import Path, PureWindowsPath
import re
import sys


class InvalidCapture(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InvalidCapture(message)


def records(path, required):
    require(path.is_file() and path.stat().st_size <= 128 * 1024**2, "Expected a CSV file up to 128 MiB.")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        headers = [x.strip() for x in next(reader, [])]
        require(all(headers) and len(set(headers)) == len(headers) and required <= set(headers),
                "Check CSV headers, comma delimiter and UTF-8 encoding.")
        for index, row in enumerate(reader, 1):
            require(index <= 250_000 and len(row) == len(headers), f"Invalid or excessive rows at data row {index}.")
            yield dict(zip(headers, (x.strip() for x in row), strict=True))


def integer(text, maximum=2**63 - 1):
    require(re.fullmatch(r"[0-9]{1,20}", text), "Invalid unsigned integer.")
    number = int(text)
    require(number <= maximum, "Integer out of range.")
    return number


def chain_id(text):
    if re.fullmatch(r"0[xX][a-fA-F0-9]{1,16}", text):
        value = int(text, 16)
    else:
        value = integer(text, 2**64 - 1)
    require(value > 0, "Zero swap chain cannot identify a stream.")
    return value


def number(text):
    try:
        value = float(text)
    except ValueError:
        raise InvalidCapture("Missing or invalid time. Check trace format.") from None
    require(math.isfinite(value) and value >= 0, "Time must be finite and nonnegative.")
    return value


def select_frames(path, pid, image, chain):
    counts, frames = {}, []
    selected = chain
    profile = None
    for row in records(path, {"Application", "ProcessID", "SwapChainAddress"}):
        if integer(row["ProcessID"], 2**32 - 1) != pid:
            continue
        require(PureWindowsPath(row["Application"]).name.casefold() == image.casefold(),
                "Selected PID contains an unexpected process image.")
        address = chain_id(row["SwapChainAddress"])
        counts[address] = counts.get(address, 0) + 1
        require(len(counts) <= 64, "Too many swap chains. Isolate one scene.")
        if selected is None:
            selected = address
        if address != selected:
            continue
        if profile is None:
            if {"TimeInSeconds", "MsBetweenPresents"} <= row.keys():
                profile = ("TimeInSeconds", "MsBetweenPresents", 1000, "app_present")
            elif {"CPUStartTime", "FrameTime"} <= row.keys():
                profile = ("CPUStartTime", "FrameTime", 1, "cpu_frame_start")
            else:
                raise InvalidCapture("Expected TimeInSeconds/MsBetweenPresents or CPUStartTime/FrameTime.")
        stamp, interval = profile[:2]
        frames.append((row[stamp], row[interval], row.get("Dropped"), row.get("FrameType")))
    require(counts, "No events for the selected PID.")
    if (chain is None and len(counts) > 1) or not frames:
        inventory = ", ".join(f"{key:#x} ({count} rows)" for key, count in sorted(counts.items()))
        raise InvalidCapture("Choose the verified game stream with --swapchain. Candidates: " + inventory)
    require(len(frames) >= 2, "At least two events in one stream are required.")
    return frames, profile, len(counts)


def frame_summary(path, pid, image, chain, seconds):
    frames, (stamp, interval, scale, source), chains = select_frames(path, pid, image, chain)
    times = [number(row[0]) * scale for row in frames]
    require(all(row[3] is None or row[3].casefold() == "application" for row in frames),
            "FrameType includes generated, repeated or unknown frames. Supply application-only events.")
    # One edge has no matching timestamp inside the selected capture.
    measured = frames[1:] if source == "app_present" else frames[:-1]
    values = [number(row[1]) for row in measured]
    for start, end, duration in zip(times[:-1], times[1:], values, strict=True):
        require(0 < duration and end > start and abs((end - start) - duration) <= 1.01,
                "Nonpositive, reordered or inconsistent interval. Check event loss, units and CSV version.")
    n = len(values)
    span = times[-1] - times[0]
    total = math.fsum(values)
    require(abs(total - span) <= max(1.1, n * 0.01), "Interval sum differs from the timestamp span.")
    require(abs(span - seconds * 1000) <= max(500, seconds * 20), "Capture duration differs from the requested scene.")
    dropped = None
    if measured[0][2] is not None:
        flags = [row[2].casefold() for row in measured]
        require(set(flags) <= {"true", "false", "1", "0"}, "Invalid Dropped flags.")
        dropped = sum(flag in {"true", "1"} for flag in flags)
    values.sort()
    percentiles = {f"p{p}": values[(p * n + 99) // 100 - 1] for p in (50, 95, 99)}
    slow = {}
    for limit in (33.3, 50):
        count = sum(value > limit for value in values)
        slow[f"gt_{limit}_ms"] = {"count": count, "percent": round(100 * count / n, 4)}
    return {
        "metric": source, "timestamp_column": stamp, "interval_column": interval,
        "swapchains_for_pid": chains, "streams_analyzed": 1, "events": len(frames), "intervals": n,
        "span_seconds": round(span / 1000, 6), "mean_fps": round(1000 * n / total, 3),
        "interval_ms": percentiles, "slow_intervals": slow,
        "dropped_flagged_intervals": dropped, "frame_type_available": frames[0][3] is not None,
        "displayed_fps": None, "p99_under_100_samples": n < 100,
    }


def memory_summary(path, pid, image, seconds):
    rows = []
    required = {"Application", "ProcessID", "ElapsedMs", "PrivateBytes", "WorkingSetBytes"}
    for row in records(path, required):
        require(integer(row["ProcessID"]) == pid and PureWindowsPath(row["Application"]).name.casefold() == image.casefold(),
                "Memory CSV contains a different PID or image.")
        sample = tuple(integer(row[key]) for key in ("ElapsedMs", "PrivateBytes", "WorkingSetBytes"))
        require(min(sample[1:]) > 0, "Missing memory reading.")
        require(not rows or 0 < sample[0] - rows[-1][0] <= 2500, "Memory samples are reordered or too far apart.")
        rows.append(sample)
    require(len(rows) >= 2 and rows[0][0] <= 1500 and abs(rows[-1][0] - seconds * 1000) <= 2000,
            "Memory samples do not cover the requested scene.")
    result = {"samples": len(rows), "first_ms": rows[0][0], "last_ms": rows[-1][0]}
    for column, key in [(1, "private_mib"), (2, "working_set_mib")]:
        data = [row[column] for row in rows]
        result[key] = {name: round(value / 1024**2, 3) for name, value in
                       (("first", data[0]), ("last", data[-1]), ("sampled_peak", max(data)), ("delta", data[-1] - data[0]))}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--image", choices=["NukeHour.exe", "dotnet.exe"], default="NukeHour.exe")
    parser.add_argument("--swapchain", help="Verified game swap chain as 0x-prefixed hex or decimal")
    parser.add_argument("--scene", required=True, help="Public scenario slug using letters, digits, dot, underscore or dash")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--memory", type=Path)
    args = parser.parse_args(argv)
    try:
        require(0 < args.pid < 2**32 and 5 <= args.seconds <= 600, "Expected a positive Windows PID and 5 to 600 seconds.")
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", args.scene), "Invalid public scene slug.")
        chain = chain_id(args.swapchain) if args.swapchain is not None else None
        report = {"scene": args.scene, "expected_seconds": args.seconds, "image": args.image}
        report["frames"] = frame_summary(args.csv, args.pid, args.image, chain, args.seconds)
        if args.memory:
            report["memory"] = memory_summary(args.memory, args.pid, args.image, args.seconds)
        print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
        return 0
    except InvalidCapture as exc:
        print(f"Invalid capture. {exc}", file=sys.stderr)
    except (OSError, UnicodeError, csv.Error, OverflowError):
        print("Unable to read the capture. Check file access, encoding and CSV format.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
