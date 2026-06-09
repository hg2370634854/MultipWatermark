from PIL import Image
from PyQt6.QtGui import QImage, QPixmap


def pil_to_pixmap(image: Image.Image) -> QPixmap:
    """把 Pillow 图片转换成 Qt 可显示的 QPixmap。"""
    rgba = image.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    # copy() 会让 QImage 持有自己的内存，避免局部 bytes 释放后显示异常。
    qimage = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(qimage.copy())
