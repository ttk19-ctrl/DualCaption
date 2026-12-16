# 开发和验证

Windows x64 使用 Python 3.12。先运行 Setup.cmd，再在仓库根目录用 PowerShell 执行以下命令。

```powershell
& .\.venv\Scripts\python.exe -I -B -X utf8 -m unittest discover -s tests -v
& .\.venv\Scripts\python.exe -I -B -X utf8 dualcaption.py --check
& .\.venv\Scripts\python.exe -I -B -X utf8 tools\package.py
```

- 单元测试使用虚构对白和模拟的前后台窗口，不要求安装特定 OCR 语言。CI 用这组测试，另检查 C# 识别器能否编译和源码包能否生成。
- `--check` 需要本机系统字体和至少一种支持的 OCR 语言。它检查真实文字识别、导入、五档窗口尺寸和子进程退出。修改界面后可用 `--preview` 重新生成说明图。该命令清空预览里的路径字段。
- 提交前用自己的测试窗口检查前台、切后台、恢复、双人交接、窗口缩放和退出。发布前再用真实场景验证。记录实际测量条件，区分回放、合成测试和实机结果。
- 新增导入格式时使用自写示例，为无法匹配、重复和截断各加一个测试。不要在提交、截图或测试数据里加入游戏台词库、个人路径或第三方程序。

## 结构

| 文件 | 职责 |
| --- | --- |
| dualcaption.py、preview.py | 设置窗口、异步导入、示意图 |
| catalog.py、dialogue.py | 对照表索引、短句匹配、双人对白 |
| CaptionReader.cs、engine.py | Windows OCR、编译与校验 |
| story_reader.py、story.qml | 识别节奏、换句缓冲、双语排版 |
| session.py、windows_game.py | 窗口跟随、前后台与进程清理 |
| bridge.py、loopback.py | 可选的进程音频与外部频道 |

## 发布

版本号位于 engine.py。更新版本记录，核对 tools/package.py 的文件白名单，审阅 Git 变更。打包脚本在 dist 目录生成 ZIP 和 SHA-256 摘要。只分享经过检查的源码包。测试或发布流程均不代替用户执行公开发布。
