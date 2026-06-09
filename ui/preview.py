from typing import Optional

from PIL import Image
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QLabel

from core.image_utils import clamp
from ui.qt_utils import pil_to_pixmap


class PreviewWidget(QLabel):
    """中间预览区域，负责显示预览图并把水印拖动坐标回传给主窗口。"""

    watermarkMoved = pyqtSignal(float, float)

    def __init__(self) -> None:
        """初始化预览区域的默认文案、缩放状态和拖动开关。"""
        super().__init__()
        self.setMinimumSize(420, 520)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setText("请选择左侧图片进行预览")
        self.setStyleSheet("background: transparent; color: #5f6b7a; border: 0;")
        self.source_size = (1, 1)
        self.scale = 1.0
        self.offset = (0, 0)
        self.custom_drag_enabled = False

    def set_preview(self, image: Optional[Image.Image], custom_drag_enabled: bool) -> None:
        """设置当前预览图，并同步是否允许拖动自定义位置水印。"""
        self.custom_drag_enabled = custom_drag_enabled
        if image is None:
            self.source_size = (1, 1)
            self.setPixmap(QPixmap())
            self.setText("请选择左侧图片进行预览")
            return
        self.setText("")
        self.source_size = image.size
        pixmap = pil_to_pixmap(image)
        scaled = pixmap.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        # 记录缩放比例和居中偏移，鼠标坐标需要反算回原图坐标。
        self.scale = scaled.width() / image.width if image.width else 1
        self.offset = ((self.width() - scaled.width()) // 2, (self.height() - scaled.height()) // 2)
        self.setPixmap(scaled)

    def mouseMoveEvent(self, event) -> None:
        """拖动预览图时，将鼠标位置换算成原图坐标后发给主窗口。"""
        if not self.custom_drag_enabled or not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        x = (event.position().x() - self.offset[0]) / self.scale
        y = (event.position().y() - self.offset[1]) / self.scale
        self.watermarkMoved.emit(clamp(x, 0, self.source_size[0]), clamp(y, 0, self.source_size[1]))
