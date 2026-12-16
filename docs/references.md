# 参考项目、组件与致谢

[返回首页](../README.md) · [使用指南](guide.md) · [验证记录](validation.md)

## 三个影响排版和匹配设计的项目

感谢下列作者公开实现细节。链接固定到当时查阅的版本。它们帮助我们思考怎样为同一句话配对、何时放弃不确定的匹配、怎样给两种语言留出空间。它们不需要安装，也没有随本项目分发。

| 项目和作者 | 参考位置 | DualCaption 的处理 |
| --- | --- | --- |
| [KCD2 Dual Subtitles · Vyachean](https://github.com/Vyachean/kcd2-dual-subtitles) | [按对白 ID 合并第二语言](https://github.com/Vyachean/kcd2-dual-subtitles/blob/da13f13915e67b056721b24fab0dbfddbadf1cff/internal/localization/merge.go#L91-L126) | 导入带编号的文本时先找对应项。遇到多解或缺项时保留游戏原字幕，避免随便配一句。 |
| [DBH Bilingual Subtitle Patcher · HITnzh](https://github.com/HITnzh/dbh-bilingual-subtitle-patcher) | [按时间标记匹配分段](https://github.com/HITnzh/dbh-bilingual-subtitle-patcher/blob/b432639640e7c9b3d59a22d93397d73eccd49e0e/src/dbh_bisub/merge_subtitles.py#L57-L77) | 屏幕识别没有游戏内部时间码。这里用已识别的原文、上下文和行位置核对，无法保证逐帧同步。 |
| [LeonidaSub · Rakanrkk](https://github.com/Rakanrkk/LeonidaSub) | [测量主副字幕](https://github.com/Rakanrkk/LeonidaSub/blob/7723bb84babaf6acdcb97dd9252863b5400f67ae/crates/leonida-render/src/overhead.rs#L329-L375)、[区域避让](https://github.com/Rakanrkk/LeonidaSub/blob/7723bb84babaf6acdcb97dd9252863b5400f67ae/crates/leonida-render/src/overhead.rs#L183-L264) | 先看可用行距，能放下就上下就近配对。放不下时让两句英文按顺序在下方合排。 |

## 兼容性与边界

- 感谢 **VEYRA GameSub** 的原作者。它是用户可选的独立工具。附加频道需要本机已有的兼容版本和所需资源，默认关闭。项目不提供第三方程序或字幕资源。[接入方法和限制](guide.md#附加频道)
- **本机建库**　[读取和配对代码](../game_text.py)由本项目实现，使用 Python 标准库 zlib、hashlib 和 SQLite。开发时以既有本地索引交叉核对编号与文本，运行时不依赖外部索引或在线字幕服务。[验证范围](validation.md)
- **VODKA 和 LARP** 可提供本地游戏目录提示。早期个人整合版在 VODKA 0.7.6 上验证。可手动选择目录，通用助手不依赖这些启动器。游戏与各商标归各自权利人所有。本项目与 Rockstar Games、PlayStation、上述项目及其作者没有官方合作关系。
- **PS5** 的实验用法依据索尼的 [从 Windows 电脑控制 PS5 主机](https://remoteplay.dl.playstation.net/remoteplay/lang/cs/1100001.html)。该指南说明如何串流，未验证 DualCaption 的兼容性。

## 安装时从哪里获取组件

| 组件 | 用途 | 官方说明 |
| --- | --- | --- |
| Windows OCR | 在本机识别画面里已有的文字 | [Microsoft 语言和区域按需功能](https://learn.microsoft.com/windows-hardware/manufacture/desktop/features-on-demand-language-fod?view=windows-11) |
| CPython 3.12.10 x64 | 独立的应用运行环境 | [Windows 嵌入包说明](https://docs.python.org/3.12/using/windows.html#the-embeddable-package) · [版本下载](https://www.python.org/downloads/release/python-31210/) |
| Qt for Python 6.12.1 | 设置窗口、预览和字幕绘制 | [PySide6 Essentials](https://pypi.org/project/PySide6-Essentials/6.12.1/) · [Shiboken6](https://pypi.org/project/shiboken6/6.12.1/) · [Qt 开源许可说明](https://www.qt.io/development/open-source-lgpl-obligations) |
| Inno Setup 7.1.1 | 构建当前用户安装程序和卸载程序 | [官方下载](https://jrsoftware.org/inno-setup/downloads) · [下载与校验参数](https://jrsoftware.org/inno-setup/documentation/topic_filessection.htm) |

安装器从 python.org、files.pythonhosted.org 获取固定版本的三个文件，校验值见[安装脚本](../tools/windows.iss)。运行时文件独立存放在 `runtime` 中，可查看随附的许可文本。依赖组件、第三方工具与用户自备材料各遵循其原有许可。[MIT](../LICENSE) 适用于本项目的原创部分。

首页插图、预览对白和[海港示例表](../examples/harbor.tsv)由本项目制作。公开包中不含实机截图、游戏台词、录音、存档或其他玩家的字幕库。
