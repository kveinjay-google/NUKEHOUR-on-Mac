# Windows x64 QA 构建与操作

## 1. 准备本地副本

需要 Git、64 位 .NET SDK 8.0.423、Python 3.11 或更高版本和可用的 `py -3` 启动器。使用常规用户、PowerShell 7 和干净的短路径。Git 检出时保留原文件换行。构建目录须在仓库与输入目录之外，名称不含空格。预留至少 8 GB 磁盘空间。SDK 按 `global.json` 固定版本，NuGet 从受信源或缓存还原。

```powershell
git -c core.autocrlf=false clone --single-branch --branch port/windows-x64-25 https://github.com/kveinjay-google/NUKEHOUR-on-Mac.git NH25
if ($LASTEXITCODE -ne 0) { throw 'Clone failed' }
Set-Location NH25
git config --local core.autocrlf false
git status --short --branch
git log -1 --format='%H %s'
git switch -c dev/windows-x64-qa
if ($LASTEXITCODE -ne 0) { throw 'Use a fresh worktree' }
py -3 --version
dotnet --version
dotnet --list-runtimes
```

另备有权使用的 1.0.25（25）PublicClean 本地数据。以下两种方式任选其一。不要把商业游戏目录、个人存档或私有开发目录当作构建输入。

- 在 Mac 上按[原包说明](../README.md)执行 `rebuild.py --restore`。将本人有权在测试机使用的、由 `release-inputs.json` 的 `data` 列出的 2,306 项数据按原相对路径放到独立输入目录。例中为 `D:\NHdata25`。构建脚本仅读取这份清单的数据，不从该目录加载代码。
- 如果已有经授权、在本地完整展开的同版 PublicClean 应用，可将下面的 `--inputs D:\NHdata25` 换为 `--app 'D:\Reference\NUKE HOUR.app'`。脚本检查 Info.plist 版本，每份输入核对长度与哈希。此备选路径尚待实测。切勿在 Windows 启动 Mac 应用或复制其平台库。

## 2. 构建

```powershell
py -3 -X utf8 -B .\windows\build_qa.py --inputs D:\NHdata25 --out D:\NHqa01
if ($LASTEXITCODE -ne 0) { throw 'Inspect the last phase under D:\NHqa01\logs' }
Get-Content D:\NHqa01\logs\saves.log
Get-Content D:\NHqa01\logs\network.log
```

脚本校验 `SOURCE-SHA256.txt` 的 2,498 条记录，复制到新的 `src`，检查资源清单和启动器，预检并应用三个补丁。项目按依赖顺序串行构建，限制每个工程 15 分钟。使用 Release、win-x64、TargetPlatform=win-x64 和隔离档案，保留反射与动态加载。原始 net6.0 目标已结束支持，仅复核历史兼容性。使用 6.0.36 参考包与 x64 apphost，在独立的 .NET 8 环境测试 Major 前滚。正式发行前需要迁移至受支持的框架，重跑全部基线并复核依赖的安全更新。

脚本只暂存经过清单验证的运行数据、许可证和 57 个明确列出的程序文件。保留七项公开版转换和名称表补全。版本显示改为 Windows QA。存档和网络检查通过后才把 `pending` 重命名为 `qa`，`qa.json` 记录校验值，不代表实机通过。失败后保留日志，使用新的输出路径复测。不要提交或分发本地运行目录。

## 3. 通过玩家入口测试

先在独立测试账号进行交互验收。程序运行时使用 `%LOCALAPPDATA%\NUKE HOUR QA`，避免修改原 OpenRA 档案。首次用空白测试账号，随后再用复制的旧测试档覆盖升级路径。

```powershell
$exe = 'D:\NHqa01\qa\engine\bin\NukeHour.exe'
$run = Start-Process -FilePath $exe -Wait -PassThru
$run.ExitCode
```

1. 核实启动器产生一个游戏子进程、日志目录正确、程序目录可只读。另在含空格、中文和逗号的测试路径运行。复查默认 OpenRA 用户目录、系统目录和外部 Mod 注册记录未被改写。自动化短测应单独限制超时和线程，仅处理本次进程树。
2. 在资源管理中选择安装目录，使用合法持有的本地游戏安装。基础文件要求 `ra2.mix`、`language.mix`，此公开配置还要求 `ra2md.mix`、`langmd.mix`。验证缺包、取消、完整导入、退出重启、六地形和合法自有地图。文件不会随本仓库提供。勿自行打包或上传原版数据。
3. 从遭遇战或有权限的房间导入合法的 `.nhmod` 或带清单的 `.zip`。复测取消、损坏包、重复打开、导入时房主变更。选择文件后再次校验权限。测试两种主题下的退出取消与确认，核对退出码和进程清理。
4. 在实机确认 SDL2、OpenGL 和 ANGLE 的可用性，实测鼠标框选、右键、滚轮与热键、输入法、失焦恢复、窗口和全屏切换、多屏与 100% 至 200% 缩放。检查音频和菜单视频回退。按[性能说明](perf/README.md)分开采样开局和密集交战。
5. 读旧档、保存新档、重启后恢复、发出新指令并再次保存。覆盖油井、货车、迷雾矿脉、环境音、空降、侦察与轰炸、鲍里斯空袭。复测只读和占用失败后旧档与预览均保持完整。LuaScript 地图仍不支持直接存档。保留 `Saves/ra2/nukehour-storage-v1`，叠加 Mod 时核对档案指纹。四份历史基线为 205、Mac22/iOS231、Mac24、Mac25/iOS232，共 2,318 个类型、1,487 个回调及 558 个资源类型。
6. 联机核心为 `nukehour-core-sha256-fb875f0e66dee7a5bdf88e95afe89d9a89c0af6835c31d27fc6b7a270338c0a8`。参考值为 104 份模拟规则与 236 项状态动画。先在局域网或隔离测试房验证加入、地图校验、开局、同步和断线恢复。QA 包未注册正式房主身份。不要冒用其他平台的构建号或手动改写摘要。

## 4. 发行前

保留 LICENSE、engine/COPYING、上游署名、第三方声明及可对应实际构建的源码。确认 Windows 正式构建身份、权限策略、图标和数据许可。另做签名、依赖清单、干净机安装和升级、网络实测及安全检查。未完成这些步骤前只用于本地 QA。
