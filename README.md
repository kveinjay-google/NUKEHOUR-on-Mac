# NUKE HOUR macOS 1.0.25（25）公开版源码

2026-12-29 · Apple Silicon · macOS 12 及以上

这是 macOS PublicClean 1.0.25 的源代码和本地构建工具。游戏通过 C 入口启动 .NET 引擎，使用原生 Metal 渲染。九个产品工程、原生渲染代码、着色器、游戏规则、打包前的配置文本及构建所需的审计工具都在本目录。独立的存档结构检查器是第十个工程。

本版为存档结构补齐了 Ra2OilIncome、RetailCargoCrate、HiddenUnderShroud、AmbientSound 和 ParaDrop 等类型，保留旧版的类型标识，并修复了脚本地图保存与矿脉源朝向配置。

## 检查文件

请在本地磁盘的全新目录解压。源码和输出目录路径请使用不含空格的短路径。进入本文件所在目录，执行以下命令。第一条命令校验此压缩包中的源文件。第二条命令用同版 macOS 应用核对数据，默认只读，不启动游戏。

    shasum -a 256 -c SOURCE-SHA256.txt
    python3 -B rebuild.py "/Applications/NUKE HOUR.app"

应用可从对应的 NUKE-HOUR-PublicClean-1.0.25-arm64.dmg 中取得。可以直接把上面的应用路径改为已挂载映像中 NUKE HOUR.app 的完整路径。必须使用同版本官方应用。这个步骤不需要原版游戏文件、玩家资料或账号。

## 本地重建

1. 准备 Apple Silicon Mac、Python 3.11 或更新版本、完整 Xcode 及其 Metal 工具。发布编译器为 Apple clang 21.0.0，系统需能运行 xcrun metal、xcrun metallib、clang、codesign 和 hdiutil。
2. 准备独立的 arm64 .NET SDK 8.0.423 安装目录，含 Microsoft.NETCore.App 8.0.29、host/fxr 8.0.29 及 .NET 6.0.36 运行时与目标包。打包器选安装目录内最高版本的运行时，请避免在该目录混入更新的 SDK 或运行时。工程面向 net6.0，发布版由 .NET 8 承载。首次构建需要可用的 NuGet 源或已经填充的本地包缓存。nuget-dependencies.json 记录产品工程实际解析的包名、版本及 SHA-512。
3. 在本文件所在目录执行以下命令。把 DOTNET_ROOT 改为实际安装目录。输出目录必须是新路径。预留至少 10 GB 可用空间。

       export DOTNET_ROOT="$HOME/.dotnet"
       python3 -B rebuild.py "/Applications/NUKE HOUR.app" --build "$HOME/NukeHour-build-25"

工具先校验数据，再将清单中缺少的公开版数据文件恢复到本源码树。已有且内容不一致的文件会使操作停止。它不会读取用户的导入目录、存档、密钥或私有开发资料。若只需恢复数据和复核清单，可单独运行以下命令。

    python3 -B rebuild.py "/Applications/NUKE HOUR.app" --restore
    python3 -B packaging/nukehour_version.py check
    python3 -B packaging/check_unit_inventory.py

若只需编译九个 .NET 产品工程、核对依赖并检查存档兼容性，可在新解压目录下运行下面的命令。这不会创建或签名应用。之后如需完整打包，请使用另一个新解压目录。

    python3 -B rebuild.py "/Applications/NUKE HOUR.app" --compile

构建按 release-inputs.json 的顺序串行编译六个 Release 入口工程及其项目依赖。发行时从同版 NuGet 依赖中选取 osx-arm64 目录的 SDL2、FreeType、OpenAL 和 Lua 库。本构建入口显式传入 -p:TargetPlatform=osx-arm64，使用相同的四个原生库。签名前检查 43 个 NuGet 依赖的版本和摘要、四个原生库的大小与 SHA-256，以及原生库和三个宿主程序的架构。存档检查器会核对实现与历史结构。随后构建器编译原生入口和 Metal 模块、组装公开资源、执行本地临时签名、核验应用并生成 DMG 和审计报告。输出目录内的 NUKE-HOUR-PublicClean-1.0.25-arm64.dmg 仅用于本机验证。Mac 的安装安全策略仍适用。编译中断后请从新解压目录重试。

## 版本和范围

- 引擎基线见 engine/VERSION。联机核心标识见 mods/ra2/mod.yaml 的 Metadata.Compatibility。七个打包转换保留原始输入，转换逻辑位于 packaging/macos/build_public_clean.py。清单逐项锁定源文件和目标文件的大小与 SHA-256。构建前还会复核经过序列名称补充的文件名表。
- 本包只包含代码和文本。图标、字体、图形、模型、演示数据和其他非代码资源由同版应用在本地提供。无需另行下载游戏素材。重建时使用发行清单，不需要开发仓库或历史提交。清单保留来源、授权、文件哈希和路径，省略内部对比记录。
- 可移植构建适配于 2026-12-27 完成，本版沿用。库存检查脚本读取工业工厂和武装直升机的公开版重绘图标配置，免去对四张未发行旧图的依赖。Metal 构建器接受新的绝对输出路径，存档检查器采用当前树的临时目录和指定 SDK，打包器跳过 PDB、使用本地 ad hoc 签名并关闭公证提交。发布时使用标准 Release 参数，保留编译期调试设置以满足存档兼容检查。公开包没有 PDB。原生构建标识包含构建脚本摘要，因此本地构建标识、编译路径、签名和映像摘要可能与正式版不同。
- 修改代码前建议先完成原始版本核验。若修改了受清单保护的文本，请重新审查相应的源和目标摘要。联机行为变更也需核对兼容性标识和客户端、服务器的版本匹配。

## 许可和署名

请参见 LICENSE、engine/COPYING、engine/AUTHORS、mods/ra2/AUTHORS 和各文件的版权声明。NUKE HOUR 对 OpenRA、OpenRA/ra2 的修改随本版本提供。适用 GNU GPL 第 3 版的代码按相应许可提供，不作担保。原作者及上游贡献者的版权声明继续有效。

独立素材、字体、表情、运行库及其他第三方组件按各自的许可使用。可查阅 packaging/macos/public_clean_manifest.json、docs/legal/public-bits-provenance.json、packaging/eastasia/asset-ledger.json、packaging/frontiers/asset-ledger.json、ios/OpenRA.iOS/licenses、mods/ra2/fonts/OFL.txt 和随运行时提供的许可声明。公开版中的媒体和其他数据不因这个源码包而获得新的许可。

本项目独立开发，与 Electronic Arts 无隶属关系，也未获得其背书。项目不附带原版游戏档案。游戏中需要的原版内容须通过游戏内容管理器从用户合法持有的副本导入。
