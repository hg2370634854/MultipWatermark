from pathlib import Path
from typing import Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter

from core.fonts import load_font
from core.image_utils import clamp


def average_region_color(base: Image.Image, box: Tuple[int, int, int, int]) -> Tuple[int, int, int]:
    """计算图片指定区域的平均颜色，用于需要自动选择对比色时参考背景。"""
    left, top, right, bottom = [int(v) for v in box]
    # 将区域限制在图片范围内，避免水印贴边或越界时裁剪失败。
    left, top = max(0, left), max(0, top)
    right, bottom = min(base.width, right), min(base.height, bottom)
    if right <= left or bottom <= top:
        return (255, 255, 255)
    # 缩放到 1x1 后取像素，相当于快速拿到区域平均色。
    region = base.crop((left, top, right, bottom)).convert("RGB").resize((1, 1))
    return region.getpixel((0, 0))


def contrast_glow_color(rgb: Tuple[int, int, int]) -> Tuple[int, int, int, int]:
    """根据背景亮度返回黑色或白色外发光颜色。"""
    luminance = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    return (0, 0, 0, 210) if luminance > 150 else (255, 255, 255, 210)


def make_text_watermark(text: str, family: str, size: int, color: str, opacity: int, angle: int) -> Image.Image:
    """根据文字参数生成透明背景的文字水印图层。"""
    font = load_font(family, size)
    text = text or "watermark"
    dummy = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    # 先测量文字实际包围盒，再创建刚好能放下文字的透明图层。
    bbox = draw.textbbox((0, 0), text, font=font)
    width = max(1, bbox[2] - bbox[0])
    height = max(1, bbox[3] - bbox[1])
    padding = max(10, size // 3)
    layer = Image.new("RGBA", (width + padding * 2, height + padding * 2), (0, 0, 0, 0))
    layer_draw = ImageDraw.Draw(layer)
    # 这里的透明度语义是 0 为完全显示，100 为完全透明。
    alpha = int(255 * (100 - clamp(opacity, 0, 100)) / 100)
    rgb = Image.new("RGB", (1, 1), color).getpixel((0, 0))
    layer_draw.text((padding - bbox[0], padding - bbox[1]), text, font=font, fill=(*rgb, alpha))
    if angle:
        # expand=True 保留旋转后的完整水印，不裁掉边角。
        layer = layer.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    return layer


def make_image_watermark(path: str, scale: int, opacity: int, angle: int) -> Optional[Image.Image]:
    """读取用户选择的图片水印，并应用缩放、透明度和旋转。"""
    if not path:
        return None
    try:
        image = Image.open(path).convert("RGBA")
    except Exception:
        return None
    ratio = clamp(scale, 5, 200) / 100
    size = (max(1, int(image.width * ratio)), max(1, int(image.height * ratio)))
    image = image.resize(size, Image.Resampling.LANCZOS)
    # 只调整 alpha 通道，保留 PNG 原本的不规则透明边缘。
    alpha = image.getchannel("A").point(lambda p: int(p * (100 - clamp(opacity, 0, 100)) / 100))
    image.putalpha(alpha)
    if angle:
        image = image.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    return image


def add_contrast_glow(base: Image.Image, watermark: Image.Image, xy: Tuple[int, int], color: str, radius: int = 4) -> Image.Image:
    """基于水印非透明区域生成只在外部出现的发光图层。"""
    try:
        rgb = Image.new("RGB", (1, 1), color).getpixel((0, 0))
        glow_color = (*rgb, 210)
    except Exception:
        x, y = xy
        bg = average_region_color(base, (x, y, x + watermark.width, y + watermark.height))
        glow_color = contrast_glow_color(bg)
    alpha = watermark.getchannel("A")
    # 模糊 alpha 产生扩散效果，再把原始非透明区域挖掉，避免水印内部发光。
    blurred = alpha.filter(ImageFilter.GaussianBlur(radius=radius)).point(lambda p: min(180, int(p * 1.3)))
    solid = alpha.point(lambda p: 255 if p > 0 else 0)
    glow_alpha = Image.new("L", watermark.size, 0)
    glow_alpha.paste(blurred)
    glow_alpha.paste(0, mask=solid)
    glow = Image.new("RGBA", watermark.size, glow_color)
    glow.putalpha(glow_alpha)
    return glow


def expand_watermark_for_glow(watermark: Image.Image, padding: int = 12) -> Tuple[Image.Image, int]:
    """给水印四周增加透明留白，避免外发光被原图层边界裁掉。"""
    expanded = Image.new("RGBA", (watermark.width + padding * 2, watermark.height + padding * 2), (0, 0, 0, 0))
    expanded.alpha_composite(watermark, (padding, padding))
    return expanded, padding


def safe_alpha_composite(base: Image.Image, layer: Image.Image, xy: Tuple[int, int]) -> None:
    """把图层合成到图片上，自动裁剪超出图片边界的部分。"""
    x, y = xy
    left = max(0, x)
    top = max(0, y)
    right = min(base.width, x + layer.width)
    bottom = min(base.height, y + layer.height)
    if right <= left or bottom <= top:
        return
    # 当图层部分在图片外时，需要从图层内部裁出实际可见区域再合成。
    src_left = left - x
    src_top = top - y
    src = layer.crop((src_left, src_top, src_left + right - left, src_top + bottom - top))
    base.alpha_composite(src, (left, top))


def composite_one(base: Image.Image, watermark: Image.Image, xy: Tuple[int, int], settings: Dict) -> None:
    """在指定坐标合成一次水印，外发光始终先于水印本体绘制。"""
    if settings.get("glow_enabled", False):
        glow = add_contrast_glow(base, watermark, xy, settings.get("glow_color", "#FFFFFF"))
        safe_alpha_composite(base, glow, xy)
    safe_alpha_composite(base, watermark, xy)


def custom_position(image_size: Tuple[int, int], wm_size: Tuple[int, int], settings: Dict) -> Tuple[int, int]:
    """根据自定义位置表单计算水印左上角坐标。"""
    image_w, image_h = image_size
    wm_w, wm_h = wm_size
    # 表单支持 px 和百分比，百分比是相对于原图宽高计算。
    h_px = image_w * settings["horizontal_value"] / 100 if settings["horizontal_unit"] == "%" else settings["horizontal_value"]
    v_px = image_h * settings["vertical_value"] / 100 if settings["vertical_unit"] == "%" else settings["vertical_value"]
    x = h_px if settings["horizontal_anchor"] == "left" else image_w - wm_w - h_px
    y = v_px if settings["vertical_anchor"] == "top" else image_h - wm_h - v_px
    # 坐标限制在图片内部，避免拖动或输入过大时水印完全不可见。
    x = clamp(x, 0, max(0, image_w - wm_w))
    y = clamp(y, 0, max(0, image_h - wm_h))
    return int(round(x)), int(round(y))


def build_watermark(settings: Dict) -> Optional[Image.Image]:
    """根据当前模式创建文字水印或图片水印图层。"""
    if settings["mode"] == "text":
        return make_text_watermark(
            settings["text"],
            settings["font_family"],
            settings["font_size"],
            settings["font_color"],
            settings["opacity"],
            settings["angle"],
        )
    return make_image_watermark(
        settings["watermark_image"],
        settings["image_scale"],
        settings["opacity"],
        settings["angle"],
    )


def render_watermarked(image: Image.Image, settings: Dict) -> Image.Image:
    """按照当前表单配置渲染预览图或导出图。"""
    base = image.convert("RGBA")
    watermark = build_watermark(settings)
    if watermark is None:
        return base
    composite_watermark = watermark
    glow_padding = 0
    if settings.get("glow_enabled", False):
        composite_watermark, glow_padding = expand_watermark_for_glow(watermark)

    if settings["position_mode"] == "tile":
        sparsity = clamp(settings["sparsity"], 1, 99)
        # 稀疏度越大，水印之间的间距越大。
        gap_x = int(watermark.width * (0.25 + sparsity / 35))
        gap_y = int(watermark.height * (0.25 + sparsity / 35))
        step_x = max(1, watermark.width + gap_x)
        step_y = max(1, watermark.height + gap_y)
        # 从图片左上方开始铺，保证边缘也能覆盖到水印。
        start_x = -max(1, watermark.width // 2)
        start_y = -max(1, watermark.height // 2)
        for y in range(start_y, base.height + watermark.height, step_y):
            for x in range(start_x, base.width + watermark.width, step_x):
                composite_one(base, composite_watermark, (x - glow_padding, y - glow_padding), settings)
    else:
        x, y = custom_position(base.size, watermark.size, settings)
        composite_one(base, composite_watermark, (x - glow_padding, y - glow_padding), settings)
    return base


def save_image_with_optional_compression(image: Image.Image, source: Path, target: Path, max_mb: Optional[float]) -> None:
    """保存导出图片，并在需要时尽量压缩到指定大小以内。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    ext = source.suffix.lower()
    fmt = "JPEG" if ext in {".jpg", ".jpeg"} else source.suffix.replace(".", "").upper() or "PNG"
    if fmt == "JPG":
        fmt = "JPEG"
    # JPEG 不支持透明通道，保存前需要转成 RGB。
    output = image.convert("RGB") if fmt == "JPEG" else image

    if not max_mb or max_mb <= 0:
        output.save(target, format=fmt, quality=95, optimize=True)
        return

    limit = int(max_mb * 1024 * 1024)
    quality = 95
    working = output
    while True:
        tmp = target.with_suffix(target.suffix + ".tmp")
        kwargs = {"optimize": True}
        if fmt == "JPEG":
            kwargs["quality"] = quality
        elif fmt == "PNG":
            kwargs["compress_level"] = 9
        working.save(tmp, format=fmt, **kwargs)
        size = tmp.stat().st_size
        # PNG 主要依赖压缩等级；JPEG 可以继续降低质量，所以这里分别处理。
        if size <= limit or quality <= 35 or fmt != "JPEG":
            tmp.replace(target)
            break
        tmp.unlink(missing_ok=True)
        quality -= 10
        if quality <= 35 and min(working.size) > 600:
            # 质量降到较低仍超限时，再逐步缩小尺寸，避免死循环。
            working = working.resize((int(working.width * 0.9), int(working.height * 0.9)), Image.Resampling.LANCZOS)
            quality = 85
