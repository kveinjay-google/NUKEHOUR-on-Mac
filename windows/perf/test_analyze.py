"""Offline synthetic checks. Run in this directory with python -B -m unittest -v."""
# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import analyze


LEGACY = "Application,ProcessID,SwapChainAddress,TimeInSeconds,MsBetweenPresents,Dropped\n"
MODERN = "Application,ProcessID,SwapChainAddress,CPUStartTime,FrameTime,FrameType\n"
MEMORY = "Application,ProcessID,ElapsedMs,PrivateBytes,WorkingSetBytes\n"


def trace():
    lines = [LEGACY, "NukeHour.exe,42,0xa,0,NA,0\n"]
    elapsed = 0
    for duration in range(1, 101):
        elapsed += duration
        lines.append(f"NukeHour.exe,42,0xa,{elapsed / 1000},{duration},{int(duration == 50)}\n")
    return "".join(lines)


@contextlib.contextmanager
def files(**csvs):
    with patch.object(Path, "is_file", return_value=True), \
            patch.object(Path, "stat", return_value=Mock(st_size=1024)), \
            patch.object(Path, "open", autospec=True, side_effect=lambda p, **kw: io.StringIO(csvs[p.name])):
        yield


class FrameTests(unittest.TestCase):
    def summarize(self, text, chain=None):
        with files(frames=text):
            return analyze.frame_summary(Path("frames"), 42, "NukeHour.exe", chain, 5)

    def test_nearest_rank_and_time_weighting(self):
        stream = trace() + "other.exe,80,0xa,0,NA,0\n"
        report = self.summarize(stream)
        self.assertEqual(report["intervals"], 100)
        self.assertEqual(report["interval_ms"], {"p50": 50, "p95": 95, "p99": 99})
        self.assertEqual(report["mean_fps"], round(100 * 1000 / 5050, 3))
        self.assertEqual(report["dropped_flagged_intervals"], 1)
        self.assertIsNone(report["displayed_fps"])
        self.assertFalse(report["p99_under_100_samples"])

    def test_modern_edges_and_strict_thresholds(self):
        text = MODERN + "".join(f"NukeHour.exe,42,10,{t},{d},Application\n" for t, d in
                                [(0, 33.3), (33.3, 50), (83.3, 4916.7), (5000, "NA")])
        report = self.summarize(text)
        self.assertEqual(report["metric"], "cpu_frame_start")
        self.assertEqual(report["mean_fps"], 0.6)
        self.assertEqual(report["slow_intervals"]["gt_33.3_ms"]["count"], 2)
        self.assertEqual(report["slow_intervals"]["gt_50_ms"]["count"], 1)
        self.assertTrue(report["p99_under_100_samples"])
        self.assertIsNone(report["dropped_flagged_intervals"])

    def test_multiple_swapchains_require_explicit_selection(self):
        text = trace() + "NukeHour.exe,42,0xB,0,NA,0\n"
        with self.assertRaisesRegex(analyze.InvalidCapture, "swapchain"):
            self.summarize(text)
        self.assertEqual(self.summarize(text, 10)["swapchains_for_pid"], 2)
        with self.assertRaises(analyze.InvalidCapture):
            self.summarize(text, 12)

    def test_reject_misleading_traces(self):
        original = trace()
        for replacement in ["nan", "inf", "0", "NA", "-8", "99"]:
            with self.subTest(invalid=replacement), self.assertRaises(analyze.InvalidCapture):
                self.summarize(original.replace(",0.003,2,0", f",0.003,{replacement},0"))
        for text in [original.replace(",42,", ",41,"), original.replace(",0xa,", ",0,"),
                     original.replace("NukeHour.exe", "other.exe", 1), "\n".join(original.splitlines()[:5]),
                     original.replace(",0.003,", ",0.001,"), original.replace("Dropped", "Application"),
                     original.replace("TimeInSeconds", "CPUStartTime"), original.replace(",0.003,2,0", ",0.003,2,NA"),
                     MODERN + "NukeHour.exe,42,10,0,5000,Repeated\nNukeHour.exe,42,10,5000,NA,Application\n"]:
            with self.subTest(prefix=text[:65]), self.assertRaises(analyze.InvalidCapture):
                self.summarize(text)

    def test_memory_and_mixed_pid_rejection(self):
        text = MEMORY + "".join(f"NukeHour.exe,42,{s * 1000},{p * 1024**2},{(10 + s) * 1024**2}\n"
                                for s, p in enumerate([4, 8, 5, 4, 6, 3]))
        with files(memory=text):
            summary = analyze.memory_summary(Path("memory"), 42, "NukeHour.exe", 5)
        self.assertEqual(summary["private_mib"], {"first": 4, "last": 3, "sampled_peak": 8, "delta": -1})
        self.assertEqual(summary["working_set_mib"]["delta"], 5)
        for bad in [text.replace(",42,", ",43,", 1), text.replace(",1000,", ",4000,"), text.replace(",1000,", ",0,")]:
            with files(memory=bad), self.assertRaises(analyze.InvalidCapture):
                analyze.memory_summary(Path("memory"), 42, "NukeHour.exe", 5)

    def test_cli_json_excludes_paths_and_addresses(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        args = ["frames", "--pid", "42", "--swapchain", "0xA", "--scene", "siege-qa", "--seconds", "5"]
        with files(frames=trace().replace("NukeHour.exe", r"example\NukeHour.exe")), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(analyze.main(args), 0)
            self.assertEqual(analyze.main(args + ["--scene", "../private"]), 2)
        self.assertEqual(json.loads(stdout.getvalue())["frames"]["intervals"], 100)
        for value in ["example", "0xa", "../private"]:
            self.assertNotIn(value, (stdout.getvalue() + stderr.getvalue()).lower())


if __name__ == "__main__":
    unittest.main()
