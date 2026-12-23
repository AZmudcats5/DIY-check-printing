"""Print-ready check PDFs from a Photoshop/Photopea template.

Asks for the settings, remembers them in config.json, fills in the template
and saves one PDF in output/. See README.md.
"""
import json
import logging
import os
import re
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

HERE = Path(__file__).resolve().parent


class Problem(Exception):
    """Something the user can fix. Shown as a plain message."""


def install_help(reason):
    python = re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable)  # IDLE runs pythonw
    needed = HERE / "requirements.txt"
    return (f"Problem: {reason} Paste this into Command Prompt, then try again:\n"
            f'"{python}" -m pip install -r "{needed}"')


try:
    import numpy as np
    import uharfbuzz as hb
    from fontTools.pens.basePen import BasePen
    from fontTools.ttLib import TTFont
    from PIL import Image
    from psd_tools import PSDImage
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    found = version("psd-tools")
    if tuple(int(n) for n in re.findall(r"\d+", found)[:2]) < (1, 10):
        sys.exit(install_help(f"psd-tools {found} is too old to read the template."))
except (ImportError, PackageNotFoundError) as error:
    sys.exit(install_help(f"a library is missing ({error})."))

logging.getLogger("fontTools").setLevel(logging.ERROR)  # hide harmless notes about old fonts

CONFIG_FILE = HERE / "config.json"
KEYS_FILE = HERE / "keys.py"
TEMPLATE = HERE / "template.psd"
FONT_DIR = HERE / "fonts"
OUTPUT_DIR = HERE / "output"

DPI = 600         # resolution of the template (5100 x 6600 = 8.5 x 11 in)
PT = 72 / DPI     # template pixels -> PDF points
MICR_PITCH = 9.0  # bank line spacing in points: 1/8 inch per character
MAX_CHECKS = 3000  # guards against a typo in the range
VOID_NUMBER = 555  # check number printed on void checks

# config.json name, question, value the first time
DETAILS = [
    ("name", "Name", ""),
    ("address", "Street address", ""),
    ("city", "City, state and zip", ""),
    ("bank", "Bank name", ""),
    ("check_size", "Check size (1 = full size, 0.81 = smaller)", 1.0),
]


# ---------- questions and settings ----------

def ask(question, default, clean=str):
    """Ask until the answer is usable. Enter keeps the default."""
    while True:
        hint = f" [{default}]" if default not in ("", None) else ""
        answer = input(f"{question}{hint}: ").strip()
        try:
            return clean(answer or str(default))
        except Problem as problem:
            print(f"  {problem}")


def clean_size(text):
    try:
        size = float(text)
    except ValueError:
        size = 0
    if not 0.5 <= size <= 1:
        raise Problem("Enter a number from 0.5 to 1.")
    return size


def clean_key_1(text):
    if not re.fullmatch(r"[0-9]{9}", text):
        raise Problem("KEY_1 must be exactly 9 digits.")
    weights = (3, 7, 1) * 3
    if text == "0" * 9 or sum(w * int(d) for w, d in zip(weights, text)) % 10:
        raise Problem("KEY_1 isn't a valid number. Check it for a typo.")
    return text


def clean_key_2(text):
    if not re.fullmatch(r"[0-9]+", text) or not int(text):
        raise Problem("KEY_2 must be your own number, digits only.")
    return text


def clean_choice(text):
    if text not in ("1", "2"):
        raise Problem("Type 1 or 2.")
    return text


def parse_checks(text):
    """'200-299' or '207, 210-212' -> list of check numbers."""
    numbers = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        match = re.fullmatch(r"([0-9]+)(?:\s*(?:-|to)\s*([0-9]+))?", part)
        if not match:
            raise Problem("Enter check numbers like 200-299, or 207 for just one.")
        start, end = int(match[1]), int(match[2] or match[1])
        if end < start:
            raise Problem(f"{start}-{end} is backwards. Put the lower number first.")
        if len(numbers) + end - start + 1 > MAX_CHECKS:
            raise Problem(f"That's more than {MAX_CHECKS} checks. Is it a typo?")
        numbers.extend(range(start, end + 1))
    if not numbers:
        raise Problem("Enter check numbers like 200-299, or 207 for just one.")
    if len(set(numbers)) < len(numbers):
        raise Problem("Some check numbers are in there twice.")
    return numbers


def load_keys():
    if not KEYS_FILE.exists():
        print("No keys.py yet, so let's make it. The README says what each key is.")
        one = ask("KEY_1", "", clean_key_1)
        two = ask("KEY_2", "", clean_key_2)
        KEYS_FILE.write_text(f'KEY_1 = "{one}"\nKEY_2 = "{two}"\n', encoding="utf-8")
        return one, two
    try:
        from keys import KEY_1, KEY_2
    except ImportError:
        raise Problem("keys.py needs both KEY_1 and KEY_2.")
    if not (isinstance(KEY_1, str) and isinstance(KEY_2, str)):
        raise Problem("Put quotes around both values in keys.py.")
    return clean_key_1(KEY_1.strip()), clean_key_2(KEY_2.strip())


def load_config():
    if not CONFIG_FILE.exists():
        return {}
    try:
        config = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
    except ValueError as error:
        raise Problem(f"config.json has a typo in it ({error}). Fix it, or delete it to start over.")
    if not isinstance(config, dict):
        raise Problem("config.json isn't in the right format. Delete it to start over.")
    return config


def save_config(config):
    CONFIG_FILE.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def ask_details():
    config = load_config()
    change = any(key not in config for key, _, _ in DETAILS)
    if not change:
        print("Saved details:")
        for key, question, _ in DETAILS:
            print(f"  {question}: {config[key]}")
        change = input("Press Enter to keep these, or type c to change them: ").strip() != ""
    if change:
        print("Press Enter to keep what's in [brackets].")
        for key, question, first in DETAILS:
            clean = clean_size if key == "check_size" else str
            config[key] = ask(question, config.get(key, first), clean)
        save_config(config)
    config["check_size"] = clean_size(config["check_size"])
    return config


def ask_checks(config):
    last = str(config.get("last_checks", ""))
    question, default = "Check numbers, like 200-299", ""
    if last:
        after = max(parse_checks(last)) + 1
        question += f" (last time: {last})"
        default = f"{after}-{after + 2}"
    return ask(question, default, parse_checks)


def describe(numbers):
    """[207, 208, 209, 215] -> '207-209, 215'"""
    parts = []
    for n in numbers:
        if parts and n == parts[-1][1] + 1:
            parts[-1][1] = n
        else:
            parts.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in parts)


# ---------- fonts ----------

def plain(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


class PathPen(BasePen):
    """Draws a glyph into a PDF path at a given position and size."""

    def __init__(self, glyphs, path, x, y, sx, sy):
        super().__init__(glyphs)
        self.path, self.x, self.y, self.sx, self.sy = path, x, y, sx, sy

    def _pt(self, p):
        return self.x + p[0] * self.sx, self.y + p[1] * self.sy

    def _moveTo(self, p):
        self.path.moveTo(*self._pt(p))

    def _lineTo(self, p):
        self.path.lineTo(*self._pt(p))

    def _curveToOne(self, a, b, c):
        self.path.curveTo(*self._pt(a), *self._pt(b), *self._pt(c))

    def _closePath(self):
        self.path.close()


class Font:
    def __init__(self, file):
        self.file = file
        self.tt = TTFont(file)
        self.glyphs = self.tt.getGlyphSet()
        self.em = self.tt["head"].unitsPerEm
        self.names = {plain(n) for i in (1, 4, 6) if (n := self.tt["name"].getDebugName(i))}
        self.cmap = self.tt.getBestCmap() or {}
        self.shaper = hb.Font(hb.Face(file.read_bytes()))

    def layout(self, text, tracking=0):
        """[(glyph name, x)] with kerning, and the total width, in font units."""
        for ch in text:
            if ord(ch) not in self.cmap:
                raise Problem(f"The font {self.file.name} has no character for {ch!r}.")
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(self.shaper, buffer)
        x, placed = 0, []
        for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions):
            placed.append((self.tt.getGlyphName(info.codepoint), x + pos.x_offset))
            x += pos.x_advance + tracking * self.em / 1000
        return placed, x - (tracking * self.em / 1000 if placed else 0)

    def put(self, pdf, placed, x, y, sx, sy, color):
        path = pdf.beginPath()
        for glyph, offset in placed:
            self.glyphs[glyph].draw(PathPen(self.glyphs, path, x + offset * sx, y, sx, sy))
        pdf.setFillColorRGB(*color)
        pdf.drawPath(path, stroke=0, fill=1, fillMode=1)


def load_fonts():
    return [Font(f) for f in sorted(FONT_DIR.glob("*")) if f.suffix.lower() in (".ttf", ".otf")]


def pick_font(fonts, wanted):
    for font in fonts:
        if plain(wanted) in font.names or plain(wanted) == plain(font.file.stem):
            return font
    if "micr" in plain(wanted):  # any MICR font works for the bank line
        for font in fonts:
            if "micr" in plain(font.file.stem) or any("micr" in name for name in font.names):
                return font
        raise Problem("There's no MICR font in the fonts folder. The README says where to get a free one.")
    raise Problem(f"The template uses the font {wanted}. Put its .ttf file in the fonts folder.")


# ---------- template ----------

class Field:
    """A text layer the script fills in: its position, font, size and color."""

    def __init__(self, layer, fonts):
        style = layer.engine_dict["StyleRun"]["RunArray"][0]["StyleSheet"]["StyleSheetData"]
        name = str(layer.resource_dict["FontSet"][int(style.get("Font", 0))]["Name"]).strip("'\"")
        self.font = pick_font(fonts, name)
        self.text = layer.text.strip("\r\n\x03 ")
        xx, _, _, yy, self.x, self.y = layer.transform
        size = float(style.get("FontSize", 12))
        self.sx = size * xx * float(style.get("HorizontalScale", 1)) / self.font.em
        self.sy = size * yy * float(style.get("VerticalScale", 1)) / self.font.em
        self.tracking = float(style.get("Tracking", 0))
        paragraph = layer.engine_dict["ParagraphRun"]["RunArray"][0]["ParagraphSheet"]["Properties"]
        self.shift = {1: 1.0, 2: 0.5}.get(int(paragraph.get("Justification", 0)), 0.0)
        fill = style.get("FillColor")
        self.color = (0, 0, 0)
        if fill and len(fill["Values"]) == 4:
            self.color = tuple(float(v) for v in fill["Values"])[1:]

    def draw(self, pdf, value, origin, scale, page_width):
        placed, width = self.font.layout(value, self.tracking)
        left = self.x - width * self.sx * self.shift
        if left < 0 or left + width * self.sx > page_width:
            raise Problem(f"{value!r} is too long to fit on the check.")
        self.font.put(pdf, placed, origin[0] + left * scale, origin[1] - self.y * scale,
                      self.sx * scale, self.sy * scale, self.color)


class BankLine(Field):
    """The bottom line, always at the standard size and on one even 1/8 inch grid."""

    def draw(self, pdf, values, origin, scale, page_width):
        numbers = iter(values)
        text = re.sub(r"\d+", lambda _: next(numbers), self.text)
        if origin[0] + self.x * scale + len(text) * MICR_PITCH > origin[0] + page_width * scale - 18:
            raise Problem("Your numbers are too long for the bottom line. "
                          "Remove some spaces between them in the template.")
        unit = MICR_PITCH / self.font.glyphs[self.font.cmap[ord("0")]].width
        placed = [(self.font.cmap[ord(ch)], i * MICR_PITCH / unit)
                  for i, ch in enumerate(text) if ch != " "]
        self.font.put(pdf, placed, origin[0] + self.x * scale, origin[1] - self.y * scale,
                      unit, unit, self.color)


def background(psd, filled):
    """The template as one picture, without the text the script fills in."""
    page = np.array(psd.topil().convert("RGB"))
    others = [l for l in psd.descendants()
              if not l.is_group() and l.is_visible() and l not in filled and l.width and l.height]
    for layer in filled:
        l, t = max(layer.left - 6, 0), max(layer.top - 6, 0)
        r, b = min(layer.right + 6, psd.width), min(layer.bottom + 6, psd.height)
        patch = np.full((b - t, r - l, 3), 255.0)
        for other in others:  # rebuild what's behind the text
            x0, y0 = max(l, other.left), max(t, other.top)
            x1, y1 = min(r, other.right), min(b, other.bottom)
            if x0 >= x1 or y0 >= y1:
                continue
            piece = other.topil().convert("RGBA").crop(
                (x0 - other.left, y0 - other.top, x1 - other.left, y1 - other.top))
            piece = np.asarray(piece, dtype=float)
            alpha = piece[:, :, 3:] / 255 * other.opacity / 255
            area = patch[y0 - t:y1 - t, x0 - l:x1 - l]
            area[:] = area * (1 - alpha) + piece[:, :, :3] * alpha
        page[t:b, l:r] = np.rint(patch)
    image = Image.fromarray(page)
    if (page.max(axis=2) == page.min(axis=2)).all():
        image = image.convert("L")
    return image


def load_template():
    if not TEMPLATE.exists():
        raise Problem("template.psd is missing.")
    psd = PSDImage.open(TEMPLATE)
    fonts = load_fonts()
    found, filled = {}, []
    for layer in psd.descendants():
        if layer.kind != "type" or not layer.is_visible():
            continue
        text = layer.text.strip("\r\n\x03 ")
        marker = re.fullmatch(r"\{(name|address|city|bank|number)\}", text)
        if marker:
            found.setdefault(marker[1], []).append(Field(layer, fonts))
        elif re.fullmatch(r"\D*\d+\D+\d+\D+\d+\D*", text) and len(text.split()) == 3:
            found.setdefault("bank_line", []).append(BankLine(layer, fonts))
        else:
            continue
        filled.append(layer)

    count = len(found.get("number", []))
    if not count or len(found.get("bank_line", [])) != count:
        raise Problem("template.psd needs a {number} text layer and a bottom line on every check.")
    for name, fields in found.items():
        fields.sort(key=lambda f: f.y)
        if len(fields) != count:
            raise Problem(f"template.psd has {{{name}}} on {len(fields)} of its {count} checks.")
    checks = [{name: fields[i] for name, fields in found.items()} for i in range(count)]

    # Where one check stops and the next begins, for blanking unused ones.
    cuts = [0]
    for above, below in zip(checks, checks[1:]):
        cuts.append((above["bank_line"].y * 2 + min(f.y for f in below.values())) / 3)
    cuts.append(psd.height)
    return background(psd, filled), checks, list(zip(cuts, cuts[1:]))


# ---------- output ----------

def draw_void(pdf, fields, origin, scale, page_width):
    """Big see-through VOID across the check, clear of the bank line."""
    font = fields["number"].font
    placed, width = font.layout("VOID", 40)
    top, bottom = fields["number"].y, fields["bank_line"].y
    size = 0.62 * page_width * scale / width
    letter_height = 0.65 * font.em * size
    pdf.saveState()
    pdf.translate(origin[0] + page_width / 2 * scale, origin[1] - (top + (bottom - top) * 0.36) * scale)
    pdf.rotate(10)
    pdf.setFillAlpha(0.4)
    font.put(pdf, placed, -width * size / 2, -letter_height / 2, size, size, (0, 0, 0))
    pdf.restoreState()


def build(numbers, keys, config, target, void=False):
    image, checks, slots = load_template()
    if void:
        numbers = numbers * len(checks)  # fill the page, so no check paper is wasted
    size = config["check_size"]
    scale = PT * size
    page_width, page_height = image.width * PT, image.height * PT
    width, height = page_width * size, page_height * size
    left, bottom = (page_width - width) / 2, (page_height - height) / 2
    origin = left, bottom + height  # top left corner of the design

    pdf = canvas.Canvas(str(target), pagesize=(page_width, page_height))
    pdf.setTitle("Batch")
    pdf.setViewerPreference("PrintScaling", "None")  # ask PDF viewers for "actual size"
    picture = ImageReader(image)
    pages = 0
    for i in range(0, len(numbers), len(checks)):
        batch = numbers[i:i + len(checks)]
        pdf.drawImage(picture, left, bottom, width, height)
        for number, fields in zip(batch, checks):
            values = {**config, "number": str(number), "bank_line": (*keys, str(number))}
            for name, field in fields.items():
                value = values[name]
                if value:
                    field.draw(pdf, value, origin, scale, image.width)
            if void:
                draw_void(pdf, fields, origin, scale, image.width)
        for start, end in slots[len(batch):]:
            pdf.setFillColorRGB(1, 1, 1)
            pdf.rect(left, origin[1] - end * scale, width, (end - start) * scale, stroke=0, fill=1)
        pdf.showPage()
        pages += 1
    pdf.save()
    return pages, len(checks)


def main():
    void = ask("Print 1) checks or 2) void checks?", "1", clean_choice) == "2"
    keys = load_keys()
    config = ask_details()
    numbers = [VOID_NUMBER] if void else ask_checks(config)
    OUTPUT_DIR.mkdir(exist_ok=True)
    target = OUTPUT_DIR / ("void.pdf" if void else f"{min(numbers)}-{max(numbers)}.pdf")
    draft = target.with_suffix(".tmp")
    print("Building...")
    try:
        pages, per_page = build(numbers, keys, config, draft, void)
        os.replace(draft, target)
    except PermissionError:
        raise Problem(f"Can't save {target.name}. Close it if it's open, then try again.")
    finally:
        draft.unlink(missing_ok=True)
    if void:
        print(f"Done: {per_page} void checks on one page -> {target}")
        return
    config["last_checks"] = describe(numbers)
    save_config(config)
    print(f"Done: {len(numbers)} checks on {pages} pages -> {target}")
    spare = pages * per_page - len(numbers)
    if spare:
        print(f"The last {spare} on the final page left blank.")


if __name__ == "__main__":
    try:
        main()
    except Problem as problem:
        sys.exit(f"Problem: {problem}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped.")
