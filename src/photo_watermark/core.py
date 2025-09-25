# src/photo_watermark/core.py
from PIL import Image, ImageDraw, ImageFont, ImageEnhance
import piexif
import os
import json
from datetime import datetime
from typing import Tuple, Optional, Union, List, Dict

# 支持的图片扩展名（lowercase）
IMG_EXTS = {'.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.gif'}

# 兼容 Pillow 的重采样常量
try:
    RESAMPLE = Image.Resampling.LANCZOS
except AttributeError:
    RESAMPLE = getattr(Image, "LANCZOS", Image.BICUBIC)

# 模板存储路径（用户主目录）
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".photo_watermark")
TEMPLATES_FILE = os.path.join(CONFIG_DIR, "templates.json")
LAST_FILE = os.path.join(CONFIG_DIR, "last.json")

def _ensure_dir(path: str):
    if path:
        os.makedirs(path, exist_ok=True)

def get_date_from_exif(path: str) -> str:
    try:
        exif = piexif.load(path)
        dto = exif.get('Exif', {}).get(piexif.ExifIFD.DateTimeOriginal)
        if dto:
            if isinstance(dto, bytes):
                dto = dto.decode(errors='ignore')
            return dto.split(' ')[0].replace(':', '-')
        dt = exif.get('0th', {}).get(piexif.ImageIFD.DateTime)
        if dt:
            if isinstance(dt, bytes):
                dt = dt.decode(errors='ignore')
            return dt.split(' ')[0].replace(':', '-')
    except Exception:
        pass
    try:
        ts = os.path.getmtime(path)
        return datetime.fromtimestamp(ts).strftime('%Y-%m-%d')
    except Exception:
        return ''

def generate_thumbnail(path: str, size: int = 96, preserve_alpha: bool = True) -> Image.Image:
    try:
        with Image.open(path) as im:
            im = im.copy()
            if preserve_alpha:
                if im.mode not in ('RGBA',):
                    try:
                        im = im.convert('RGBA')
                    except Exception:
                        im = im.convert('RGB')
            else:
                if im.mode != 'RGB':
                    im = im.convert('RGB')
            im.thumbnail((size, size), RESAMPLE)
            return im
    except Exception:
        bg = Image.new('RGBA', (size, size), (200,200,200,255))
        return bg

def _parse_color(color: Union[str, Tuple[int,int,int], Tuple[int,int,int,int]]):
    if isinstance(color, tuple):
        if len(color) == 3: return (color[0], color[1], color[2], 255)
        if len(color) == 4: return color
    if not color: return (255,255,255,255)
    s = str(color).strip()
    if s.startswith('#'):
        s = s[1:]
        if len(s) == 6:
            r = int(s[0:2], 16); g = int(s[2:4], 16); b = int(s[4:6], 16)
            return (r,g,b,255)
        if len(s) == 3:
            r = int(s[0]*2,16); g = int(s[1]*2,16); b = int(s[2]*2,16)
            return (r,g,b,255)
    if ',' in s:
        parts = [int(p.strip()) for p in s.split(',')][:3]
        return (parts[0], parts[1], parts[2], 255)
    named = {'white':(255,255,255,255), 'black':(0,0,0,255)}
    return named.get(s.lower(), (255,255,255,255))

def _choose_font(font_path: Optional[str], size: int):
    if font_path and os.path.exists(font_path):
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            pass
    candidates = [
        "arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/Library/Fonts/Arial.ttf",
    ]
    for c in candidates:
        try:
            return ImageFont.truetype(c, size)
        except Exception:
            continue
    return ImageFont.load_default()

def _compute_position_from_relative(rel: Tuple[float,float], img_size: Tuple[int,int], overlay_size: Tuple[int,int]):
    """
    rel: (rx, ry) in [0,1] representing center position relative to image.
    overlay_size: (w, h)
    返回 top-left (x,y)
    """
    iw, ih = img_size
    w, h = overlay_size
    rx, ry = rel
    x = int(rx * iw - w/2)
    y = int(ry * ih - h/2)
    # clamp
    x = max(0, min(int(iw-w), x))
    y = max(0, min(int(ih-h), y))
    return (x, y)

def _compute_position(pos_name: str, img_size: Tuple[int,int], overlay_size: Tuple[int,int], margin:int=10):
    iw, ih = img_size
    w, h = overlay_size
    pos = pos_name.lower()
    if pos == 'top-left':
        return (margin, margin)
    if pos == 'top-right':
        return (iw - w - margin, margin)
    if pos == 'bottom-left':
        return (margin, ih - h - margin)
    if pos == 'center':
        return ((iw - w)//2, (ih - h)//2)
    return (iw - w - margin, ih - h - margin)

def render_text_on_image_pil(
    base_image: Image.Image,
    text: str,
    *,
    font_path: Optional[str] = None,
    font_size: int = 36,
    color: Union[str, Tuple[int,int,int]] = '#FFFFFF',
    opacity: float = 1.0,
    position: Union[str, Tuple[float,float]] = 'bottom-right',
    margin: int = 10,
    stroke_width: int = 2,
    stroke_fill: Union[str, Tuple[int,int,int]] = 'black'
) -> Image.Image:
    """
    position: either named position string or (rx, ry) relative coords in [0,1]
    """
    if not isinstance(base_image, Image.Image):
        base = Image.open(base_image).convert('RGBA')
    else:
        base = base_image.convert('RGBA')
    txt_layer = Image.new('RGBA', base.size, (255,255,255,0))
    draw = ImageDraw.Draw(txt_layer)
    font = _choose_font(font_path, font_size)
    try:
        bbox = draw.textbbox((0,0), text, font=font)
        text_w = bbox[2] - bbox[0]; text_h = bbox[3] - bbox[1]
    except Exception:
        text_w, text_h = draw.textsize(text, font=font)
    # determine top-left pos
    if isinstance(position, (tuple, list)) and len(position) == 2:
        pos = _compute_position_from_relative((float(position[0]), float(position[1])), base.size, (text_w, text_h))
    else:
        pos = _compute_position(position, base.size, (text_w, text_h), margin=margin)
    fill = _parse_color(color)
    stroke_fill_parsed = _parse_color(stroke_fill)
    try:
        draw.text(pos, text, font=font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill_parsed)
    except TypeError:
        x,y = pos
        for ox,oy in [(-1,0),(1,0),(0,-1),(0,1)]:
            draw.text((x+ox,y+oy), text, font=font, fill=stroke_fill_parsed)
        draw.text(pos, text, font=font, fill=fill)
    if opacity < 0.999:
        alpha = txt_layer.split()[-1].point(lambda p: int(p * opacity))
        txt_layer.putalpha(alpha)
    out = Image.alpha_composite(base, txt_layer)
    return out.convert('RGB')

def add_text_watermark(
    image_or_path: Union[str, Image.Image],
    text: str,
    out_path: str,
    *,
    font_path: Optional[str] = None,
    font_size: int = 36,
    color: Union[str, Tuple[int,int,int]] = '#FFFFFF',
    opacity: float = 1.0,
    position: Union[str, Tuple[float,float]] = 'bottom-right',
    margin: int = 10,
    stroke_width: int = 2,
    stroke_fill: Union[str, Tuple[int,int,int]] = 'black',
    quality:int = 95,
) -> str:
    if isinstance(image_or_path, str):
        base = Image.open(image_or_path).convert('RGBA')
    else:
        base = image_or_path.convert('RGBA')
    rendered = render_text_on_image_pil(
        base, text,
        font_path=font_path, font_size=font_size,
        color=color, opacity=opacity, position=position,
        margin=margin, stroke_width=stroke_width, stroke_fill=stroke_fill
    )
    _ensure_dir(os.path.dirname(out_path))
    ext = os.path.splitext(out_path)[1].lower()
    if ext in ('.jpg', '.jpeg'):
        rendered = rendered.convert('RGB')
        rendered.save(out_path, 'JPEG', quality=quality)
    else:
        rendered.save(out_path)
    return out_path

def add_image_watermark(
    image_or_path: Union[str, Image.Image],
    watermark_path: str,
    out_path: str,
    *,
    scale: float = 0.2,
    opacity: float = 1.0,
    position: Union[str, Tuple[float,float]] = 'bottom-right',
    margin: int = 10,
    quality:int = 95
) -> str:
    if isinstance(image_or_path, str):
        base = Image.open(image_or_path).convert('RGBA')
    else:
        base = image_or_path.convert('RGBA')
    wm = Image.open(watermark_path).convert('RGBA')
    bw, bh = base.size
    target_w = max(1, int(bw * scale))
    ratio = target_w / max(1, wm.size[0])
    new_w = max(1, int(wm.size[0] * ratio))
    new_h = max(1, int(wm.size[1] * ratio))
    wm = wm.resize((new_w, new_h), RESAMPLE)
    if opacity < 0.999:
        alpha = wm.split()[-1].point(lambda p: int(p * opacity))
        wm.putalpha(alpha)
    # position can be relative
    if isinstance(position, (tuple, list)) and len(position) == 2:
        pos = _compute_position_from_relative((float(position[0]), float(position[1])), base.size, (new_w, new_h))
    else:
        pos = _compute_position(position, base.size, (new_w, new_h), margin=margin)
    layer = Image.new('RGBA', base.size, (255,255,255,0))
    layer.paste(wm, pos, wm)
    out = Image.alpha_composite(base, layer)
    _ensure_dir(os.path.dirname(out_path))
    if os.path.splitext(out_path)[1].lower() in ('.jpg', '.jpeg'):
        out = out.convert('RGB')
        out.save(out_path, 'JPEG', quality=quality)
    else:
        out.save(out_path)
    return out_path

def process_batch(
    inputs: List[str],
    out_dir: str,
    naming_rule: Dict = None,
    *,
    mode: str = 'text',
    text: str = '',
    watermark_image: str = '',
    options: Dict = None
) -> List[str]:
    _ensure_dir(out_dir)
    opts = options or {}
    nr = naming_rule or {}
    keep = nr.get('keep_name', True)
    prefix = nr.get('prefix', '')
    suffix = nr.get('suffix', '_watermarked')
    saved = []
    for p in inputs:
        if not os.path.isfile(p): continue
        ext = os.path.splitext(p)[1].lower()
        if ext not in IMG_EXTS: continue
        base_name = os.path.basename(p)
        name, _ = os.path.splitext(base_name)
        if keep:
            out_name = prefix + base_name
        else:
            out_name = f"{prefix}{name}{suffix}{ext}"
        out_path = os.path.join(out_dir, out_name)
        try:
            if mode == 'text':
                add_text_watermark(p, text, out_path, **opts)
            else:
                add_image_watermark(p, watermark_image, out_path, **opts)
            saved.append(out_path)
        except Exception:
            continue
    return saved

# -----------------------------
# Template management (save/load/delete + last used)
# -----------------------------
def _load_templates_file():
    _ensure_dir(CONFIG_DIR)
    if not os.path.exists(TEMPLATES_FILE):
        with open(TEMPLATES_FILE, 'w', encoding='utf-8') as f:
            json.dump({"templates": {}, "last_used": None}, f, indent=2)
    try:
        with open(TEMPLATES_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {"templates": {}, "last_used": None}

def list_templates() -> List[str]:
    data = _load_templates_file()
    return list(data.get("templates", {}).keys())

def save_template(name: str, settings: Dict):
    data = _load_templates_file()
    data.setdefault("templates", {})[name] = settings
    data["last_used"] = name
    with open(TEMPLATES_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_template(name: str) -> Optional[Dict]:
    data = _load_templates_file()
    return data.get("templates", {}).get(name)

def delete_template(name: str):
    data = _load_templates_file()
    if "templates" in data and name in data["templates"]:
        del data["templates"][name]
        if data.get("last_used") == name:
            data["last_used"] = None
        with open(TEMPLATES_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

def save_last_settings(settings: Dict):
    _ensure_dir(CONFIG_DIR)
    try:
        with open(LAST_FILE, 'w', encoding='utf-8') as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def load_last_settings() -> Optional[Dict]:
    if not os.path.exists(LAST_FILE):
        return None
    try:
        with open(LAST_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None
