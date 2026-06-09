# MultiWatermark

一个基于 Python + PyQt6 + Pillow 的批量图片水印工具。

## 功能

- 同时添加多个图片文件夹
- 左侧列表展示所有图片，可单选预览
- 支持文字水印和图片水印
- 支持平铺和自定义位置
- 自定义位置可在预览区拖动水印
- 支持透明度、旋转、字体、颜色、稀疏度、压缩大小
- 导出时保留原文件夹结构，并复制非图片文件
- 自动为文字或图片水印添加对比描边/发光，降低水印与背景同色导致不可见的概率

## 运行

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

如果网络较慢，可以使用代理安装依赖：

```bash
pip install --proxy http://127.0.0.1:1082 -r requirements.txt
```

## Windows 打包 EXE

需要在 Windows 环境执行，macOS/Linux 不能直接交叉打包 Windows `.exe`。

双击运行：

```bat
build_windows.bat
```

构建完成后的文件：

```text
dist\MultiWatermark.exe
```

如果需要使用代理安装依赖，可先在命令行中设置：

```bat
set HTTP_PROXY=http://127.0.0.1:1082
set HTTPS_PROXY=http://127.0.0.1:1082
build_windows.bat
```
