from dataclasses import dataclass
from pathlib import Path
from typing import Tuple

from PIL import Image, ImageDraw


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


@dataclass
class ImageItem:
    """记录扫描到的图片，以及它所属的原始文件夹。"""

    root: Path
    path: Path

    @property
    def display_name(self) -> str:
        """返回相对于原始文件夹的路径，便于后续展示或导出时定位。"""
        try:
            return str(self.path.relative_to(self.root))
        except ValueError:
            return self.path.name


def is_image(path: Path) -> bool:
    """判断文件扩展名是否属于当前支持的图片格式。"""
    return path.suffix.lower() in IMAGE_EXTENSIONS


def clamp(value: float, low: float, high: float) -> float:
    """把数值限制在指定范围内。"""
    return max(low, min(high, value))


def rounded_image(image: Image.Image, radius: int = 12) -> Image.Image:
    """给图片添加抗锯齿圆角遮罩。"""
    rgba = image.convert("RGBA")
    scale = 4
    # 先放大绘制遮罩再缩小，圆角边缘会比直接绘制更平滑。
    mask = Image.new("L", (rgba.width * scale, rgba.height * scale), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle(
        (0, 0, rgba.width * scale - 1, rgba.height * scale - 1),
        radius=radius * scale,
        fill=255,
    )
    mask = mask.resize(rgba.size, Image.Resampling.LANCZOS)
    rgba.putalpha(Image.composite(rgba.getchannel("A"), mask, mask))
    return rgba


def decorate_thumbnail(image: Image.Image, selected: bool = False) -> Image.Image:
    """渲染列表缩略图，选中时在图片外侧绘制 4px 边框。"""
    if not selected:
        return rounded_image(image)
    scale = 4
    border = 4
    radius = 12
    canvas = Image.new("RGBA", image.size, (0, 0, 0, 0))
    # 先缩小真实图片，给外侧选中边框预留空间。
    inner_size = (max(1, image.width - border * 2), max(1, image.height - border * 2))
    inner = image.resize(inner_size, Image.Resampling.LANCZOS)
    canvas.alpha_composite(rounded_image(inner, radius=max(1, radius - border)), (border, border))
    # 边框也使用放大后绘制再缩小的方式，避免圆角锯齿。
    high = canvas.resize((canvas.width * scale, canvas.height * scale), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(high)
    inset = border * scale // 2
    draw.rounded_rectangle(
        (inset, inset, high.width - inset - 1, high.height - inset - 1),
        radius=radius * scale,
        outline=(37, 99, 235, 255),
        width=border * scale,
    )
    return high.resize(canvas.size, Image.Resampling.LANCZOS)


def thumbnail_bytes(path: Path, width: int, height: int) -> Tuple[int, int, bytes]:
    """读取图片并生成固定尺寸缩略图字节，供后台线程传回主线程。"""
    image = Image.open(path).convert("RGBA")
    # 使用填充裁剪而不是留白，保证左侧列表里每个缩略图尺寸一致。
    ratio = max(width / image.width, height / image.height)
    resized = image.resize((max(1, int(image.width * ratio)), max(1, int(image.height * ratio))), Image.Resampling.LANCZOS)
    left = max(0, (resized.width - width) // 2)
    top = max(0, (resized.height - height) // 2)
    cropped = resized.crop((left, top, left + width, top + height))
    rounded = decorate_thumbnail(cropped)
    return rounded.width, rounded.height, rounded.tobytes("raw", "RGBA")
