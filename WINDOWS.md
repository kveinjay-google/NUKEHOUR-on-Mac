# NUKE HOUR Windows x64 接手说明

**可以复用桌面引擎。现有 Mac 1.0.25 源码包无法直接产出 Windows 发行版。** 从本分支的 [Windows 构建步骤](windows/README.md) 开始。Mac 已完成 x64 交叉编译和四份存档基线校验。Windows 实机启动、兼容实测和发布尚未完成。以下记录初始依赖核查与适配计划。

## 先验证输入

原包为 `NUKE-HOUR-PublicClean-1.0.25-source.zip`，SHA-256 为 `b84d9eb4a509f31a8a5e578ebf2255e1cbaadd8f3e411b17aae01da7415739cc`。匹配的 `NUKE-HOUR-PublicClean-1.0.25-arm64.dmg` 的 SHA-256 为 `ffa4b897e3647d6e9ace3aa75dcb66e87aaab7ff7a4af0aec15c647ea67cdbd2`。

同目录的 `check_windows.py` 只用 Python 3.9 以上标准库。以下在 Windows PowerShell 中运行，第二行路径按实际位置调整。保留原 ZIP，`--tree` 指向包含 `release-inputs.json` 的解压根，`--launcher-dir` 指向另行取得的三个启动器文件所在目录。仅有 ZIP 时用第一行即可。

```powershell
py -3 -B .\check_windows.py .\NUKE-HOUR-PublicClean-1.0.25-source.zip
py -3 -B .\check_windows.py .\NUKE-HOUR-PublicClean-1.0.25-source.zip --tree .\NUKE-HOUR-macOS-1.0.25-arm64-source --launcher-dir .\engine\OpenRA.WindowsLauncher
```

可用 `--dotnet-root`、`--nuget` 指定本地 SDK 和全局包缓存。脚本不解压、不联网、不启动 .NET，只输出 JSON。退出码 0 表示列出的历史参考输入齐全，1 表示有缺项或变更，2 表示原包不符或输入不可读。仅检查资源路径是否存在。NuGet 比对缓存的 `contentHash`，六个本机 DLL 另验 PE x64 与 SHA-256。后续仍需核对实际还原的 `project.assets.json`、成品文件和运行效果。

本次在 Mac 用已恢复的同版参考树和原启动器检查，2,306 项资源路径、3 个启动器源文件、43 项 NuGet 元数据和 6 个 DLL 均匹配。所查环境缺 Windows x64 的 `dotnet.exe` 和 6.0.36 的 Windows Host、Runtime 包。此结果只描述当前缓存。

## 原包内容与缺口

| 位置 | 已核实的内容与后续动作 |
| --- | --- |
| `README.md`、`release-inputs.json`、`rebuild.py` | ZIP 有 2,499 个文件，含六个编译入口和三个依赖工程、存档检查器、GLSL 源及四份兼容基线。2,306 个非代码输入需在 Mac 用同版应用依公开说明恢复。只移交经许可、清单复核的资源，排除玩家零售数据、存档和开发私有文件。 |
| `engine/OpenRA.WindowsLauncher/` | **已在本分支 windows 子目录补齐** `OpenRA.WindowsLauncher.csproj`、`Program.cs`、`App.config`。三者来自原项目同一目录，脚本记录了参考摘要。工程是托管 winexe，引用 Game 和 SDL2。另备获准使用的 Windows ICO。首轮验证也可用包内 `engine/OpenRA.Launcher` 通用入口。 |
| `packaging/windows/` | 原项目有旧版 `buildpackage.sh` 和 `buildpackage.nsi`，ZIP 未包含。旧流程使用 Wine、在线工具、x86 与 x64 双构建并整批复制 mods。只供参考，首轮建议新建 x64 便携目录并按许可白名单组包。 |
| `packaging/macos/build_public_clean.py`、`packaging/nukehour_version.py` | 公开构建固定 osx-arm64，涉及原生 C 入口、Metal、Mach-O、签名和 DMG。需单设 Windows 版本描述、许可与转换清单、资源依赖审计、PE 检查及独立源码交付。版本脚本尚无 Windows 目标。 |

## Windows 原生构建顺序

1. 在独立工作副本固定 `global.json` 的 SDK 8.0.423，关闭自动升级。原工程目标为 net6.0，Mac 版由 .NET 8.0.29 承载。6.0.36 只用于核对历史兼容性。正式版选择仍受支持的运行时并重测所有基线。保留 Release 编译选项、反射、动态加载和调试生成设置，暂不开裁剪、单文件或 Native AOT。
2. 按 `release-inputs.json` 顺序串行处理各入口并单独加入 WindowsLauncher。构建参数需同时指定 `-c Release -r win-x64 -p:TargetPlatform=win-x64`。前者 RID 选择宿主和运行时，后者控制 OpenRA NuGet 的原生库复制。项目单独暂存后合并并核对同名文件。只发布启动器会漏掉动态加载的平台和 Mod 组件。用 `-m:1 -p:BuildInParallel=false`，对单个构建设置外部超时。保留 `OpenRA.Mods.RA2.csproj` 的库存检查，Windows 要提供可调用的 `python3` 或把解释器路径做成参数。存档审计脚本还需适配 `dotnet.exe` 路径。
3. 校验同版 OpenRA-SDL2-CS 1.0.42 的 `SDL2.dll`、`libEGL.dll`、`libGLESv2.dll`，OpenRA-Eluant 1.0.22 的 `lua51.dll`，OpenRA-OpenAL-CS 1.0.22 的 `soft_oal.dll` 和 OpenRA-Freetype6 1.0.11 的 `freetype6.dll`。检查传递依赖和许可，同目录保留托管程序集、运行配置、公开数据库和 `engine/glsl`。
4. 设置 `LauncherName`、`LauncherIcon`、`DisplayName`、`ModID=ra2` 和 `FaqUrl`。现有双进程入口手工拼接参数且父进程等待后返回 0。改用 `ArgumentList`，传递子进程退出码。按实际目录设置 `Game.Mod`、`Engine.EngineDir`、`Engine.ModSearchPaths` 和 `Engine.SupportDir`。前者引擎相对路径以 BinDir 为基准，Mod 搜索路径需结合工作目录核对。预先创建独立的 `%LOCALAPPDATA%\NUKE HOUR`，避免写入安装目录或共用 OpenRA 数据。按签名发行信息设置 `ReleaseEditionPolicy` 的构建身份，保留既有版本权限规则。

## 首次启动和验收

- **资源导入**。见 `mods/ra2-content/mod.yaml`、`ModContentLogic.cs` 和 `InstallFromSourceLogic.cs`。已有光盘、Origin 注册表等来源，手选目录仍只在 Mac 可用。补 Windows 文件夹选择器并复用 `OpenRA.Mods.RA2/Installer/RetailImportSourceAction.cs`。验证玩家自备的基础文件 `ra2.mix`、`language.mix`，可选尤里扩展 `ra2md.mix`、`langmd.mix`。另补 `LobbyLogic.ModLibrary.cs` 的 Mod 选择器，避免调用 macOS 的 osascript。
- **渲染、输入与主菜单**。见 `engine/OpenRA.Platforms.Default/{Sdl2PlatformWindow,Sdl2Input}.cs`。自动后端走 OpenGL，探测 ANGLE、Modern、Embedded。使用现有 SDL2 键鼠、滚轮与 UTF-8 输入，实测多屏、100% 至 200% DPI、全屏切换、中文输入和失焦恢复。复核 `MainMenuLogic.cs` 的桌面退出按钮、`MacCommandDockLayout.cs` 的布局及 `MenuVideoBackgroundWidget.cs` 的静态回退，当前视频解码入口未涵盖 Windows。
- **存读档**。保留 `mods/ra2/mod.yaml` 的 `nukehour-storage-v1`。默认目录为 `SupportDir/Saves/ra2/nukehour-storage-v1/*.orasav`，叠加 Mod 另有指纹后缀。核对 `GameSave.cs` 的同目录临时写入和替换、`GameSaveBrowserLogic.cs`、`RuntimeMapOverlay.cs`。以最终 DLL 运行 `packaging/audit_save_compatibility.py`，覆盖 `packaging/save-snapshot-baselines/` 的 205、Mac22/iOS231、Mac24、Mac25/iOS232 四份基线。Mac 参考为 2,318 个类型、1,487 个回调和 558 个资源类型。Windows 需复测旧档、战役、矿脉、油井、货车、环境音、空降、连续存读、中文路径、只读和文件占用，失败时旧档及预览都应完整。
- **联机与发行**。对最终包运行 `packaging/audit_network_payload.py`，核对 `Metadata.Compatibility` 及实际跨端联机。Mac 25 参考摘要为 `fb875f0e66dee7a5bdf88e95afe89d9a89c0af6835c31d27fc6b7a270338c0a8`。不要手工伪造匹配。规则有变更时先更新客户端，再按既有流程同步服务。Windows 干净环境跑完导入、六地形、存读档和联机后，再验 Authenticode、文件摘要、许可证与对应源码。Mac 参考记录为 `verification/acceptance.json`、`advanced-acceptance.json` 和 `disk-error/receipt.json`，不能替代 Windows 验收。
