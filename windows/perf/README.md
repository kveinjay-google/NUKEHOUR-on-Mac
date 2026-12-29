# Windows 同场景帧时间核验

本目录包含 Python 3.11 标准库脚本和纯合成测试，许可为 GPL-3.0-or-later。分析器只读本地 CSV。以下采集步骤供 Windows 测试人员使用。仓库没有附带采集器、游戏数据或实机成绩。

## 固定场景

- 使用同一台机器、同一份测试存档或回放、相同起始游戏时刻与镜头。固定分辨率、缩放、渲染后端、刷新率、帧率上限、垂直同步、电源方案和驱动。关闭插帧及额外叠加层。记录客户端版本和采集器版本。
- 分开测开局建造与后期密集交战。先预热一次，随后在同一位置、同一波次分别录制 60 秒。录制中不切窗、不读档、不暂停。每个版本和场景至少三轮，交替运行版本，记录每轮及各指标的中位数。不要挑选表现最好的交换链或单轮。
- 每轮使用单独的本地输出目录，不提交 CSV。原始记录可能包含本机路径和进程标识。发布时只使用经审查的汇总和公开场景代号。

## 确认进程并采集

以下示例在含分析脚本的独立 QA 工作副本中运行，使用 PowerShell 7 和已安装的 PresentMon 命令行工具。先查 `PresentMon.exe --help`，确保当前版本支持按 PID、计时、到时退出和输出 CSV。不同版本的参数名可能不同。只保留一个游戏实例。启动器父子进程可以同名，必须确认有游戏主窗口的子进程。

```powershell
$ErrorActionPreference = 'Stop'
$games = @(Get-Process -Name NukeHour | Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero })
if ($games.Count -ne 1) { throw 'Identify exactly one game window first' }
$game = $games[0]
$gameId = $game.Id
$game | Select-Object ProcessName,Id,MainWindowTitle
```

确认窗口标题和 PID 后按下例采集。开始前留 8 秒回到游戏并对齐场景。示例每秒同步读取一次进程内存，保留同一个进程对象。采集器只测这个进程。若已从其他工具导出兼容 CSV，可直接跳到分析步骤。

```powershell
if ((Test-Path frames.csv) -or (Test-Path memory.csv)) { throw 'Use a fresh run directory' }
$pm = (Get-Command PresentMon.exe -CommandType Application).Source
$pmArgs = @('--process_id', "$gameId", '--timed', '60', '--terminate_after_timed', '--output_file', 'frames.csv')
Start-Sleep -Seconds 8
if ($game.HasExited) { throw 'Game exited before capture' }
$trace = Start-Process -FilePath $pm -ArgumentList $pmArgs -WindowStyle Hidden -PassThru
$clock = [Diagnostics.Stopwatch]::StartNew()
$readings = @(
    while ($clock.ElapsedMilliseconds -lt 60000) {
        if ($game.HasExited -or $trace.HasExited) { break }
        $game.Refresh()
        [pscustomobject]@{
            Application = $game.ProcessName + '.exe'
            ProcessID = $gameId
            ElapsedMs = $clock.ElapsedMilliseconds
            PrivateBytes = $game.PrivateMemorySize64
            WorkingSetBytes = $game.WorkingSet64
        }
        Start-Sleep -Milliseconds 1000
    }
)
if (-not $trace.WaitForExit(15000)) { throw 'Check capture timeout' }
if ($trace.ExitCode -ne 0 -or $game.HasExited) { throw 'Invalid capture' }
$readings | Export-Csv -LiteralPath memory.csv -NoTypeInformation -Encoding utf8 -NoClobber
```

## 单次分析

```powershell
py -3.11 -B .\analyze.py .\frames.csv --pid $gameId --scene siege-wave4 --seconds 60 --memory .\memory.csv
```

仅分析帧时间时省去 `--memory`。若明确通过 `dotnet.exe` 托管游戏，需单独核实该进程的窗口及 PID，再加 `--image dotnet.exe`。同一 PID 的进程名发生变化会报错。

若同一 PID 有多条交换链，脚本会列出各链地址与行数并停止。通过采集器或独立图形跟踪确认实际承载游戏画面的链后，追加 `--swapchain '0x…'`，将省略号替换为确认过的十六进制数字。每轮需重新确认。无法区分、地址为零、链在录制中重建或缺少可靠标识时，重新采集。不要拼接多个片段。

## 如何看结果

仅接收 UTF-8 逗号分隔 CSV，每份上限 128 MiB、250,000 条。必需列为 `Application`、`ProcessID`、`SwapChainAddress`，另需下表的一组配对列。两组都存在时优先第一组。

| 输出口径 | 时间戳 | 帧间隔 | 核验范围 |
| --- | --- | --- | --- |
| `app_present` | `TimeInSeconds`，秒 | `MsBetweenPresents`，毫秒 | 上一次提交到本次提交，首行只作时间锚点 |
| `cpu_frame_start` | `CPUStartTime`，毫秒 | `FrameTime`，毫秒 | 本次 CPU 帧起点到下一次起点，末行只作时间锚点 |

- 同一条链的 N 条事件对应 N−1 个可核验间隔。`mean_fps` 等于有效间隔数乘 1000 除以间隔毫秒总和。两个口径分开比较。`displayed_fps` 始终留空。实测显示刷新、输入延迟、游戏逻辑帧率需要独立证据。
- `interval_ms` 中的 P50、P95、P99 使用升序最近秩，第 k 个值的序号从 1 开始，k 为样本数乘百分位后向上取整。尾部越高，卡顿越重。少于 100 个间隔会标明 P99 样本不足。`slow_intervals` 分别统计严格大于 33.3 和 50 毫秒的次数及占比，两组有重叠。
- 有 `Dropped` 时保留对应间隔并计数，缺列时填空。有 `FrameType` 时只接受全为 `Application` 的流。缺少该列时需另行确认插帧已关闭。发现丢失跟踪事件时整轮作废。时间戳和间隔校验只能发现部分采集错误。
- 录制长度必须在 5–600 秒，时间跨度允许误差为 0.5 秒与目标时长 2% 中较大者。单个间隔与相邻时间戳之差容差为 1.01 毫秒，总和容差为 1.1 毫秒与每间隔 0.01 毫秒累计值中较大者。若不符，检查字段版本、时间单位、事件丢失和录制边界。请勿删掉异常慢帧来通过校验。
- 内存 CSV 必须来自本轮同一个进程。私有字节和工作集分别报告 MiB 首值、末值、采样峰值、末减首。内存采样与跟踪器启动存在时间偏差，不能逐帧对应。工作集含共享页面，不能与私有字节相加。单轮增长不足以判定内存泄漏。

## 离线自测

```powershell
py -3.11 -B -m unittest -v test_analyze
```

单测使用内存中的合成 CSV，不需要游戏、Windows、采集器或网络。
