# NUKE HOUR Windows x64 启动器移植

目标为 **Mac 1.0.25 对应的引擎版本**。本目录只有 GPL 源码、许可、补丁及核验记录，不含游戏数据。对上游启动器的修改日期为 2026-12-29，许可为 GPL-3.0-or-later，全文见 `engine/COPYING`。每个输入和改动后的 SHA-256 见 `origin.json`。已在 Mac 交叉构建 win-x64 的启动器、平台和游戏模块，核验 4 个 x64 EXE、6 个原生 DLL 以及 4 份存档兼容基线。Windows 实机启动、渲染与性能尚未验收。

## 行为和边界

- 仅替换 `engine/OpenRA.WindowsLauncher/` 下三份文件并应用 `isolate-windows-profile.patch`。原有 `App.config` 保持逐字节一致。不要覆盖其他客户端的工作树。
- `NukeHour.exe` 作为父进程，用 `ProcessStartInfo.ArgumentList` 转递参数。以 `dotnet.exe NukeHour.dll` 启动时，子进程首个参数仍为该 DLL。进程标记只在创建子进程时设置，启动游戏前清除。父进程同步等待，将实际退出码传回调用方。出错时保留 SDL 的日志、FAQ 和退出按钮，SDL 不可用时调用 Windows 原生错误框。
- 程序目录可移动。工作目录固定为 `engine`，Mod 搜索使用相对路径，避开安装目录内的空格和逗号。启动器固定 `Game.Mod`、`Engine.EngineDir`、`Engine.SupportDir`、`Engine.ModSearchPaths`、`Engine.LaunchPath` 和 `Engine.LaunchWrapper` 的处理，忽略外部对这些参数的覆盖。其余参数逐项转发。直接运行 EXE 时登记其真实路径，托管运行时不把 dotnet.exe 登记为游戏。
- 默认数据位于 `%LOCALAPPDATA%\NUKE HOUR`，编译时加 `-p:NukeHourWindowsQA=true` 后使用 `%LOCALAPPDATA%\NUKE HOUR QA`。请用 QA 构建和独立 Windows 测试账号进行首轮验收。升级时沿用同一档案目录，不迁移或删除旧 OpenRA 文件。
- `Platform.OverrideSupportDir` 原本只改当前用户目录，`ExternalMods` 仍会扫描、写入或清理 OpenRA 的其他 Mod 注册目录。补丁只在 Windows 且显式开启 `NukeHour.Windows.IsolateSupport` 时，将这些目录归入同一独立档案。缺少补丁时启动器在引擎初始化前报错，防止误写。
- 工程默认 `LauncherName=NukeHour`、`ModID=ra2`、`DisplayName=NUKE HOUR`。可指定 `LauncherIcon` 和 `FaqUrl`，默认 FAQ 延用原 `mod.config` 地址。只有显式指定 `NukeHourWindowsBuild` 才会设置 Windows 公开版构建身份。测试可省略此项，发布前核实编号、权限与服务器识别规则。

## 隔离应用补丁

在 Mac 先按同版公开源码包说明恢复经授权的非代码输入，移交时保留原包、清单和授权记录。Windows 使用全新工作副本，不沿用 Mac 的 bin 或 obj。以下命令在 PowerShell 7 中运行，假定当前目录为本分支根目录，并已用对应 Mac 应用恢复公开清单数据，源码就放在当前目录。需要 Git、可实际执行的 Python 3 命令 `python3`、.NET x64 SDK 8.0.423 及对应参考包。核验原始发行输入请在打补丁前完成。

```powershell
$ErrorActionPreference = 'Stop'
$overlay = (Resolve-Path .\windows).Path
$src = (Resolve-Path .).Path
$record = Get-Content -Raw "$overlay\origin.json" | ConvertFrom-Json -AsHashtable
function Test-NukeHourInput([string]$Path, [string]$Expected) {
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash -ne $Expected) {
        throw "SHA256 mismatch $Path"
    }
}
foreach ($file in $record.overlay.Keys) {
    Test-NukeHourInput "$overlay\$file" $record.overlay[$file]
}
Set-Location -LiteralPath $src
$platform = 'engine/OpenRA.Game/Platform.cs'
Test-NukeHourInput $platform $record.original[$platform]
if (Test-Path .\engine\OpenRA.WindowsLauncher) { throw 'Use a fresh public source copy' }
git apply --check "$overlay\isolate-windows-profile.patch"
if ($LASTEXITCODE -ne 0) { throw 'Patch check failed' }
git apply "$overlay\isolate-windows-profile.patch"
if ($LASTEXITCODE -ne 0) { throw 'Patch failed' }
Test-NukeHourInput $platform $record.patchedPlatform
Copy-Item -LiteralPath "$overlay\engine\OpenRA.WindowsLauncher" -Destination .\engine -Recurse
foreach ($file in $record.overlay.Keys) {
    if ($file.StartsWith('engine/')) { Test-NukeHourInput $file $record.overlay[$file] }
}
```

## 构建最小 QA 入口

以下为原版本兼容性验证命令，采用依赖框架的 win-x64 入口。原项目目标是 net6.0。需要事先在隔离测试机确认兼容的运行时和 NuGet 来源，公开发行前须另测受支持的运行时。不能把 Mac 的运行时设置推断为 Windows 已经通过。不要使用裁剪、单文件或 Native AOT。每个工程串行构建，单次最多 30 分钟，保留日志。若 `python3` 仅为商店别名，先提供有效解释器，保留库存检查。

```powershell
if ((dotnet --version) -ne '8.0.423') { throw 'Unexpected SDK' }
python3 --version
if ($LASTEXITCODE -ne 0) { throw 'Python 3 required' }
$env:DOTNET_PROCESSOR_COUNT = '2'
$bin = Join-Path $src 'engine\bin'
$common = @('-c','Release','-r','win-x64','--self-contained','false','-m:1',
    '-nodeReuse:false','-p:TargetPlatform=win-x64','-p:AppendRuntimeIdentifierToOutputPath=false','-p:RollForward=Major','-p:UseSharedCompilation=false',
    '-p:BuildInParallel=false','-p:RestoreDisableParallel=true','-p:NukeHourWindowsQA=true',
    "-p:NukeHourEngineOutputPath=$bin")
$projects = @(
    'OpenRA.Mods.RA2/OpenRA.Mods.RA2.csproj',
    'engine/OpenRA.Mods.D2k/OpenRA.Mods.D2k.csproj',
    'engine/OpenRA.Platforms.Default/OpenRA.Platforms.Default.csproj',
    'engine/OpenRA.Launcher/OpenRA.Launcher.csproj',
    'engine/OpenRA.Server/OpenRA.Server.csproj',
    'engine/OpenRA.Utility/OpenRA.Utility.csproj',
    'engine/OpenRA.WindowsLauncher/OpenRA.WindowsLauncher.csproj'
)
foreach ($project in $projects) {
    $info = [Diagnostics.ProcessStartInfo]::new((Get-Command dotnet.exe).Source)
    $info.UseShellExecute = $false
    $info.WorkingDirectory = $src
    $log = [IO.Path]::GetFileNameWithoutExtension($project) + '.build.log'
    foreach ($arg in (@('build',$project) + $common + @("-flp:logfile=$log"))) {
        $info.ArgumentList.Add($arg)
    }
    $proc = [Diagnostics.Process]::Start($info)
    try {
        if (-not $proc.WaitForExit(1800000)) {
            $proc.Kill($true)
            $proc.WaitForExit()
            throw "Build timeout $project"
        }
        if ($proc.ExitCode -ne 0) { throw "Build failed $project" }
    } finally { $proc.Dispose() }
}
Copy-Item -LiteralPath '.\engine\global mix database.dat' -Destination $bin
```

最小构建仅检查入口和核心模块。对外分发还需依 `release-inputs.json` 补齐发行工程、公开资源转换、依赖清单、实际 Windows 文件审计和对应源代码。不要整树复制开发数据。正式包只保留获准发行的文件。

```text
<root>/
  engine/
    VERSION
    glsl/
    mods/common/
    mods/common-content/
    bin/
      NukeHour.exe  NukeHour.dll  NukeHour.runtimeconfig.json  NukeHour.deps.json
      OpenRA.Game.dll  OpenRA.Platforms.Default.dll  OpenRA.Mods.*.dll
      SDL2.dll  libEGL.dll  libGLESv2.dll  freetype6.dll  soft_oal.dll  lua51.dll
      global mix database.dat  + 其他已审核依赖
  mods/ra2/
  mods/ra2-content/
```

## Windows 验收

1. 在路径带中文、空格和逗号的独立 QA 副本中，从其他工作目录启动。用 PowerShell 的 `Start-Process -FilePath "$bin\NukeHour.exe" -Wait -PassThru` 获取退出码。再次用 `& dotnet.exe "$bin\NukeHour.dll"` 运行，查看 `$LASTEXITCODE`。两种入口都应只产生一个游戏子进程，正常退出码应为 0。对自动化短测设置独立超时并监测线程数量，仅停止本次测试进程树。
2. 使用已有 QA 录像测试带空格参数，如 `& dotnet.exe "$bin\NukeHour.dll" 'Launch.Replay=C:\QA Files\中文 测试.orarep' 'Engine.SupportDir=C:\QA Files\ignored'`。在调试器中的 `Game.InitializeAndRun` 入口确认整条录像路径仍为单一参数，SupportDir 指向 QA 目录。无录像时只核对传参与目录，不将该次记为录像通过。
3. 在干净测试账号中核对 `%APPDATA%\OpenRA`、文档下的 OpenRA 及 `%ProgramData%\OpenRA`，启动前后的 ModMetadata 应完全一致。检查 `NUKE HOUR QA\Logs`、设置、资源、旧档读取和续存，确认普通账号无需写程序目录。验证四份存档结构基线与六地形。
4. 在另一空白 QA 副本中故意不放平台渲染 DLL，确认错误框出现一次，日志按钮打开 QA 档案，关闭后仍返回非零码。对照子进程退出码并检查没有残留进程。再以不带隔离补丁的旧引擎副本测试，预期在扫描外部 Mod 前报错。
5. 实机验收前仍需补齐 Windows 的手选游戏目录、Mod 选择器、菜单适配及 Windows 发行清单。范围见上级目录 `WINDOWS.md`。该改动只覆盖启动器和目录隔离。
