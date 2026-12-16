# DualCaption · 游戏中英双语字幕

**玩 GTA6 时，能不能看着中文跟剧情，同时看到角色说的那句英文？**

有时候只想知道一句话用英语怎么说。等切完字幕语言，那段对话早就过去了。于是我做了 DualCaption，让中英文留在同一个画面里。

游戏照常显示字幕。DualCaption 用 Windows OCR 识别屏幕下方的文字，从你提供的中英对照表里找到对应句，再补上一行。开简中可以看英文原句，开英文也可以对照简中。

[下载 v1.8.10 源码 ZIP](https://github.com/ttk19-ctrl/DualCaption/releases/download/v1.8.10/DualCaption-v1.8.10-source.zip) · [安装步骤](#快速开始) · [示例对照表](examples/harbor.tsv) · [使用指南](docs/guide.md) · [English](#english)

> **下载前先看**　需要 Windows 11 x64、Python 3.12 x64、对应语言的 Windows OCR，以及**你有权使用的中英字幕对照表**。英文原句来自表里的英文列。剧情模式不听写语音，也不在线翻译。包内附自写示例，方便先试排版。

![DualCaption 自制海港示例。两个人说话，每句中文下方都有一行稍小的斜体英文。](docs/preview.png)

*图为程序内的双人排版预览。海港插图和对白均为自制。*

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

## 快速开始

1. **安装。** 准备好 [Python 3.12 x64](https://www.python.org/downloads/windows/) 和游戏当前字幕语言对应的 Windows OCR。到 [Releases](https://github.com/ttk19-ctrl/DualCaption/releases/latest) 下载 `DualCaption-v1.8.10-source.zip`，完整解压到可写目录。双击 `Setup.cmd` 创建独立环境并在本机构建识别程序。首次安装需要联网获取依赖，无需管理员权限。
2. **先试效果。** 双击 `Check.cmd`，用自写示例检查识别和排版。检查通过后运行 `Start.cmd`，切换单人、双人预览，比较电影、标准和大字三档。到这一步不用打开游戏。
3. **准备字幕。** 在助手里选与游戏一致的字幕语言，导入自己的对照表。可以照着 [harbor.tsv](examples/harbor.tsv) 做一份。示例表只收录海港对白，实际游戏需要相应的文本。[查看支持的格式](docs/guide.md#自备对照表)
4. **进入游戏。** 选择实际显示游戏窗口的程序，点「开始监听」，照常启动游戏或切回已运行的游戏。开启游戏原字幕，建议先试 16∶9 无边框窗口。游戏退出后，助手也会退出。

## 常见问题

**这是 GTA6 的官方插件吗？**

这是独立开发的 Windows 工具。GTA6 的实机记录来自个人在 VODKA 0.7.6 上使用的本地整合版。这里发布的是通用源码，不含游戏文件、游戏台词、存档、启动器或第三方插件。目前仅提供 Windows 版。

**能不能看到游戏里的每句对白？**

画面上要有可读的字幕，表里也要有对应句。明确标注其他语种的对白会跳过。最终版实机复测覆盖了 2K 开场，5K 和长段多人场景采用历史记录与离线复核。[查看验证方法和已知限制](docs/validation.md)

**已经在用 VEYRA，还需要改设置吗？**

剧情对照可独立运行。电台、音乐和环境对白等附加频道需要另行准备兼容的本地 VEYRA GameSub，默认关闭。已有整合版时，避免在同一游戏窗口同时运行两套字幕助手。[查看附加频道](docs/guide.md#附加频道)

**屏幕内容会传出去吗？**

剧情识别和查表在本机完成，只读取前台目标窗口下部的字幕区域。切出游戏会暂停剧情识别。可选的第三方音频频道有单独的运行方式，详见[隐私与安全](SECURITY.md)。

有中文却没有英文时，先查[常见问题与排错](docs/guide.md#遇到问题)。反馈漏句或跳动时，请用 A、B 代替实际台词，注明窗口尺寸、字幕字号和出现顺序。[提交问题](https://github.com/ttk19-ctrl/DualCaption/issues/new?template=bug.md)

## English

DualCaption adds a second line to visible Simplified Chinese or English game subtitles on Windows. It started with a question while playing GTA VI. Could I follow the story in Chinese and still see the original English phrasing?

Windows OCR reads the visible line and looks it up in a bilingual table you supply. The story overlay runs locally. It does not transcribe speech or generate translations. This independent project includes original examples and no game scripts or third-party plugins.

On Windows 11 x64, install Python 3.12 x64 and Windows OCR for the displayed language. Extract the [source ZIP](https://github.com/ttk19-ctrl/DualCaption/releases/latest), then run `Setup.cmd`, `Check.cmd` and `Start.cmd` in order. The interface is in Simplified Chinese. Preview the layout, import your own [parallel text](examples/harbor.tsv), select the game executable and click **开始监听**.

## 开发和许可

[开发与测试](CONTRIBUTING.md) · [版本记录](CHANGELOG.md) · [MIT 许可](LICENSE)

本项目的原创代码、文档和示例采用 MIT 许可。第三方程序、字体与用户提供的内容分别遵循各自的许可。
