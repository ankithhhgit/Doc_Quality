"""Synthetic, fully fictional document photos rendered with Pillow.

Used by unit tests (Stage 2+) and the evaluation dataset (Stage 5).
All names, numbers and organisations are invented; ID cards are marked SPECIMEN.

Pipeline: render_page() -> photograph() (place page on a background, like a
phone photo) -> optional degradation (blur, darken, glare, crop, low-res, rotate).
"""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

PAPER = (238, 236, 230)
INK = (28, 28, 34)
MUTED = (90, 90, 100)


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


# --------------------------------------------------------------------------
# Page templates
# --------------------------------------------------------------------------

def _text(d, xy, s, size=22, fill=INK):
    d.text(xy, s, font=font(size), fill=fill)


def _invoice(d, w, h):
    _text(d, (60, 50), "INVOICE", 48)
    _text(d, (60, 115), "Brightwater Supplies Ltd (fictional)", 22, MUTED)
    _text(d, (w - 360, 60), "Invoice No: INV-2024-0042", 22)
    _text(d, (w - 360, 92), "Invoice Date: 12 March 2024", 22)
    _text(d, (w - 360, 124), "Due Date: 11 April 2024", 22)
    _text(d, (60, 190), "Bill To:", 24)
    _text(d, (60, 222), "Northwind Trading Co.", 22)
    _text(d, (60, 250), "14 Example Street, Sampletown", 22)
    y = 330
    d.line((60, y - 10, w - 60, y - 10), fill=INK, width=2)
    for x, col in zip((60, 470, 560, 690), ("Description", "Qty", "Unit Price", "Amount")):
        _text(d, (x, y), col, 22)
    d.line((60, y + 34, w - 60, y + 34), fill=INK, width=1)
    rows = [("Printer paper A4 (box)", 4, 24.50), ("Toner cartridge", 2, 61.00),
            ("Desk organiser", 3, 12.75), ("Delivery charge", 1, 9.99)]
    y += 50
    sub = 0.0
    for desc, q, p in rows:
        amt = q * p
        sub += amt
        for x, s in zip((60, 470, 560, 690), (desc, str(q), f"{p:.2f}", f"{amt:.2f}")):
            _text(d, (x, y), s, 22)
        y += 40
    d.line((470, y + 5, w - 60, y + 5), fill=INK, width=1)
    y += 20
    for label, v in (("Subtotal", sub), ("VAT 20%", sub * 0.2), ("Total Due", sub * 1.2)):
        _text(d, (470, y), label, 22)
        _text(d, (690, y), f"{v:.2f}", 22)
        y += 36
    _text(d, (60, h - 140), "Payment terms: within 30 days. Bank transfer to the account below.", 20, MUTED)
    _text(d, (60, h - 110), "Sort code 00-00-00   Account 00000000   Ref INV-2024-0042", 20, MUTED)


def _bank_statement(d, w, h):
    _text(d, (60, 50), "Fictional Harbour Bank", 40)
    _text(d, (60, 105), "Account Statement", 28)
    _text(d, (60, 160), "Account Holder: Alex Sample", 22)
    _text(d, (60, 190), "Account Number: 0000 1234 5678", 22)
    _text(d, (60, 220), "Sort Code: 00-11-22", 22)
    _text(d, (w - 380, 160), "Statement Period:", 22)
    _text(d, (w - 380, 190), "01 Mar 2024 - 31 Mar 2024", 22)
    y = 280
    cols = (60, 210, 500, 610, 720)
    for x, c in zip(cols, ("Date", "Description", "Debit", "Credit", "Balance")):
        _text(d, (x, y), c, 22)
    d.line((60, y + 34, w - 60, y + 34), fill=INK, width=2)
    y += 48
    _text(d, (210, y), "Opening balance", 21)
    _text(d, (720, y), "1,250.00", 21)
    bal = 1250.00
    tx = [("02 Mar", "Card payment - Grocer", 54.20, 0), ("05 Mar", "Salary - Example Corp", 0, 2100.00),
          ("08 Mar", "Direct debit - Utility", 88.40, 0), ("12 Mar", "Transfer to savings", 300.00, 0),
          ("15 Mar", "Card payment - Cafe", 6.80, 0), ("21 Mar", "Refund - Online shop", 0, 25.99),
          ("27 Mar", "Standing order - Rent", 950.00, 0), ("30 Mar", "Interest", 0, 1.12)]
    for date, desc, dr, cr in tx:
        y += 36
        bal += cr - dr
        _text(d, (60, y), date, 21)
        _text(d, (210, y), desc, 21)
        if dr:
            _text(d, (500, y), f"{dr:.2f}", 21)
        if cr:
            _text(d, (610, y), f"{cr:.2f}", 21)
        _text(d, (720, y), f"{bal:,.2f}", 21)
    y += 50
    d.line((60, y - 8, w - 60, y - 8), fill=INK, width=1)
    _text(d, (210, y), "Closing balance", 22)
    _text(d, (720, y), f"{bal:,.2f}", 22)


def _letter(d, w, h):
    _text(d, (w - 330, 60), "7 Placeholder Lane", 20, MUTED)
    _text(d, (w - 330, 86), "Sampletown ST1 2AB", 20, MUTED)
    _text(d, (w - 330, 112), "3 June 2024", 20, MUTED)
    _text(d, (60, 200), "Dear Ms Example,", 24)
    paras = [
        "Thank you for your letter regarding the community garden project.",
        "We are pleased to confirm that your application has been received",
        "and will be reviewed by the committee at its next meeting.",
        "",
        "In the meantime, please do not hesitate to contact me if you have",
        "any questions about the process or the timetable for decisions.",
        "We look forward to working with you over the coming months.",
    ]
    y = 260
    for line in paras:
        _text(d, (60, y), line, 22)
        y += 36
    _text(d, (60, y + 40), "Yours sincerely,", 22)
    _text(d, (60, y + 120), "Jordan Placeholder", 22)
    _text(d, (60, y + 150), "Secretary, Sampletown Garden Society", 20, MUTED)


def _form(d, w, h):
    _text(d, (60, 50), "APPLICATION FORM", 40)
    _text(d, (60, 105), "Please complete all fields in BLOCK CAPITALS", 20, MUTED)
    y = 170
    for label in ("Full name", "Date of birth", "Address", "Postcode", "Telephone", "Email"):
        _text(d, (60, y), f"{label}:", 22)
        d.line((260, y + 26, w - 60, y + 26), fill=MUTED, width=1)
        y += 60
    y += 10
    _text(d, (60, y), "Have you applied before?", 22)
    for i, opt in enumerate(("Yes", "No")):
        x = 400 + i * 120
        d.rectangle((x, y + 2, x + 22, y + 24), outline=INK, width=2)
        _text(d, (x + 32, y), opt, 22)
    y += 70
    _text(d, (60, y), "Declaration: I confirm the information given is correct.", 20)
    y += 80
    _text(d, (60, y), "Signature:", 22)
    d.line((200, y + 26, 480, y + 26), fill=MUTED, width=1)
    _text(d, (520, y), "Date:", 22)
    d.line((600, y + 26, w - 60, y + 26), fill=MUTED, width=1)
    _text(d, (60, h - 90), "For office use only   Ref: ______   Checked by: ______", 18, MUTED)


def _id_card(d, w, h):
    d.rectangle((0, 0, w, 70), fill=(48, 86, 140))
    _text(d, (24, 16), "IDENTITY CARD - SPECIMEN", 32, (245, 245, 250))
    d.rectangle((24, 100, 214, 340), outline=INK, width=2, fill=(205, 210, 218))
    _text(d, (64, 205), "PHOTO", 24, MUTED)
    fields = [("Surname", "SAMPLE"), ("Given names", "ALEX JORDAN"), ("Date of birth", "01.01.1990"),
              ("Nationality", "UTOPIAN"), ("Document No", "X0000000"), ("Expiry", "31.12.2030")]
    y = 100
    for label, val in fields:
        _text(d, (250, y), label, 16, MUTED)
        _text(d, (250, y + 18), val, 22)
        y += 50
    _text(d, (24, h - 70), "IDUTO X0000000<<<<<<<<<<<<<<<<<", 24)
    _text(d, (24, h - 40), "SAMPLE<<ALEX<JORDAN<<<<<<<<<<<<", 24)


def _minimal(d, w, h):
    # A perfectly clear document with very little writing.
    _text(d, (60, 80), "NOTICE", 44)
    _text(d, (60, 160), "The office will be closed on Friday.", 24)


TEMPLATES = {
    "invoice": (_invoice, (850, 1100)),
    "bank_statement": (_bank_statement, (850, 1100)),
    "letter": (_letter, (850, 1100)),
    "form": (_form, (850, 1100)),
    "id_card": (_id_card, (856, 540)),
    "minimal": (_minimal, (850, 1100)),
}


def render_page(kind: str) -> Image.Image:
    fn, size = TEMPLATES[kind]
    page = Image.new("RGB", size, PAPER)
    fn(ImageDraw.Draw(page), *size)
    return page


# --------------------------------------------------------------------------
# "Photograph" the page: background, placement, rotation, sensor noise
# --------------------------------------------------------------------------

def background(size, rng, base=(105, 85, 70)) -> Image.Image:
    """Wood-like desk texture: horizontal streaks + gradient + noise."""
    w, h = size
    y = np.arange(h)[:, None]
    streaks = 12 * np.sin(y / 7.0 + rng.uniform(0, 6)) + 6 * np.sin(y / 23.0)
    grad = np.linspace(-15, 15, w)[None, :]
    noise = rng.normal(0, 6, (h, w))
    lum = streaks + grad + noise
    arr = np.stack([np.clip(c + lum, 0, 255) for c in base], axis=-1)
    return Image.fromarray(arr.astype(np.uint8))


def photograph(page: Image.Image, rng, canvas=(1200, 1600), scale=0.78,
               angle=0.0, offset=(0, 0), bg=None) -> Image.Image:
    cw, ch = canvas
    bgimg = bg if bg is not None else background(canvas, rng)
    s = scale * min(cw / page.width, ch / page.height)
    pg = page.resize((int(page.width * s), int(page.height * s)), Image.LANCZOS)
    mask = Image.new("L", pg.size, 255)
    if angle:
        pg = pg.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=(0, 0, 0))
        mask = mask.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=0)
    x = (cw - pg.width) // 2 + offset[0]
    y = (ch - pg.height) // 2 + offset[1]
    out = bgimg.copy()
    out.paste(pg, (x, y), mask)
    return add_noise(out, rng, sigma=2.5)


def add_noise(img: Image.Image, rng, sigma=2.5) -> Image.Image:
    arr = np.asarray(img).astype(np.float32)
    arr += rng.normal(0, sigma, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


# --------------------------------------------------------------------------
# Degradations
# --------------------------------------------------------------------------

def gaussian_blur(img, radius):
    return img.filter(ImageFilter.GaussianBlur(radius))


def motion_blur(img, length=25, angle_deg=0.0):
    import cv2
    k = np.zeros((length, length), np.float32)
    k[length // 2, :] = 1.0
    rot = cv2.getRotationMatrix2D((length / 2 - 0.5, length / 2 - 0.5), angle_deg, 1.0)
    k = cv2.warpAffine(k, rot, (length, length))
    k /= k.sum()
    return Image.fromarray(cv2.filter2D(np.asarray(img), -1, k))


def darken(img, rng, factor=0.22, sigma=4.0):
    """Underexposure: scale intensities down, then add the extra sensor noise
    that dim-light photos have."""
    arr = np.asarray(img).astype(np.float32) * factor
    arr += rng.normal(0, sigma, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def add_glare(img, center, radius, strength=1.0):
    """Specular highlight: a saturated core with a soft fall-off, added on top."""
    w, h = img.size
    yy, xx = np.mgrid[0:h, 0:w]
    dist = np.hypot(xx - center[0], yy - center[1]) / radius
    falloff = np.clip(1.4 - dist, 0, 1) ** 1.5 * 255 * strength
    arr = np.asarray(img).astype(np.float32) + falloff[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def low_resolution(img, long_side):
    s = long_side / max(img.size)
    return img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.BILINEAR)


# --------------------------------------------------------------------------
# Non-document scenes
# --------------------------------------------------------------------------

def landscape(rng, size=(1600, 1200)) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size)
    d = ImageDraw.Draw(img)
    for y in range(h):  # sky gradient
        t = y / h
        d.line((0, y, w, y), fill=(int(90 + 100 * t), int(150 + 70 * t), int(230 - 40 * t)))
    d.ellipse((w * 0.7, h * 0.1, w * 0.7 + 140, h * 0.1 + 140), fill=(255, 236, 160))
    for i, col in enumerate([(70, 100, 80), (50, 85, 60), (40, 70, 45)]):
        pts = [(0, h)]
        for x in range(0, w + 80, 80):
            pts.append((x, h * (0.45 + 0.12 * i) + 60 * math.sin(x / (150 + 40 * i) + i) + rng.uniform(-20, 20)))
        pts.append((w, h))
        d.polygon(pts, fill=col)
    return add_noise(gaussian_blur(img, 1.0), rng, 4)


def still_life(rng, size=(1400, 1400)) -> Image.Image:
    """Colourful objects on a table: lots of edges, no page, no text."""
    w, h = size
    img = background(size, rng, base=(150, 120, 95))
    d = ImageDraw.Draw(img)
    for _ in range(9):
        cx, cy = rng.uniform(150, w - 150), rng.uniform(150, h - 150)
        r = rng.uniform(60, 170)
        col = tuple(int(c) for c in rng.integers(30, 230, 3))
        if rng.random() < 0.5:
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)
        else:
            d.regular_polygon((cx, cy, r), int(rng.integers(3, 7)), rotation=float(rng.uniform(0, 90)), fill=col)
    return add_noise(gaussian_blur(img, 1.2), rng, 4)
