# DualCaption

**在本机对照阅读中英文字幕，边看边学语言。** 给游戏已有的简中字幕补一行英文，或给英文补一行简中。 Windows 本地运行，先用 Windows OCR 读出当前字幕，再查你提供的双语对照表。没有匹配时保留游戏本来的画面。

[快速开始](#快速开始) · [对照表与排错](docs/guide.md) · [验证记录](docs/validation.md) · [版本记录](CHANGELOG.md) · [隐私与安全](SECURITY.md) · [English](#english)

![DualCaption 的 Windows 窗口。海港插图中，每句中文下方各有一行斜体英文。](docs/preview.png)

*图中是程序的排版预览。插图与对白为本项目自制。游戏负责绘制原字幕，实际字号和位置会受游戏设置影响。*

## 快速开始

需要 Windows 11 x64、[Python 3.12 x64](https://www.python.org/downloads/windows/) 和游戏字幕语言对应的 Windows OCR。首次安装需要联网获取两个固定版本的 Python 依赖。后续剧情匹配在本机完成。

1. 将源码 ZIP 完整解压到自己可写的文件夹。双击 **Setup.cmd** 创建独立环境并用系统编译器构建识别程序。无需管理员权限。
2. 双击 **Check.cmd**。它用示例句运行真实 OCR，并检查字体、居中、换行和进程退出。看到最后一项 PASS 就可以继续。
3. 双击 **Start.cmd**。选择与游戏相同的字幕语言。先切换单人和双人预览，试试「电影」与「标准」字号。
4. 选择真正显示游戏窗口的程序，导入自己有权使用的字幕对照。可用 [harbor.tsv](examples/harbor.tsv) 练习导入。示例只包含几句自写对白。
5. 点 **开始监听**，再按惯用方式打开游戏。已经运行的游戏也能接入。启用游戏原字幕，建议先用 16∶9 无边框窗口测试。停止监听不关闭游戏，目标进程退出后助手跟着退出。

**先确认你有可用的字幕对照。** 下载包不含任何游戏的整套台词、译文、音频、游戏文件或 VEYRA。它不会听写对白或在线翻译。表中没有对应句、游戏没有显示原字幕、画面无法读取时，都可能没有补充字幕。

## 为什么这样排

- **读起来稳**　电影预设将补充的英文放在中文下方，用略小的浅色斜体和黑色描边。两人同时说话时，间距够就各自配对。间距太窄时两句英文一起放到底部，按原顺序显示。英文按斜体字形居中。
- **换句少闪**　短暂漏读和双人对话只认出一人时，共用一次最多 160 毫秒的保留时间。连续漏读不会续期。已确认的新句可以立即替换旧句。
- **短句不猜**　同一句有多种译文时，可以用表里的场景和上一句消歧。仍无法区分时留空。明确标注其他语种的对白会跳过。
- **按需识别**　只读前台目标窗口下部的字幕区。空闲时降低轮询频率，多人交接时短时加快。离开游戏就隐藏剧情字幕，恢复前台后重新识别。
- **附加频道可选**　兼容性检查通过后可加载本机已有的 VEYRA GameSub，显示环境对白、电台、音乐、警用频道。默认关闭。详情见[兼容范围](docs/guide.md#附加频道)。

## 适用范围

当前版本为 **1.8.10**。识别区域和两人对话位置针对画面底部居中的浅色字幕调校，优先适配 16∶9。超宽屏、专属全屏、自定义字幕框和其他游戏的版式可能需要调整。窗口测试不代表任一游戏的帧率或字幕命中率。

已有自定义启动器或旧版宿主的用户，请避免在同一窗口叠加两套助手。此项目不启动游戏，不更改游戏设置、系统输入法或存档。

## 如何用它练习听读

先用自制的「海港」示例熟悉排版。练习时可先看原文，再对照另一行确认语气。遇到同一句短答有多种说法时，用前一句和场景编号来区分。请只导入自己创作或有权使用的材料，分享问题时用自写句子复现。

## English

DualCaption is a local Windows overlay for bilingual reading and language learning. It matches visible Simplified Chinese or English subtitles to a parallel text you create or have permission to use. The settings window is in Simplified Chinese. There is no bundled game script, speech recognition or translation service.

On Windows 11 x64, install Python 3.12 x64 and the Windows OCR pack for the displayed language. Extract the source, run **Setup.cmd**, **Check.cmd**, then **Start.cmd**. Pick the game window's executable, import a UTF-8 TSV with `zh` and `en` columns, click **开始监听** and launch the game as usual. The tool follows the selected process and exits with it. Third-party audio integration is optional and disabled by default.

## 开发和许可

参见[开发与测试](CONTRIBUTING.md)。自制代码和示例采用 [MIT](LICENSE)。本项目独立开发。各项第三方程序、字体、资源和用户提供的内容分别遵循其原有许可。
