# 日本麻将牌效率分析器

双击 `麻将效率分析器.command` 会打开图形界面。推荐用法是:

1. 在雀魂里快速截图并复制到剪贴板。
2. 切回本工具。
3. 按 `Cmd+V`，或点“粘贴截图并分析”。

程序会把剪贴板图片临时写入系统临时目录，识别结束后立即删除；你不需要手动保存截图。

文本输入仍然可用:

```bash
python3 mahjong_efficiency.py
```

输入示例:

```text
1m 2m 3m 4p 5p 6p 7s 8s 9s a1 a1 b2 b2
```

## 雀魂截图识别

截图识别和 GUI 已经接入，但需要先准备图像依赖、识别配置和牌面模板。

### 1. 安装依赖

```bash
python3 -m pip install -r requirements.txt
```

### 2. 准备配置

复制示例配置:

```bash
cp vision_config.example.yaml vision_config.yaml
```

然后按你的雀魂截图分辨率调整 `vision_config.yaml` 里的坐标。坐标格式是:

```yaml
[x, y, w, h]
```

其中 `hand` 是自家 13 张手牌槽位，`drawn_tile` 是摸牌槽位；如果你的截图里摸牌已经并入 `hand`，可以删除 `drawn_tile`。

### 3. 准备牌面模板

在 `templates/majsoul-1920x1080/` 下放 34 张牌面模板图，文件名必须是:

```text
1m.png ... 9m.png
1p.png ... 9p.png
1s.png ... 9s.png
a1.png a2.png a3.png a4.png
b1.png b2.png b3.png
```

建议从同一分辨率、同一浏览器缩放比例的雀魂截图里裁模板。红五可以先按普通 `5m/5p/5s` 处理；如果后续要纳入宝牌价值，需要把红五作为额外属性扩展。

### 4. 运行 GUI

```bash
python3 mahjong_gui.py
```

或直接双击:

```text
麻将效率分析器.command
```

界面里可以直接 `Cmd+V` 粘贴剪贴板截图，也可以用“打开图片文件”调试配置。

项目内置了 `example.png` 测试样本。打开 GUI 后点击“使用 example.png 测试”，应能识别出底部手牌:

```text
1万 1万 3筒 5筒 6筒 3索 5索 6索 7索 西 北 发 中
```

也可以用命令行验证:

```bash
python3 mahjong_efficiency.py --image example.png --vision-config vision_config.example-local.yaml
```

命令行仍然支持图片文件:

```bash
python3 mahjong_efficiency.py --image /path/to/majsoul_screenshot.png --vision-config vision_config.yaml
```

程序会尝试识别:

- 自家手牌和摸牌
- 三家弃牌
- 三家副露
- 三家立直标记

然后复用原有向听/进张分析，并追加防守/读牌提示。

## 当前边界

截图识别现在采用模板匹配，不是深度学习模型。它要求截图分辨率、浏览器缩放、牌面皮肤尽量稳定。听牌/危险牌判断目前是启发式: 立直按高风险处理，副露和牌河巡目提高风险，并给出非现物中张、役牌等危险候选。它还不是完整的筋、壁、手役概率和押引模型。
