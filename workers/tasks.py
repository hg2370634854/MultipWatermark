import shutil
from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image
from PyQt6.QtCore import QObject, QRunnable, pyqtSignal

from core.image_utils import is_image, rounded_image, thumbnail_bytes
from core.watermark import render_watermarked, save_image_with_optional_compression


class ThumbnailSignals(QObject):
    """缩略图后台任务完成后发给主线程的信号。"""

    ready = pyqtSignal(int, int, int, int, bytes)


class ThumbnailWorker(QRunnable):
    """在线程池中生成单张图片缩略图，避免左侧列表加载时卡住界面。"""

    def __init__(self, generation: int, row: int, path: Path, width: int, height: int) -> None:
        """保存缩略图任务需要的图片路径、列表行号和目标尺寸。"""
        super().__init__()
        self.generation = generation
        self.row = row
        self.path = path
        self.width = width
        self.height = height
        self.signals = ThumbnailSignals()

    def run(self) -> None:
        """执行缩略图生成，并把原始 RGBA 字节发回主线程。"""
        try:
            width, height, data = thumbnail_bytes(self.path, self.width, self.height)
        except Exception:
            # 读取失败时返回一个灰色占位图，避免单张异常图片中断整个列表。
            image = rounded_image(Image.new("RGBA", (self.width, self.height), (238, 242, 246, 255)))
            width, height, data = image.width, image.height, image.tobytes("raw", "RGBA")
        self.signals.ready.emit(self.generation, self.row, width, height, data)


class ScanSignals(QObject):
    """文件夹扫描任务完成后发给主线程的信号。"""

    ready = pyqtSignal(int, object, int)


class ScanWorker(QRunnable):
    """在线程池中递归扫描文件夹，统计图片文件和被忽略文件。"""

    def __init__(self, generation: int, folders: List[Path]) -> None:
        """保存本次扫描的版本号和文件夹列表。"""
        super().__init__()
        self.generation = generation
        self.folders = list(folders)
        self.signals = ScanSignals()

    def run(self) -> None:
        """递归扫描所有已选择文件夹，并返回图片路径和忽略数量。"""
        images = []
        ignored = 0
        for folder in self.folders:
            for path in folder.rglob("*"):
                if not path.is_file():
                    continue
                if is_image(path):
                    images.append((str(folder), str(path)))
                else:
                    ignored += 1
        self.signals.ready.emit(self.generation, images, ignored)


class ExportSignals(QObject):
    """批量导出任务向主线程报告进度、完成或失败的信号。"""

    progress = pyqtSignal(int, int, str)
    finished = pyqtSignal(str)
    failed = pyqtSignal(str)


class ExportWorker(QRunnable):
    """在线程池中批量生成水印图片，并复制源目录中的非图片文件。"""

    def __init__(self, folders: List[Path], output_dir: Path, settings: Dict, max_mb: Optional[float]) -> None:
        """保存导出任务所需的源文件夹、输出目录、水印配置和压缩限制。"""
        super().__init__()
        self.folders = list(folders)
        self.output_dir = output_dir
        self.settings = dict(settings)
        self.max_mb = max_mb
        self.signals = ExportSignals()

    def run(self) -> None:
        """执行批量导出，并持续向界面发送当前处理进度。"""
        try:
            files = []
            for folder in self.folders:
                for source in folder.rglob("*"):
                    if source.is_file():
                        files.append((folder, source))

            total = len(files)
            if total == 0:
                self.signals.progress.emit(0, 0, "没有需要导出的文件")
            for index, (folder, source) in enumerate(files, start=1):
                # 每个源文件夹在输出目录下保留原文件夹名和内部层级。
                rel = source.relative_to(folder)
                target = self.output_dir / folder.name / rel
                self.signals.progress.emit(index - 1, total, source.name)
                if is_image(source):
                    image = Image.open(source).convert("RGBA")
                    watermarked = render_watermarked(image, self.settings)
                    save_image_with_optional_compression(watermarked, source, target, self.max_mb)
                else:
                    # 非图片文件原样复制，满足“输出目录保留原目录内容”的需求。
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, target)
                self.signals.progress.emit(index, total, source.name)
        except Exception as exc:
            self.signals.failed.emit(str(exc))
            return
        self.signals.finished.emit(str(self.output_dir))
