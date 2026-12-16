# DualCaption · 游戏中英双语字幕

**玩 GTA6 时，能不能看着中文跟剧情，同时看到角色说的那句英文？**

有时候只想知道一句话用英语怎么说。等切完字幕语言，那段对话早就过去了。于是我做了 DualCaption，让中英文留在同一个画面里。

**[下载 Windows 一键安装版 v1.9.0](https://github.com/ttk19-ctrl/DualCaption/releases/download/v1.9.0/DualCaption-v1.9.0-win-x64-Setup.exe)**　·　[校验值](https://github.com/ttk19-ctrl/DualCaption/releases/download/v1.9.0/DualCaption-v1.9.0-win-x64-Setup.exe.sha256)　·　[源码 ZIP](https://github.com/ttk19-ctrl/DualCaption/releases/download/v1.9.0/DualCaption-v1.9.0-source.zip)　·　[快速开始](#快速开始)　·　[PS5 串流](#ps5-可以用吗)　·　[English](#english)

也可以在 [Release 页面](https://github.com/ttk19-ctrl/DualCaption/releases/tag/v1.9.0) 的 Assets 里选 `DualCaption-v1.9.0-win-x64-Setup.exe`。首次进入设置会自动查找本机的 GTA6 窗口和常用安装目录。

在 Windows 11 x64 上，双击下载的 `.exe`，点一次「一键安装」。程序会联网获取约 94 MB 的固定版本组件，核对 SHA-256，安装后自动打开中文指南。无需手动安装 Python 或运行脚本。安装程序尚无代码签名，下载前请核对仓库和版本。[安装与校验说明](docs/guide.md#安装和校验)

**没有游戏也能先试。** 点「试一条字幕」，看看电脑能不能识别海港示例。实际玩游戏需要开启原字幕、装有对应的 Windows 文字识别功能，并**自备有权使用的中英对照表**。工具从表中找到另一种语言的原句，不听写语音，也不在线翻译。

![首次启动的四步使用指南，含试读、保存示例表和 PS5 说明](docs/first-run.png)

## 快速开始

1. **试读。** 右上角显示识别状态。点「试一条字幕」，看到「识别成功」和一组中英文即可。缺少文字识别时点「语言设置」。这一步只读自制示例。
2. **准备对照表。** 已有本地 TSV、指定格式的 ZIP 或配套索引可以直接用。第一次制作可点「保存示例表」，参考 [harbor.tsv](examples/harbor.tsv) 的格式。[看懂文件格式](docs/guide.md#自备对照表)
3. **选游戏。** 打开游戏，开启简中或英文字幕。点「进入设置」，按画面选择字幕语言。找到一个 GTA6 候选程序时会自动填入，多个候选或自定义目录请点「查找 GTA6」。也可以用「从窗口选」或「选择程序」手动指定。[查找范围和限制](docs/guide.md#自动查找-gta6)
4. **点「导入字幕」和「开始监听」。** 切回游戏，有匹配的句子就能看到第二行。切出会暂停剧情识别，目标进程结束后助手退出。下次可从桌面打开，程序会记住上次成功使用的选择。

![字幕设置和双人排版。每句中文下方是稍小的斜体英文](docs/preview.png)

*海港插图和示例对白均为自制。*　[详细图文指南](docs/guide.md) · [常见问题与排错](docs/guide.md#遇到问题) · [设计参考与致谢](docs/references.md)

## 同一句「好啊」，英文怎么选？

试着先看左边的对话，猜一猜右边会出现哪句英文。两组例子都来自[海港示例表](examples/harbor.tsv)。

| 上一句 | 中文回答 | 表里的英文原句 |
| --- | --- | --- |
| 我们就在这里等船吧。 | 好啊。 | *Sounds good.* |
| 今天还要去书店吗？ | 好啊。 | *I'd love to.* |

等船是在赞同一个提议，去书店是在接受邀请。DualCaption 会参考表里的场景和上一句来区分这两个回答。只读到「好啊」又无法确定上下文时，就保留原字幕，不猜是哪一句。

## 两个人一起说话时

- **看清谁在说哪句。** 行距足够时，每句中文下面紧跟自己的英文。位置太挤时，两句英文按顺序排在下方，最多同时补两句。
- **让眼睛少追着字跑。** 电影字号用稍小的浅色斜体英文和黑色描边，按可见笔画居中。中文还在原位时尽量保持英文的位置。游戏把中文推上去时，英文也会跟着换行。
- **换句少闪。** 已确认的新句可以立即接上。短暂漏读时，缺失行最多保留 160 毫秒。另一句仍能核对时可以继续显示。快速换人、字幕被遮挡或对比度太低，仍可能漏句。

## PS5 可以用吗

**仅提供 Windows 端的实验性串流用法，尚未经过 PS5 真机验证。** 可以按照[索尼官方指南](https://remoteplay.dl.playstation.net/remoteplay/lang/cs/1100001.html)把 PS5 画面传到 Windows，再在助手中选择串流窗口。字幕叠加在电脑上，无法直接安装到 PS5，主机直连电视上也不会显示。串流压缩、窗口比例或受保护画面可能影响识别。[分步操作与限制](docs/guide.md#ps5-串流试用)

## 常见问题

**这是 GTA6 的官方插件吗？**

这是独立开发的 Windows 工具。GTA6 的实机记录来自个人在 VODKA 0.7.6 上使用的本地整合版。安装版和源码版均不含游戏、台词库、存档、启动器或第三方插件。

**能不能看到游戏里的每句对白？**

画面上要有可读的字幕，表里也要有对应句。明确标注其他语种的对白会跳过。1.9.0 验证了安装流程、文字识别和排版。游戏实测来自 1.8.10 整合版的 2K 开场，5K 和长段多人场景采用历史记录与离线复核。[查看验证方法和已知限制](docs/validation.md)

**已经在用 VEYRA，还需要改设置吗？**

剧情对照可独立运行。电台、音乐和环境对白等附加频道需要另行准备兼容的本地 VEYRA GameSub，默认关闭。已有整合版时，避免在同一游戏窗口同时运行两套字幕助手。[查看附加频道](docs/guide.md#附加频道)

**屏幕内容会传出去吗？**

剧情识别和查表在本机完成，只读取前台目标窗口下部的字幕区域。切出游戏会暂停剧情识别。可选的第三方音频频道有单独的运行方式，详见[隐私与安全](SECURITY.md)。

有中文却没有英文时，先查[常见问题与排错](docs/guide.md#遇到问题)。反馈漏句或跳动时，请用 A、B 代替实际台词，注明窗口尺寸、字幕字号和出现顺序。[提交问题](https://github.com/ttk19-ctrl/DualCaption/issues/new?template=bug.md)

## English

DualCaption adds a second line to visible Simplified Chinese or English game subtitles on Windows. It started with a question while playing GTA VI. Could I follow the story in Chinese and still see the original English phrasing?

Windows OCR reads the visible line and looks it up in a bilingual table you supply. The story overlay runs locally. It does not transcribe speech or generate translations. This independent project includes original examples and no game scripts or third-party plugins.

On Windows 11 x64, run `DualCaption-v1.9.0-win-x64-Setup.exe` and select **一键安装**. The web installer fetches about 94 MB of verified dependencies in a private folder. The installer is unsigned. Compare its SHA-256 with the matching checksum from the [release](https://github.com/ttk19-ctrl/DualCaption/releases) before running it. Python setup is automatic. Windows OCR for the displayed language is required.

The UI is in Simplified Chinese. Click **试一条字幕** to test an original sample. Choose **进入设置** to detect a running GTA VI window or common local folder. Verify the suggested program or choose one using **查找 GTA6** or **从窗口选**, import your own matching [table](examples/harbor.tsv) with **导入字幕** and press **开始监听**. There is no native PS5 app. Trying the Windows PS Remote Play window is experimental and untested on a console.

## 开发和许可

[源码版安装](docs/guide.md#源码版) · [构建与测试](CONTRIBUTING.md) · [版本记录](CHANGELOG.md) · [MIT 许可](LICENSE)

感谢 [KCD2 Dual Subtitles](https://github.com/Vyachean/kcd2-dual-subtitles)、[DBH Bilingual Subtitle Patcher](https://github.com/HITnzh/dbh-bilingual-subtitle-patcher) 和 [LeonidaSub](https://github.com/Rakanrkk/LeonidaSub) 的开源作者分享双语匹配与排版思路。感谢 VEYRA GameSub 原作者。详见[原始代码位置、组件来源与致谢](docs/references.md)。

本项目的原创代码、文档和示例采用 MIT 许可。第三方程序、字体与用户提供的内容分别遵循各自的许可。
