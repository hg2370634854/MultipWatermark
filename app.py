import sys

from PyQt6.QtCore import QLibraryInfo, QTranslator
from PyQt6.QtWidgets import QApplication

from core.resources import app_icon
from ui.main_window import MultiWatermarkWindow


def install_translations(app: QApplication) -> None:
    """安装 Qt 自带的中文翻译，让文件选择框等标准弹窗显示中文。"""
    translations_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    translators = []

    for name in ("qt_zh_CN", "qtbase_zh_CN"):
        translator = QTranslator(app)
        if translator.load(name, translations_dir):
            app.installTranslator(translator)
            translators.append(translator)

    # 翻译对象必须保持引用，否则可能被回收后失效。
    app.qt_translators = translators


def main() -> None:
    """创建 Qt 应用并显示主窗口。"""
    app = QApplication(sys.argv)
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    install_translations(app)

    window = MultiWatermarkWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
