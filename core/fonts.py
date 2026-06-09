from functools import lru_cache
from pathlib import Path
from typing import Optional

from PIL import ImageFont


FONT_FAMILIES = [
    "苹方",
    "黑体",
    "宋体",
    "楷体",
    "微软雅黑",
    "思源黑体",
    "Arial",
    "Helvetica",
    "Times New Roman",
    "Courier New",
    "PingFang SC",
    "Songti SC",
    "Heiti SC",
]

FONT_ALIASES = {
    "苹方": [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/苹方.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
    ],
    "黑体": [
        "/System/Library/Fonts/STHeiti Light.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/SimHei.ttf",
    ],
    "宋体": [
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/Supplemental/SimSun.ttf",
    ],
    "楷体": [
        "/System/Library/Fonts/Supplemental/Kaiti.ttc",
        "/System/Library/Fonts/Supplemental/Kai.ttf",
    ],
    "微软雅黑": [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyh.ttf",
    ],
    "思源黑体": [
        "/System/Library/Fonts/SourceHanSans.ttc",
        "/Library/Fonts/SourceHanSansSC-Regular.otf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ],
    "pingfangsc": ["/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/Hiragino Sans GB.ttc"],
    "songtisc": ["/System/Library/Fonts/Supplemental/Songti.ttc"],
    "heitisc": ["/System/Library/Fonts/STHeiti Light.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"],
    "arial": ["/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"],
    "timesnewroman": ["/System/Library/Fonts/Supplemental/Times New Roman.ttf", "C:/Windows/Fonts/times.ttf"],
    "couriernew": ["/System/Library/Fonts/Supplemental/Courier New.ttf", "C:/Windows/Fonts/cour.ttf"],
}


@lru_cache(maxsize=64)
def find_font_file(family: str) -> Optional[str]:
    """根据界面里的字体名称查找本机字体文件，包含中文字体别名。"""
    normalized = family.lower().replace(" ", "")
    alias_candidates = FONT_ALIASES.get(family, []) + FONT_ALIASES.get(normalized, [])
    for candidate in alias_candidates:
        path = Path(candidate)
        if path.exists():
            return str(path)

    # 先查常见系统字体路径，避免每次都遍历较大的字体目录。
    direct_candidates = [
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"),
        Path("/System/Library/Fonts/Supplemental/Courier New.ttf"),
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/STHeiti Light.ttc"),
        Path("/System/Library/Fonts/Supplemental/Songti.ttc"),
    ]
    for path in direct_candidates:
        if path.exists() and normalized in path.stem.lower().replace(" ", ""):
            return str(path)

    font_dirs = [
        Path("/System/Library/Fonts/Supplemental"),
        Path("/System/Library/Fonts"),
        Path("/Library/Fonts"),
        Path.home() / "Library/Fonts",
        Path("/usr/share/fonts"),
    ]
    candidates = []
    for font_dir in font_dirs:
        if not font_dir.exists():
            continue
        for path in font_dir.glob("*"):
            if path.suffix.lower() in {".ttf", ".otf", ".ttc"}:
                score = 0
                name = path.stem.lower().replace(" ", "")
                if normalized and normalized in name:
                    # 优先选择名称直接匹配且不是粗体/斜体的常规字重。
                    score += 10
                    if "bold" not in name and "italic" not in name:
                        score += 1
                    candidates.append((score, path))
    candidates.sort(reverse=True)
    return str(candidates[0][1]) if candidates else None


def load_font(family: str, size: int) -> ImageFont.FreeTypeFont:
    """为 Pillow 绘制文字加载字体，失败时回退到可显示中文的字体。"""
    font_path = find_font_file(family)
    if font_path:
        try:
            return ImageFont.truetype(font_path, size=size)
        except Exception:
            pass
    # 即使用户选择的字体不可用，也尽量保证中文水印能正常显示。
    fallback = find_font_file("苹方") or find_font_file("黑体") or find_font_file("Arial")
    if fallback:
        return ImageFont.truetype(fallback, size=size)
    return ImageFont.load_default()
