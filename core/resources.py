import sys
from pathlib import Path

from PyQt6.QtGui import QIcon


def resource_path(relative_path: str) -> Path:
    """获取资源文件路径，兼容源码运行和 PyInstaller 打包后的临时目录。"""
    base_path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base_path / relative_path


def app_icon() -> QIcon:
    """加载应用图标；资源不存在时返回空图标，避免启动失败。"""
    icon_path = resource_path("assets/logo.png")
    return QIcon(str(icon_path)) if icon_path.exists() else QIcon()
