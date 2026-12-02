"""
Article Book builder -- B2 readings with a glossary and exercises.

An editorial reader built from the first N article exports (default 20),
using only each article's B2 version, for Impulse Learning Center. It names
no exam, so it serves IELTS and Multilevel students alike. Each article takes
five pages:

    opener   the article's photograph in high-contrast black and white, set in
             one of five magazine layouts -- a colour band across the photo, a
             giant serif initial, a rotated title on a vertical strip, a circle
             split between photo and colour, or a photo grid with a title block
    reading  the text in a serif column opened by a giant initial, a solid
             pull-quote block, its key terms underlined, and a numbered
             glossary of those terms in a panel tinted with its accent
    exercises three worksheet pages in the style of the centre's Writing
             Task 2 handouts: (1) translate eight Uzbek sentences, each with
             its Russian in brackets, into English, (2) rebuild the same ideas from shuffled chunks, with an
             English-Uzbek vocabulary table, (3) develop three essay ideas,
             ending on the Writing Task 2 question

Colour: dodgerblue (#1E90FF) leads on every page; each article also carries
one secondary accent (coral, saffron or mint, cycled) for its outline number,
pull quote and small shapes, so every spread has its own identity. Photographs
are black and white so that the colour belongs to the design. All shapes are
drawn here as SVG/CSS; nothing is fetched at build time.

If gen_article_images.py has produced an illustration for an article, it is
used in place of the photograph.

The exercises live in article_exercises.json.

Output:
    Impulse_Article_Book.pdf
"""
import glob
import html as htmlmod
import json
import math
import os
import random
import re
import subprocess
import sys
from urllib.parse import unquote, urlparse

import pymupdf
import segno
from PIL import Image, ImageOps

import build_cefr_book as L

ROOT = L.ROOT_DIR
ART_DIR = os.path.join(ROOT, "article")
MEDIA = os.path.join(ROOT, "media")
ILLUS_DIR = os.path.join(MEDIA, "article-illustrations")
BUILD = os.path.join(ROOT, "_build_articles")
MONO = os.path.join(BUILD, "mono")

EXERCISES_FILE = os.path.join(ROOT, "article_exercises.json")
TOOLKIT_FILE = os.path.join(ROOT, "essay_toolkit.json")
TELEGRAM = "cefr_impulse"
TELEGRAM_URL = f"https://t.me/{TELEGRAM}"

BOOK_TITLE = "Impulse Learning Center"
OUT_NAME = "Impulse_Article_Book.pdf"
LEVEL = "B2"
LEVEL_NAME = "Upper-Intermediate"
DEFAULT_COUNT = 20

W, H = 595.32, 841.92                    # A4 in pt
M = 42.0                                 # outer margin

BLUE = "#1E90FF"                         # lead colour, on every page
INK = "#0E1116"
BODY = "#22262E"
GREY = "#6A707B"
GREY_SOFT = "#9AA0AA"
HAIR = "#DADDE2"
PAPER = "#F5F0E7"                        # warm paper for panels
HAIR_PAPER = "#E2D9CA"

# Each article also carries one secondary accent, cycled, with the text colour
# that reads on it. Dodgerblue stays the lead; the accent gives each spread
# its own identity.
ACCENTS = [("#FF5B3A", "#FFFFFF"),        # coral
           ("#FFC233", "#0E1116"),        # saffron
           ("#16B98F", "#FFFFFF")]        # mint


def accent(n):
    return ACCENTS[(n - 1) % len(ACCENTS)]


def tint(hex_color, amount):
    """Mix a colour with white: amount 0 is white, 1 is the colour itself."""
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    return "#%02X%02X%02X" % tuple(round(255 + (c - 255) * amount) for c in rgb)


def glossary_colours(n):
    """The glossary panel takes a soft tint of its article's accent, with a
    slightly deeper tint for the rules between entries."""
    ac = accent(n)[0]
    return tint(ac, 0.13), tint(ac, 0.34)


FONT_DISPLAY = "C:/Windows/Fonts/bahnschrift.ttf"
FONT_SERIF = "C:/Windows/Fonts/georgia.ttf"
FONT_SERIF_I = "C:/Windows/Fonts/georgiai.ttf"
FONT_SERIF_B = "C:/Windows/Fonts/georgiab.ttf"
FONT_SERIF_BI = "C:/Windows/Fonts/georgiaz.ttf"

esc = L.esc
furl = L.furl


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def load_articles(count):
    out = []
    for fn in sorted(glob.glob(os.path.join(ART_DIR, "*.json")))[:count]:
        with open(fn, encoding="utf-8") as f:
            out.append(json.load(f))
    return out


def plain(raw):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", htmlmod.unescape(raw or ""))).strip()


def title_of(art):
    return plain(art["mock_data"].get("title") or art.get("title"))


def passage(art):
    md = art["mock_data"]
    return md.get(f"passage{LEVEL}") or md.get("passage") or ""


def vocab(art):
    return art["mock_data"].get(f"vocabulary{LEVEL}") or {}


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", text) if s.strip()]


def source_image(art, number):
    illus = os.path.join(ILLUS_DIR, f"article-{number:02d}.png")
    if os.path.exists(illus):
        return illus
    url = art["mock_data"].get("imageUrl")
    if not url:
        return ""
    path = os.path.join(MEDIA, unquote(urlparse(url).path).lstrip("/"))
    return path if os.path.exists(path) else ""


# --------------------------------------------------------------------------- #
# Black and white
# --------------------------------------------------------------------------- #
def mono(src, number):
    """High-contrast black and white, cached by source mtime."""
    if not src:
        return ""
    os.makedirs(MONO, exist_ok=True)
    dest = os.path.join(MONO, f"article-{number:02d}.jpg")
    if os.path.exists(dest) and os.path.getmtime(dest) >= os.path.getmtime(src):
        return furl(dest)
    img = ImageOps.autocontrast(Image.open(src).convert("L"), cutoff=1.2)
    # gentle S-curve: deeper blacks, cleaner whites
    curve = [round(255 * (0.5 - 0.5 * math.cos(math.pi * (i / 255) ** 0.96))) for i in range(256)]
    img = img.point(curve)
    if img.width > 1800:
        img = img.resize((1800, round(img.height * 1800 / img.width)), Image.LANCZOS)
    img.save(dest, quality=90, optimize=True)
    return furl(dest)


# --------------------------------------------------------------------------- #
# Small drawing helpers
# --------------------------------------------------------------------------- #
def dots(x, y, cols, rows, gap, r, fill, opacity=1.0):
    return "".join(
        f'<circle cx="{x + c * gap:.1f}" cy="{y + rr * gap:.1f}" r="{r}" fill="{fill}" '
        f'opacity="{opacity}"/>' for rr in range(rows) for c in range(cols))


def svg(content, cls="art"):
    return f'<svg class="{cls}" viewBox="0 0 {W} {H}" width="{W}pt" height="{H}pt">{content}</svg>'


def img_box(src, x, y, w, h, extra="", pos="50% 50%"):
    """Absolutely positioned photo, cropped to fill its box."""
    if not src:
        return f'<div class="ph" style="left:{x}pt;top:{y}pt;width:{w}pt;height:{h}pt;background:{INK}{extra}"></div>'
    return (f'<div class="ph" style="left:{x}pt;top:{y}pt;width:{w}pt;height:{h}pt{extra}">'
            f'<img src="{src}" style="object-position:{pos}"></div>')


def detail(src, x, y, w, h, zoom=2.2, fx=62, fy=40):
    """A zoomed-in crop of the same photograph -- a 'detail' tile."""
    if not src:
        return ""
    return (f'<div class="ph" style="left:{x}pt;top:{y}pt;width:{w}pt;height:{h}pt">'
            f'<img src="{src}" style="object-position:{fx}% {fy}%;transform:scale({zoom});'
            f'transform-origin:{fx}% {fy}%"></div>')


def qr(x, y, size, url=TELEGRAM_URL, dark=INK, light="#FFFFFF", quiet=4):
    """The QR code as vector squares inside a light tile, `size` pt wide.
    Vector rather than an image so it prints sharp at any size."""
    q = segno.make(url, error="m")
    rows = [list(r) for r in q.matrix]
    n = len(rows) + 2 * quiet
    u = size / n
    cells = "".join(
        f"M{x + (c + quiet) * u:.3f},{y + (r + quiet) * u:.3f}h{u:.3f}v{u:.3f}h-{u:.3f}z"
        for r, row in enumerate(rows) for c, v in enumerate(row) if v)
    return (f'<rect x="{x}" y="{y}" width="{size}" height="{size}" fill="{light}"/>'
            f'<path d="{cells}" fill="{dark}" shape-rendering="crispEdges"/>')


def block(x, y, w, h, color):
    return f'<div class="blk" style="left:{x}pt;top:{y}pt;width:{w}pt;height:{h}pt;background:{color}"></div>'


def title_html(title, accent_last=True):
    words = esc(title.upper()).split(" ")
    if accent_last and len(words) > 1:
        words[-1] = f'<span class="acc">{words[-1]}</span>'
    return " ".join(words)


def title_size(title, roomy=52, tight=34):
    n = len(title)
    if n <= 13:
        return roomy
    if n <= 18:
        return roomy - 6
    if n <= 24:
        return roomy - 12
    return tight


# --------------------------------------------------------------------------- #
# Text helpers
# --------------------------------------------------------------------------- #
def rich_paragraphs(raw):
    s = raw or ""
    s = re.sub(r"(?i)<\s*(strong|b)\s*>", "@@B@@", s)
    s = re.sub(r"(?i)<\s*/\s*(strong|b)\s*>", "@@/B@@", s)
    s = re.sub(r"(?i)<\s*(em|i)\s*>", "@@I@@", s)
    s = re.sub(r"(?i)<\s*/\s*(em|i)\s*>", "@@/I@@", s)
    s = re.sub(r"(?i)</p>\s*<p[^>]*>", "\n", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = htmlmod.unescape(re.sub(r"<[^>]+>", "", s))
    out = []
    for chunk in re.split(r"\n+", s):
        t = re.sub(r"[ \t]+", " ", chunk).strip()
        if t:
            t = re.sub(r"\s+([.,;:!?])", r"\1", t)        # 'packaging .' -> 'packaging.'
            out.append(esc(t).replace("@@B@@", '<span class="term">').replace("@@/B@@", "</span>")
                       .replace("@@I@@", "<i>").replace("@@/I@@", "</i>"))
    return out


def initial(p):
    """Split off the first letter for the giant initial."""
    m = re.search(r"[A-Za-z]", re.sub(r"<[^>]+>", lambda x: "\0" * len(x.group()), p))
    if not m:
        return "", p
    i = m.start()
    return p[i], p[:i] + p[i + 1:]


def standfirst(art, limit=230):
    s = sentences(re.sub(r"\s+([.,;:!?])", r"\1", plain(passage(art))))
    text = s[0] if s else ""
    if len(text) < 100 and len(s) > 1:
        text += " " + s[1]
    return text if len(text) <= limit else text[:limit - 3].rsplit(" ", 1)[0] + "…"


def pull_quote(art):
    """A sentence from later in the article. The quote block sits beside the
    second paragraph, so quoting the opening paragraphs would repeat text the
    reader can see right next to it."""
    paras = [re.sub(r"\s+([.,;:!?])", r"\1", plain(p)) for p in rich_paragraphs(passage(art))]
    later = [x for p in paras[3:] for x in sentences(p)] or \
            [x for p in paras[2:] for x in sentences(p)]
    pool = later or sentences(" ".join(paras))
    good = [x for x in pool if 60 <= len(x) <= 140] or [x for x in pool if 50 <= len(x) <= 170]
    return good[0] if good else ""


def load_exercises(arts):
    """Exercises and essay per article, from article_exercises.json. Each
    entry names its article, so a reordered export cannot pick up another
    article's exercises."""
    with open(EXERCISES_FILE, encoding="utf-8") as f:
        data = json.load(f)
    out = {}
    for n, art in enumerate(arts, 1):
        q = data["articles"].get(str(n))
        if not q:
            raise RuntimeError(f"article_exercises.json has no entry for article {n}")
        if q["title"].strip().lower() != title_of(art).lower():
            raise RuntimeError(f"article {n} is '{title_of(art)}' but its exercises are "
                               f"for '{q['title']}'")
        out[n] = q
    return out, data.get("essay_words", 250)


def load_toolkit():
    with open(TOOLKIT_FILE, encoding="utf-8") as f:
        return json.load(f)


# Each essay type has its own colour and text colour, used for its badge on
# the writing pages and its pages in the toolkit.
TYPE_COLOURS = {
    "opinion": (BLUE, "#FFFFFF"),
    "discussion": ("#FF5B3A", "#FFFFFF"),
    "problem_solution": ("#16B98F", "#FFFFFF"),
    "positive_negative": ("#FFC233", "#0E1116"),
    "adv_disadv": ("#0E1116", "#FFFFFF"),
}

# Point / Explain / Example / Result and the other sentence roles in the
# annotated samples: a colour for the tag and a light tint behind the text.
ROLE_NAMES = {"T": "Topic", "P": "Point", "E": "Explain", "X": "Example", "R": "Result", "O": "Opinion"}
ROLE_COLOURS = {"P": BLUE, "E": "#FFC233", "X": "#16B98F", "R": "#FF5B3A", "T": "#9AA0AA", "O": "#0E1116"}


def credit_line(art):
    c = art["mock_data"].get("imageCredit") or {}
    bits = [b for b in (c.get("creator"), c.get("via"), c.get("license")) if b]
    return ("Photo · " + " · ".join(bits)) if bits else ""


def ordered_glossary(art):
    """Glossary in the order its terms appear in the text; unseen terms last."""
    text = plain(passage(art)).lower()
    items = list(vocab(art).items())

    def pos(kv):
        i = text.find(kv[0].lower())
        return (i if i >= 0 else 10 ** 6, kv[0].lower())
    return sorted(items, key=pos)


# --------------------------------------------------------------------------- #
# Shared page furniture
# --------------------------------------------------------------------------- #
def folio(page_no, label=BOOK_TITLE):
    return (f'<div class="folio"><span><i class="sq"></i>{esc(label)}</span>'
            f'<span class="pn">{page_no:02d}</span></div>')


def kicker(number, light=False, short=False):
    cls = "kicker light" if light else "kicker"
    tail = LEVEL if short else f"{LEVEL} {LEVEL_NAME}"
    sq = "" if light else f' style="background:{accent(number)[0]}"'
    return f'<div class="{cls}"><i class="sq"{sq}></i>Article {number:02d} · {tail}</div>'


def bignum(number, x, y, size=210, anchor="end", stroke=BLUE):
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" class="bignum" '
            f'style="font-size:{size}px;stroke:{stroke}">{number:02d}</text>')


# --------------------------------------------------------------------------- #
# Opener layouts
# --------------------------------------------------------------------------- #
def opener_band(art, n, img):
    t = title_of(art)
    ac, _ = accent(n)
    return (img_box(img, 0, 0, W, 560)
            + svg(dots(W - 150, 34, 9, 6, 13, 1.7, ac, 1)
                  + bignum(n, W - 30, H - 62, stroke=ac))
            + f'<div class="band" style="bottom:{H - 560}pt">{kicker(n, light=True)}'
              f'<h1 class="t-white" style="font-size:{title_size(t, 50, 36)}pt">{esc(t.upper())}</h1></div>'
            + block(430, 560 - 28, 28, 28, ac)
            + f'<p class="standfirst" style="left:{M}pt;top:590pt;width:330pt">{esc(standfirst(art))}</p>')


def opener_initial(art, n, img):
    t = title_of(art)
    ac, _ = accent(n)
    letter = esc(t[:1].upper())
    return (svg(f'<text x="6" y="548" class="giant">{letter}</text>'
                + f'<rect x="272" y="80" width="281" height="402" fill="none" stroke="{ac}" stroke-width="2"/>'
                + dots(M, 520, 14, 2, 13, 1.6, ac, 1))
            + img_box(img, 258, 66, 281, 402)
            + f'<div class="tblock" style="top:576pt">{kicker(n)}'
              f'<h1 style="font-size:{title_size(t)}pt">{title_html(t)}</h1>'
              f'<p class="sf">{esc(standfirst(art))}</p></div>')


def opener_vertical(art, n, img):
    t = title_of(art)
    ac, _ = accent(n)
    size = min(64, 700 / max(1, len(t) * 0.5))
    return (f'<div class="strip"></div>'
            + img_box(img, 132, 0, W - 132, 548)
            + block(132, 500, 48, 48, ac)
            + f'<div class="vtitle" style="font-size:{size:.1f}pt;line-height:{size:.1f}pt;'
              f'left:{(132 - size) / 2 + size * 0.06:.1f}pt;top:{H - 52}pt">{esc(t.upper())}</div>'
            + svg(bignum(n, W - 30, H - 62, 180, stroke=ac))
            + f'<div class="tblock" style="left:162pt;top:584pt;width:276pt">{kicker(n)}'
              f'<p class="sf">{esc(standfirst(art))}</p></div>')


def opener_circle(art, n, img):
    t = title_of(art)
    ac, _ = accent(n)
    cx, cy, r = 396, 316, 236
    left_half = f"M{cx},{cy - r} A{r},{r} 0 0 0 {cx},{cy + r} Z"
    right_half = f"M{cx},{cy - r} A{r},{r} 0 0 1 {cx},{cy + r} Z"
    photo = ""
    if img:
        photo = (f'<clipPath id="lh{n}"><path d="{left_half}"/></clipPath>'
                 f'<image href="{img}" x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" '
                 f'preserveAspectRatio="xMidYMid slice" clip-path="url(#lh{n})"/>')
    return (svg(f'<circle cx="{cx}" cy="{cy}" r="{r + 22}" fill="none" stroke="{ac}" '
                f'stroke-width="1.2" stroke-dasharray="2 5"/>'
                + photo
                + f'<path d="{right_half}" fill="{BLUE}"/>'
                + f'<circle cx="{cx - r + 46}" cy="{cy + r - 40}" r="22" fill="{ac}"/>'
                + bignum(n, 30, 196, 170, anchor="start", stroke=ac)
                + dots(cx + 70, cy - 60, 6, 9, 13, 1.6, "#fff", 0.9))
            + f'<div class="tblock" style="top:584pt">{kicker(n)}'
              f'<h1 style="font-size:{title_size(t)}pt">{title_html(t)}</h1>'
              f'<p class="sf">{esc(standfirst(art))}</p></div>')


def opener_grid(art, n, img):
    t = title_of(art)
    ac, _ = accent(n)
    size = 26 if len(t) <= 20 else 21
    return (img_box(img, M, M, 330, 430)
            + block(M, M + 430 - 34, 34, 34, ac)
            + f'<div class="tbox" style="left:384pt;top:{M}pt;width:169.3pt;height:252pt">'
              f'{kicker(n, light=True, short=True)}<h1 class="t-white" style="font-size:{size}pt">{esc(t.upper())}</h1>'
              f'<i class="rule"></i></div>'
            + detail(img, 384, 306, 169.3, 166)
            + svg(bignum(n, W - 30, H - 62, 200, stroke=ac) + dots(M, 492, 14, 1, 13, 1.6, ac, 1))
            + f'<p class="standfirst big" style="left:{M}pt;top:516pt;width:360pt">{esc(standfirst(art, 210))}</p>')


OPENERS = [opener_band, opener_initial, opener_vertical, opener_circle, opener_grid]


def opener_page(art, n, page_no):
    img = mono(source_image(art, n), n)
    layout = OPENERS[(n - 1) % len(OPENERS)]
    body = layout(art, n, img)
    credit = credit_line(art)
    # the vertical layout's blue strip runs under the folio, so start it past the strip
    cls = "sheet strip-left" if layout is opener_vertical else "sheet"
    return (f'<section class="{cls}">{body}'
            + (f'<div class="credit">{esc(credit)}</div>' if credit else "")
            + folio(page_no)
            + "</section>")


# --------------------------------------------------------------------------- #
# Reading page
# --------------------------------------------------------------------------- #
def reading_page(art, n, page_no, fit):
    img = mono(source_image(art, n), n)
    ac, on = accent(n)
    paras = rich_paragraphs(passage(art))
    cap = ""
    if paras:
        cap, paras[0] = initial(paras[0])
    quote = pull_quote(art)
    body = f'<span class="cap">{esc(cap)}</span>' if cap else ""
    for i, p in enumerate(paras):
        if i == 1 and quote:
            body += (f'<blockquote class="pq" style="background:{ac};color:{on}">'
                     f'<span class="qm">“</span>{esc(quote)}</blockquote>')
        body += f"<p>{p}</p>"

    items = ordered_glossary(art)
    rows = "".join(
        f'<div class="g"><span class="gn">{i:02d}</span><div><div class="gw">{esc(w)}</div>'
        f'<div class="gd">{esc((v or {}).get("definition"))}</div></div></div>'
        for i, (w, v) in enumerate(items, 1))

    panel, rule = glossary_colours(n)
    k_main = fit.get(f"main-{n}", {}).get("k", 1)
    k_gl = fit.get(f"gloss-{n}", {}).get("k", 1)
    room = fit.get(f"gloss-{n}", {}).get("left", 0)
    crop = ""
    if img and room >= 96:
        h = min(room - 14, 230)
        crop = (f'<div class="gcrop" style="height:{h:.0f}pt">'
                f'<img src="{img}"><i class="gsq" style="background:{ac}"></i></div>')

    return f"""
<section class="sheet">
  {svg(f'<rect x="{W - 22}" y="0" width="22" height="118" fill="{ac}"/>'
       + f'<rect x="{W - 22}" y="118" width="22" height="40" fill="{BLUE}"/>')}
  <header class="rhead"><i class="sq"></i><span class="rn">{n:02d}</span>
    <span class="rt">{esc(title_of(art))}</span><span class="rl">{LEVEL} · {LEVEL_NAME}</span></header>
  <article class="main" data-fit="main-{n}" style="--k:{k_main}">{body}</article>
  <aside class="gloss" data-fit="gloss-{n}" style="--k:{k_gl};background:{panel};--rule:{rule}">
    <div class="ghead">Glossary</div><i class="gbar" style="background:{ac}"></i>
    <div class="glist">{rows}</div>{crop}
  </aside>
  {folio(page_no)}
</section>"""


# --------------------------------------------------------------------------- #
# Exercise pages
# --------------------------------------------------------------------------- #
RUBRIC = ("Give reasons for your answer and include relevant examples from your own "
          "knowledge or experience.")


def shuffled(chunks, seed):
    """The chunks of a sentence in a fixed shuffled order that is never the
    correct one. Seeded, so every build prints the same order."""
    parts = [c.strip() for c in chunks.split(" / ")]
    order = parts[:]
    rng = random.Random(seed)
    while order == parts:
        rng.shuffle(order)
    return order


def write_lines(count):
    return '<i class="wl"></i>' * count


def ex_head(num, name, task, ac):
    label = f'<span class="ex-n" style="color:{ac}">Exercise {num}</span>' if num != "" else ""
    return (f'<div class="ex-h"><i class="bar" style="background:{ac}"></i>{label}'
            f'<span class="ex-t">{esc(name)}</span></div>'
            f'<p class="ex-task"><b>Task:</b> {esc(task)}</p>')


def ex_page(art, n, page_no, label, key, inner, fit):
    """One exercise page: the reading page's header and edge bars around a
    text box that the fit pass shrinks only if it has to."""
    ac, _ = accent(n)
    k = fit.get(key, {}).get("k", 1)
    return f"""
<section class="sheet">
  {svg(f'<rect x="{W - 22}" y="0" width="22" height="118" fill="{ac}"/>'
       + f'<rect x="{W - 22}" y="118" width="22" height="40" fill="{BLUE}"/>')}
  <header class="rhead"><i class="sq"></i><span class="rn">{n:02d}</span>
    <span class="rt">{esc(title_of(art))}</span><span class="rl">{label}</span></header>
  <article class="ws" data-fit="{key}" style="--k:{k}">{inner}</article>
  {folio(page_no)}
</section>"""


def translation_page(art, n, page_no, ex, fit):
    ac, _ = accent(n)
    rows = "".join(
        f'<div class="it"><span class="no" style="color:{ac}">{i}</span><div class="it-b">'
        f'<p class="uz">{esc(uz)} <span class="ru">({esc(ru)})</span></p>{write_lines(2)}</div></div>'
        for i, (uz, _, ru) in enumerate(ex["sentences"], 1))
    inner = ex_head(1, "Translation", "Translate the sentences into English. Try to use "
                    "appropriate vocabulary and linking words.", ac) + rows
    return ex_page(art, n, page_no, "Language practice", f"tr-{n}", inner, fit)


def shuffle_page(art, n, page_no, ex, fit):
    ac, _ = accent(n)
    rows = ""
    for i, (_, en, _) in enumerate(ex["sentences"], 1):
        mix = '<span class="sl">/</span>'.join(esc(c) for c in shuffled(en, f"{n}-{i}"))
        rows += (f'<div class="it"><span class="no" style="color:{ac}">{i}</span><div class="it-b">'
                 f'<p class="mix">{mix}</p>{write_lines(1)}</div></div>')
    panel, rule = glossary_colours(n)
    vocab_rows = "".join(f'<div class="v-row"><span class="v-en">{esc(en)}</span>'
                         f'<span class="v-uz">{esc(uz)}</span></div>' for en, uz in ex["vocabulary"])
    inner = (ex_head(2, "Shuffled sentences", "Put the words in the correct order to make "
                     "grammatically correct sentences.", ac) + rows
             + f'<div class="vocab" style="background:{panel};--rule:{rule}">'
               f'<div class="v-h">Useful vocabulary<i class="gbar" style="background:{ac}"></i></div>'
               f'<div class="v-row v-cols"><span class="v-en">English</span>'
               f'<span class="v-uz">O‘zbekcha</span></div>{vocab_rows}</div>')
    return ex_page(art, n, page_no, "Language practice", f"sh-{n}", inner, fit)


def type_badge(kind, tk, page_of_type):
    bg, fg = TYPE_COLOURS[kind]
    return (f'<span class="tbadge" style="background:{bg};color:{fg}">{esc(tk["types"][kind]["name"])}'
            f'</span><span class="tref">Template · p. {page_of_type[kind]}</span>')


def question_box(ex, tk, page_of_type, essay_words, extra=""):
    return (f'<div class="wt2"><div class="e-label">Writing Task 2<span>· at least '
            f'{essay_words} words</span>{type_badge(ex["essay_type"], tk, page_of_type)}</div>'
            f'<p>{esc(ex["essay"])}</p>{extra}</div>')


def practice_page(art, n, page_no, ex, tk, page_of_type, essay_words, fit):
    """Exercise 3 (paraphrase the question, then answer it in one sentence)
    and Exercise 4 (a linker gap-fill on the article's topic)."""
    ac, _ = accent(n)
    p = ex["paraphrase"]
    hints = "".join(f'<div class="ph-row"><span class="ph-q">{esc(q)}</span>'
                    f'<span class="ph-arrow">→</span><span class="ph-s">{esc(s)}</span></div>'
                    for q, s in p["hints"])
    kind = ex["essay_type"]
    starter = {"opinion": "I completely / partly agree that … because …",
               "discussion": "While …, I believe that … because …",
               "problem_solution": "The main problems are … , but they can be solved by …",
               "positive_negative": "Although …, I believe this is largely a positive / negative development because …",
               "adv_disadv": "This has clear advantages, such as …, but also drawbacks, such as …"}[kind]
    lk = ex["linkers"]
    box = sorted(lk["answers"] + lk["distractors"], key=str.lower)
    chips = "".join(f'<span class="chip lk">{esc(w)}</span>' for w in box)
    gap = lambda m: (f'<span class="gap"><b style="color:{ac}">{m.group(1)}</b></span>')
    text = re.sub(r"\{(\d)\}", gap, esc(lk["text"]))
    inner = (ex_head(3, "Paraphrase the question", "Begin your introduction by saying the question "
                     "again in your own words. The phrases on the right can replace the words on the left.", ac)
             + f'<div class="pq-q"><span class="pq-l">The question</span>{esc(ex["essay"])}</div>'
             + f'<div class="ph-tab">{hints}</div>'
             + f'<p class="sub-l">a) Your paraphrase</p>{write_lines(3)}'
             + f'<p class="sub-l">b) Your thesis — answer the question in one sentence '
               f'<span class="starter">{esc(starter)}</span></p>{write_lines(2)}'
             + '<div class="ex-gap"></div>'
             + ex_head(4, "Linking words", "Complete the paragraph with linkers from the box. "
                       "Two of them do not fit any gap.", ac)
             + f'<div class="lk-box">{chips}</div><p class="lk-text">{text}</p>')
    return ex_page(art, n, page_no, "Writing skills", f"pr-{n}", inner, fit)


def plan_page(art, n, page_no, ex, fit):
    """Exercise 5: turn each essay idea into a Point → Explain → Example →
    Result paragraph plan, the formula on the toolkit's second page."""
    ac, _ = accent(n)
    ideas = ""
    for j, idea in enumerate(ex["ideas"], 1):
        chips = "".join(f'<span class="chip">{esc(t.strip())}</span>'
                        for t in idea["language"].split(";"))
        steps = "".join(
            f'<div class="pe-row"><span class="pe-tag" style="background:{ROLE_COLOURS[r]};'
            f'color:{"#0E1116" if r == "E" else "#fff"}">{ROLE_NAMES[r]}</span>'
            f'<span class="pe-hint">{esc(h)}</span><i class="pe-line"></i></div>'
            for r, h in (("E", idea["explain"]), ("X", "Think about: " + idea["think"]),
                         ("R", "So what? What happens because of this?")))
        ideas += (f'<div class="idea"><div class="id-h"><span class="id-n" style="color:{ac}">'
                  f'Idea {j}</span><span class="id-t">{esc(idea["title"])}</span></div>'
                  f'<div class="pe-row pe-point"><span class="pe-tag" style="background:{BLUE}">Point</span>'
                  f'<span class="pe-given">{esc(idea["main"])}</span></div>'
                  f'{steps}<div class="id-l"><span class="try-l">Useful language</span>{chips}</div></div>')
    inner = (ex_head(5, "Plan your paragraphs", "Each idea gives you a point. Build it into a paragraph: "
                     "explain it, prove it with an example, and say what it leads to. Choose your two "
                     "strongest ideas for the essay.", ac) + ideas)
    return ex_page(art, n, page_no, "Writing Task 2 · Plan", f"pl-{n}", inner, fit)


def fill_frame(text):
    """Template text with [slots] turned into gaps to write in."""
    def blank(m):
        hint = m.group(1)
        w = max(74, min(250, 40 + 4.6 * len(hint)))
        return f'<span class="blank" style="min-width:{w:.0f}pt"><i>{esc(hint)}</i></span>'
    return re.sub(r"\[([^\]]+)\]", blank, esc(text).replace("&#x27;", "'"))


def stage_for(n, tk):
    for i, s in enumerate(tk["stages"], 1):
        if s["from"] <= n <= s["to"]:
            return i, s
    return len(tk["stages"]), tk["stages"][-1]


def writing_page(art, n, page_no, ex, tk, page_of_type, essay_words, fit):
    """The essay itself, with as much help as this point in the book allows:
    the full template for the first five articles, frames and a paragraph
    builder for the next five, a plan for the next, then nothing."""
    ac, _ = accent(n)
    kind = ex["essay_type"]
    frame = tk["types"][kind]["frame"]
    num, stage = stage_for(n, tk)
    if num == 1:
        body = "".join(f'<div class="fr"><span class="fr-l">{esc(name)}</span>'
                       f'<p class="fr-t">{fill_frame(text)}</p></div>' for name, text in frame)
    elif num == 2:
        def peer_box(label):
            rows = "".join(f'<div class="pe-row"><span class="pe-tag" style="background:{ROLE_COLOURS[r]};'
                           f'color:{"#0E1116" if r == "E" else "#fff"}">{ROLE_NAMES[r]}</span>'
                           f'<i class="pe-line"></i></div>' for r in "PEXR")
            return f'<div class="fr"><span class="fr-l">{label}</span>{rows}</div>'
        body = (f'<div class="fr"><span class="fr-l">{esc(frame[0][0])}</span>'
                f'<p class="fr-t">{fill_frame(frame[0][1])}</p></div>'
                + peer_box("Body 1") + peer_box("Body 2")
                + f'<div class="fr"><span class="fr-l">{esc(frame[3][0])}</span>'
                  f'<p class="fr-t">{fill_frame(frame[3][1])}</p></div>')
    elif num == 3:
        plan = tk["types"][kind]["plan"]
        body = ('<div class="plan-tab">' + "".join(
            f'<div class="pt-row"><span class="pt-l">{esc(a)}</span><span class="pt-h">{esc(b)}</span>'
            f'<i class="pt-line"></i></div>' for a, b in plan) + '</div>'
            + '<div class="lines">' + write_lines(34) + '</div>')
    else:
        body = '<div class="lines">' + write_lines(40) + '</div>'
    if num <= 2:     # room left under the template: write the finished essay out
        body += '<p class="sub-l">Your finished essay</p><div class="lines">' + write_lines(30) + '</div>'
    checks = "".join(f'<div class="ck"><i class="ck-box"></i>{esc(c)}</div>' for c in tk["checklist"])
    inner = (question_box(ex, tk, page_of_type, essay_words)
             + f'<div class="stage"><span class="st-n" style="color:{ac}">Stage {num} of 4</span>'
               f'<span class="st-t">{esc(stage["name"])}</span>'
               f'<span class="st-h">{esc(stage["how"])}</span></div>'
             + body
             + f'<div class="checks"><div class="ck-h">Check your essay</div>{checks}</div>')
    return ex_page(art, n, page_no, "Writing Task 2", f"wr-{n}", inner, fit)


# --------------------------------------------------------------------------- #
# Essay toolkit
# --------------------------------------------------------------------------- #
LINKER_STARTS = ["On the other hand", "On the one hand", "This is because", "For example", "For instance",
                 "As a result", "In conclusion", "In my opinion", "In addition", "Furthermore", "Moreover",
                 "Therefore", "Consequently", "However", "Firstly", "Secondly", "Another", "Admittedly",
                 "Overall", "Although", "While", "If", "One reason is that", "One major advantage",
                 "The main reason", "The main drawback", "One of the main problems"]


def bold_linker(sentence):
    for w in LINKER_STARTS:
        if sentence.startswith(w):
            return f"<b>{esc(w)}</b>{esc(sentence[len(w):])}"
    return esc(sentence)


def tk_page(page_no, label, key, inner, colour, fit, cls=""):
    k = fit.get(key, {}).get("k", 1)
    return f"""
<section class="sheet {cls}">
  {svg(f'<rect x="{W - 22}" y="0" width="22" height="158" fill="{colour}"/>')}
  <header class="rhead"><i class="sq" style="background:{colour}"></i>
    <span class="rt">Essay toolkit</span><span class="rl">{esc(label)}</span></header>
  <article class="ws" data-fit="{key}" style="--k:{k}">{inner}</article>
  {folio(page_no)}
</section>"""


def type_chip(kind, tk):
    bg, fg = TYPE_COLOURS[kind]
    return f'<span class="tbadge" style="background:{bg};color:{fg}">{esc(tk["types"][kind]["name"])}</span>'


def toolkit_intro(tk, exercises, page_of_type, page_no, fit):
    rows = "".join(
        f'<div class="wt-row">{type_chip(k, tk)}'
        f'<div class="wt-c">{"<br>".join(esc(c) for c in tk["types"][k]["cue"])}</div>'
        f'<div class="wt-d">{esc(tk["types"][k]["task"])}</div>'
        f'<span class="wt-p">p. {page_of_type[k]}</span></div>' for k in tk["order"])
    quiz = "".join(
        f'<div class="qz"><span class="no" style="color:{BLUE}">{i}</span>'
        f'<p class="qz-q">{esc(exercises[a]["essay"])}</p><span class="qz-a">Type: </span></div>'
        for i, a in enumerate(tk["quiz_articles"], 1) if a in exercises)
    inner = (f'<div class="tk-hero"><div class="tk-word">ESSAY<br><span class="acc">TOOL–KIT</span></div>'
             f'<p class="tk-intro">Writing Task 2 has five common question types. Each one has its own plan. '
             f'Learn to recognise the type first: then you know how to organise your answer before you '
             f'write a word. Every essay in this book is labelled with its type and the page of its template.</p></div>'
             + ex_head("", "Which essay is it?", "Look for these words in the question.", BLUE)
             + f'<div class="wt-tab">{rows}</div>'
             + '<div class="ex-gap"></div>'
             + ex_head("", "Quick check", "Which type is each question? Answers are in the answer key.", BLUE)
             + quiz)
    return tk_page(page_no, "Question types", "tk-intro", inner, BLUE, fit)


def toolkit_peer(tk, page_no, fit):
    pe = tk["peer"]
    roles = ["P", "E", "X", "R"]
    steps = "".join(
        f'<div class="pr-step" style="--c:{ROLE_COLOURS[r]}"><span class="pr-l">{i}. {esc(name)}</span>'
        f'<p>{esc(text)}</p></div>' for i, (r, (name, text)) in enumerate(zip(roles, pe["steps"]), 1))
    plan = "".join(f'<div class="qp"><span class="qp-l">{esc(a)}</span><span class="qp-t">{esc(b)}</span></div>'
                   for a, b in pe["plan"])
    mistakes = "".join(f'<div class="mk"><span class="mk-l">{esc(a)}</span><span class="mk-t">{esc(b)}</span></div>'
                       for a, b in pe["mistakes"])
    inner = (f'<div class="pr-hero"><div class="pr-word">P<i>→</i>E<i>→</i>E<i>→</i>R</div>'
             f'<p class="tk-intro">Point · Explain · Example · Result. Every body paragraph follows this '
             f'formula. {esc(pe["why"])}</p></div>'
             + f'<div class="pr-steps">{steps}</div>'
             + ex_head("", "The four-paragraph plan", "Every essay type uses this shape.", BLUE)
             + f'<div class="qp-row">{plan}</div>'
             + '<div class="ex-gap"></div>'
             + ex_head("", "Five mistakes that cost marks", "Check your essay for these before you finish.", "#FF5B3A")
             + mistakes)
    return tk_page(page_no, "Paragraph formula", "tk-peer", inner, BLUE, fit)


def toolkit_phrases(tk, page_no, fit):
    groups = "".join(
        f'<div class="pg"><div class="pg-h">{esc(title)}</div>'
        + "".join(f'<div class="pg-r"><b>{esc(p)}</b><span>{esc(e)}</span></div>' for p, e in rows)
        + '</div>' for title, rows in tk["phrases"])
    inner = (ex_head("", "Phrases & linkers", "Linking words carry a quarter of your Task 2 score "
                     "(coherence and cohesion). Use a range of them.", BLUE)
             + f'<div class="pg-grid">{groups}</div>')
    return tk_page(page_no, "Phrases & linkers", "tk-phr", inner, BLUE, fit)


def show_slots(text):
    return re.sub(r"\[([^\]]+)\]", lambda m: f'<span class="slot">{esc(m.group(1))}</span>', esc(text))


def toolkit_type(kind, tk, page_no, fit):
    t = tk["types"][kind]
    bg, fg = TYPE_COLOURS[kind]
    cues = "".join(f'<span class="cue">“{esc(c)}”</span>' for c in t["cue"])
    plan = "".join(f'<div class="tp-b"><span class="tp-n" style="background:{bg};color:{fg}">{i}</span>'
                   f'<span class="tp-l">{esc(a)}</span><span class="tp-t">{esc(b)}</span></div>'
                   for i, (a, b) in enumerate(t["plan"], 1))
    frame = "".join(f'<div class="fr"><span class="fr-l">{esc(a)}</span><p class="fr-t">{show_slots(b)}</p></div>'
                    for a, b in t["frame"])
    lang = "".join(f'<span class="chip">{esc(l)}</span>' for l in t["language"])
    inner = (f'<div class="ty-hero" style="background:{bg};color:{fg}"><span class="ty-k">Essay type</span>'
             f'<div class="ty-n">{esc(t["name"])}</div><div class="ty-cues">{cues}</div>'
             f'<p class="ty-task">{esc(t["task"])}</p></div>'
             + f'<div class="pq-q"><span class="pq-l">Example question</span>{esc(t["question"])}</div>'
             + f'<div class="tp-row">{plan}</div>'
             + ex_head("", "Template", "Learn this frame. The words in colour are what you write.", bg)
             + frame
             + f'<div class="id-l tl"><span class="try-l">Useful language</span>{lang}</div>'
             + f'<p class="ty-note"><b>Tip.</b> {esc(t["note"])}</p>')
    return tk_page(page_no, t["name"], f"tk-{kind}", inner, bg, fit)


def toolkit_sample(kind, tk, page_no, fit):
    t = tk["types"][kind]
    s = t["sample"]
    bg, _ = TYPE_COLOURS[kind]
    legend = "".join(f'<span class="lg" style="--c:{ROLE_COLOURS[r]}"><i></i>{ROLE_NAMES[r]}</span>'
                     for r in ("T", "P", "E", "X", "R", "O"))

    def body(par):
        return "".join(
            f'<span class="sn" style="--c:{ROLE_COLOURS[r]};--t:{tint(ROLE_COLOURS[r], 0.16)}">'
            f'<sup>{r}</sup>{bold_linker(text)}</span> ' for r, text in par)
    parts = [("Introduction", esc(s["intro"]))] + \
            [(f"Body {i}", body(p)) for i, p in enumerate(s["body"], 1)] + \
            [("Conclusion", esc(s["conclusion"]))]
    essay = "".join(f'<div class="sm"><span class="fr-l">{a}</span><p class="sm-t">{b}</p></div>'
                    for a, b in parts)
    words = len(" ".join([s["intro"], s["conclusion"]] + [x for p in s["body"] for _, x in p]).split())
    inner = (ex_head("", f"Model essay · {t['name']}", "Read how each body paragraph is built. "
                     "Linking words are in bold.", bg)
             + f'<div class="pq-q"><span class="pq-l">Question</span>{esc(s["question"])}</div>'
             + f'<div class="legend">{legend}<span class="wc">{words} words</span></div>'
             + essay)
    return tk_page(page_no, f"{t['name']} · model", f"tk-s-{kind}", inner, bg, fit)


TOOLKIT_PAGES = 3 + 2 * 5     # intro, formula, phrases, then template + model per type


def toolkit_pages(tk, exercises, page_of_type, start, fit):
    out = (toolkit_intro(tk, exercises, page_of_type, start, fit)
           + toolkit_peer(tk, start + 1, fit) + toolkit_phrases(tk, start + 2, fit))
    for kind in tk["order"]:
        p = page_of_type[kind]
        out += toolkit_type(kind, tk, p, fit) + toolkit_sample(kind, tk, p + 1, fit)
    return out


# --------------------------------------------------------------------------- #
# Answer key
# --------------------------------------------------------------------------- #
def sentence_case(chunks):
    s = " ".join(c.strip() for c in chunks.split(" / "))
    s = s[0].upper() + s[1:]
    return s if s[-1] in ".!?" else s + "."


def key_block(art, n, ex, tk):
    tr = "".join(f"<li>{esc(t)}</li>" for t in ex["key_translation"])
    sh = "".join(f"<li>{esc(sentence_case(en))}</li>" for _, en, _ in ex["sentences"])
    lk = ex["linkers"]
    gaps = " · ".join(f"<b>{i}</b> {esc(a)}" for i, a in enumerate(lk["answers"], 1))
    return (f'<div class="kb"><div class="kb-h"><span class="kb-n" style="color:{accent(n)[0]}">{n:02d}</span>'
            f'<span class="kb-t">{esc(title_of(art))}</span>{type_chip(ex["essay_type"], tk)}</div>'
            f'<p class="kb-l">Exercise 1 · Translation (model answers)</p><ol>{tr}</ol>'
            f'<p class="kb-l">Exercise 2 · Shuffled sentences</p><ol>{sh}</ol>'
            f'<p class="kb-l">Exercise 3 · Paraphrase and thesis</p>'
            f'<p class="kb-p">{esc(ex["paraphrase"]["model"])}</p>'
            f'<p class="kb-p"><i>Thesis:</i> {esc(ex["paraphrase"]["thesis"])}</p>'
            f'<p class="kb-l">Exercise 4 · Linking words</p>'
            f'<p class="kb-p">{gaps}<br><span class="kb-x">Not used: {esc(", ".join(lk["distractors"]))}</span></p></div>')


def key_pages(arts, exercises, tk, start, fit):
    out = []
    quiz = " · ".join(f'<b>{i}</b> {esc(tk["types"][exercises[a]["essay_type"]]["name"])}'
                      for i, a in enumerate(tk["quiz_articles"], 1) if a in exercises)
    for pi, i in enumerate(range(0, len(arts), 2)):
        cols = ""
        for j in (i, i + 1):
            if j < len(arts):
                cols += (f'<article class="kcol" data-fit="key-{j + 1}" style="--k:{fit.get(f"key-{j + 1}", {}).get("k", 1)}">'
                         f'{key_block(arts[j], j + 1, exercises[j + 1], tk)}</article>')
        head = (f'<div class="k-hero"><div class="k-word">ANSWER <span class="acc">KEY</span></div>'
                f'<p class="k-quiz"><span class="kb-l">Toolkit quick check</span>{quiz}</p></div>'
                if pi == 0 else "")
        cls = "kwrap first" if pi == 0 else "kwrap"
        out.append(f"""
<section class="sheet">
  {svg(f'<rect x="{W - 22}" y="0" width="22" height="158" fill="{BLUE}"/>')}
  <header class="rhead"><i class="sq"></i>
    <span class="rt">Answer key</span><span class="rl">Articles {i + 1}–{min(i + 2, len(arts))}</span></header>
  <div class="{cls}">{head}<div class="kcols">{cols}</div></div>
  {folio(start + pi)}
</section>""")
    return "".join(out)


# --------------------------------------------------------------------------- #
# Back cover
# --------------------------------------------------------------------------- #
def back_page(arts):
    coral, saffron, mint = ACCENTS[0][0], ACCENTS[1][0], ACCENTS[2][0]
    qx, qy, qs = M, 548, 150
    shapes = (f'<circle cx="{W - 30}" cy="118" r="150" fill="{saffron}"/>'
              + f'<circle cx="{W - 30}" cy="118" r="176" fill="none" stroke="#fff" '
                f'stroke-width="1" stroke-dasharray="2 5"/>'
              + dots(M, 64, 10, 3, 13, 1.7, "#fff", 0.9)
              + f'<rect x="{W - 140}" y="{H - 168}" width="98" height="98" fill="{coral}"/>'
              + f'<rect x="{W - 140}" y="{H - 168}" width="98" height="98" fill="none" '
                f'stroke="#fff" stroke-width="1" transform="translate(12,12)"/>'
              + f'<rect x="{M}" y="{qy - 30}" width="64" height="5" fill="{mint}"/>'
              + f'<rect x="{qx - 8}" y="{qy - 8}" width="{qs + 16}" height="{qs + 16}" fill="#fff"/>'
              + qr(qx, qy, qs))
    return f"""
<section class="sheet back">
  {svg(shapes)}
  <div class="bk-kicker"><i class="sq" style="background:#fff"></i>{BOOK_TITLE}</div>
  <div class="bk-word">KEEP<br>READ–<br>ING.</div>
  <p class="bk-about">{len(arts)} articles, an essay toolkit and a full answer key.
    More readings, mock tests and exam tips every week on our Telegram channel.</p>
  <div class="bk-tg" style="left:{qx + qs + 28}pt;top:{qy + 14}pt">
    <div class="bk-tg-l">Join us on Telegram</div>
    <div class="bk-tg-h">@{TELEGRAM}</div>
    <div class="bk-tg-u">t.me/{TELEGRAM} · scan the code</div></div>
  <div class="bk-foot"><span>{BOOK_TITLE}</span><span>{LEVEL} · {LEVEL_NAME}</span></div>
</section>"""


# --------------------------------------------------------------------------- #
# Cover and contents
# --------------------------------------------------------------------------- #
def cover_page(arts):
    imgs = [mono(source_image(a, i + 1), i + 1) for i, a in enumerate(arts)]
    gx, gy, gw, gh, gap = M, 432, (W - 2 * M - 12) / 3, 168, 6
    tiles = ""
    photos = iter(imgs)
    for k in range(6):
        col, row = k % 3, k // 3
        x, y = gx + col * (gw + gap), gy + row * (gh + gap)
        if k == 4:
            tiles += (f'<div class="cv-block" style="left:{x:.1f}pt;top:{y:.1f}pt;width:{gw:.1f}pt;'
                      f'height:{gh}pt"><span class="cbn">{len(arts)}</span>'
                      f'<span class="cbt">{LEVEL} readings<br>+ essay course</span></div>')
        else:
            tiles += img_box(next(photos, ""), round(x, 1), round(y, 1), round(gw, 1), gh)
    coral, saffron, mint = ACCENTS[0][0], ACCENTS[1][0], ACCENTS[2][0]
    shapes = (f'<rect x="0" y="0" width="{W}" height="10" fill="{BLUE}"/>'
              + dots(W - 170, 64, 10, 4, 13, 1.7, coral, 1)
              + f'<circle cx="{W - 96}" cy="338" r="44" fill="{saffron}"/>'
              + f'<circle cx="{W - 96}" cy="338" r="62" fill="none" stroke="{INK}" stroke-width="0.8"/>'
              + f'<rect x="{W - M - 96}" y="124" width="96" height="96" fill="#fff" stroke="{INK}" stroke-width="0.8"/>'
              + qr(W - M - 92, 128, 88)
              + f'<rect x="{gx}" y="{gy - 16}" width="64" height="5" fill="{mint}"/>'
              + f'<rect x="{gx + 2 * (gw + gap) + gw - 26:.1f}" y="{gy + gh + gap + gh - 26}" '
                f'width="26" height="26" fill="{coral}"/>')
    return f"""
<section class="sheet">
  {svg(shapes)}
  <div class="cv-kicker"><i class="sq" style="background:{coral}"></i>{BOOK_TITLE} · {LEVEL} {LEVEL_NAME}</div>
  <div class="cv-word">ARTI–<br><span class="acc">CLES</span></div>
  <div class="cv-qr" style="left:{W - M - 96}pt;top:226pt;width:96pt">Telegram<br><b>@{TELEGRAM}</b></div>
  {tiles}
  <div class="cv-foot"><span>{len(arts)} readings · essay toolkit · answer key</span>
    <span>{LEVEL} · {LEVEL_NAME}</span></div>
</section>"""


def contents_page(arts, page_map, key_start):
    img = mono(source_image(arts[0], 1), 1) if arts else ""
    cx, cy, r = W, 214, 196
    left_half = f"M{cx},{cy - r} A{r},{r} 0 0 0 {cx},{cy + r} Z"
    photo = ""
    if img:
        photo = (f'<clipPath id="tocc"><path d="{left_half}"/></clipPath>'
                 f'<image href="{img}" x="{cx - r}" y="{cy - r}" width="{2 * r}" height="{2 * r}" '
                 f'preserveAspectRatio="xMidYMid slice" clip-path="url(#tocc)"/>')
    # Up to ten entries fit one column with a line of each article; beyond
    # that the list runs in two columns of title and page only.
    two_col = len(arts) > 10
    rows = ""
    for i, a in enumerate(arts):
        ex = "" if two_col else f'<div class="cte">{esc(standfirst(a, 104))}</div>'
        rows += (f'<div class="crow"><span class="cn" style="color:{accent(i + 1)[0]}">{i + 1:02d}</span>'
                 f'<div class="ct"><div class="ctt">{esc(title_of(a))}</div>{ex}</div>'
                 f'<span class="cp">{page_map[i]:02d}</span></div>')
    list_cls = "clist two" if two_col else "clist"
    coral, saffron = ACCENTS[0][0], ACCENTS[1][0]
    return f"""
<section class="sheet">
  {svg(f'<circle cx="{cx}" cy="{cy}" r="{r + 20}" fill="none" stroke="{BLUE}" stroke-width="0.9" stroke-dasharray="2 5"/>'
       + photo + f'<rect x="{W - 160}" y="{cy + r - 54}" width="54" height="54" fill="{coral}"/>'
       + f'<circle cx="{M + 290}" cy="236" r="16" fill="{saffron}"/>')}
  <div class="c-word">CONT–<br><span class="acc">ENTS</span></div>
  <div class="c-note">{len(arts)} articles at {LEVEL} · {LEVEL_NAME}.<br>
    Start with the essay toolkit. Each article then builds,<br>step by step, to a Writing Task 2 essay.</div>
  <div class="c-extra"><span class="cx"><b>Essay toolkit</b><i></i><span class="cp">{TOOLKIT_START:02d}</span></span>
    <span class="cx"><b>Answer key</b><i></i><span class="cp">{key_start}</span></span></div>
  <div class="{list_cls}">{rows}</div>
  {folio(2)}
</section>"""


# --------------------------------------------------------------------------- #
# CSS
# --------------------------------------------------------------------------- #
def K(v):
    return f"calc({v}pt * var(--k, 1))"


CSS = f"""
@font-face {{ font-family: 'Display'; src: url('file:///{FONT_DISPLAY}');
  font-weight: 300 700; font-stretch: 75% 100%; }}
@font-face {{ font-family: 'Serif'; src: url('file:///{FONT_SERIF}'); font-weight: 400; font-style: normal; }}
@font-face {{ font-family: 'Serif'; src: url('file:///{FONT_SERIF_I}'); font-weight: 400; font-style: italic; }}
@font-face {{ font-family: 'Serif'; src: url('file:///{FONT_SERIF_B}'); font-weight: 700; font-style: normal; }}
@font-face {{ font-family: 'Serif'; src: url('file:///{FONT_SERIF_BI}'); font-weight: 700; font-style: italic; }}

@page {{ size: A4 portrait; margin: 0; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #fff; }}
body {{ color: {INK}; -webkit-print-color-adjust: exact; print-color-adjust: exact;
  font-family: 'Serif', Georgia, serif; font-feature-settings: 'lnum'; }}
.sheet {{ position: relative; width: {W}pt; height: {H}pt; overflow: hidden; break-after: page; background: #fff; }}
.sheet:last-child {{ break-after: auto; }}
.art {{ position: absolute; left: 0; top: 0; overflow: visible; }}
.ph {{ position: absolute; overflow: hidden; background: #111; }}
.ph img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.blk {{ position: absolute; }}
.acc {{ color: {BLUE}; }}
i.sq {{ display: inline-block; width: 6pt; height: 6pt; background: {BLUE}; margin-right: 7pt;
  vertical-align: 0.5pt; }}

/* ---------- folio / kicker ---------- */
.folio {{ position: absolute; left: {M}pt; right: {M}pt; bottom: 24pt; display: flex;
  justify-content: space-between; align-items: baseline; font-family: 'Display'; font-size: 7.2pt;
  letter-spacing: 1.8pt; text-transform: uppercase; color: {GREY_SOFT}; }}
.folio i.sq {{ width: 5pt; height: 5pt; }}
.folio .pn {{ font-size: 9pt; color: {INK}; font-variation-settings: 'wght' 700; letter-spacing: 0.4pt; }}
.kicker {{ font-family: 'Display'; font-size: 8.2pt; letter-spacing: 2.4pt; text-transform: uppercase;
  color: {INK}; font-variation-settings: 'wght' 600; }}
.kicker.light {{ color: #fff; }}
.kicker.light i.sq {{ background: #fff; }}
.credit {{ position: absolute; left: {M}pt; bottom: 40pt; font-family: 'Display'; font-size: 6.2pt;
  letter-spacing: 0.5pt; color: {GREY_SOFT}; max-width: 300pt; }}
.strip-left .folio, .strip-left .credit {{ left: 162pt; }}

/* ---------- opener type ---------- */
h1 {{ margin: 10pt 0 0; font-family: 'Display'; font-weight: normal;
  font-variation-settings: 'wght' 700, 'wdth' 78; line-height: 0.94; letter-spacing: -0.4pt;
  color: {INK}; text-transform: uppercase; }}
h1.t-white {{ color: #fff; }}
.tblock {{ position: absolute; left: {M}pt; width: 420pt; }}
.sf, .standfirst {{ font-style: italic; font-size: 13.6pt; line-height: 20pt; color: #3A3F48; margin: 14pt 0 0; }}
.standfirst {{ position: absolute; margin: 0; }}
.standfirst.big {{ font-size: 17pt; line-height: 25pt; color: {INK}; }}
.bignum {{ font-family: 'Display'; font-variation-settings: 'wght' 700, 'wdth' 78; fill: none;
  stroke-width: 1.4; letter-spacing: -6px; }}
.giant {{ font-family: 'Serif'; font-weight: 700; font-size: 720px; fill: {BLUE}; }}

.band {{ position: absolute; left: 0; width: 430pt; background: {BLUE}; padding: 22pt 28pt 24pt {M}pt; }}
.band h1 {{ margin-top: 9pt; }}
.strip {{ position: absolute; left: 0; top: 0; width: 132pt; height: {H}pt; background: {BLUE}; }}
.vtitle {{ position: absolute; transform-origin: 0 0; transform: rotate(-90deg); white-space: nowrap;
  font-family: 'Display'; font-variation-settings: 'wght' 700, 'wdth' 76; color: #fff;
  letter-spacing: 0.6pt; }}
.tbox {{ position: absolute; background: {BLUE}; padding: 18pt 16pt; display: flex; flex-direction: column; }}
.tbox h1 {{ margin-top: auto; line-height: 0.98; }}
.tbox .rule {{ display: block; width: 32pt; height: 2.4pt; background: #fff; margin-top: 12pt; }}

/* ---------- reading page ---------- */
.rhead {{ position: absolute; left: {M}pt; right: 64pt; top: 38pt; display: flex; align-items: baseline;
  gap: 8pt; padding-bottom: 10pt; border-bottom: 0.7pt solid {INK};
  font-family: 'Display'; text-transform: uppercase; }}
.rhead i.sq {{ margin-right: 0; }}
.rhead .rn {{ color: {BLUE}; font-size: 11pt; font-variation-settings: 'wght' 700; }}
.rhead .rt {{ font-size: 8.4pt; letter-spacing: 2pt; color: {INK}; font-variation-settings: 'wght' 600; }}
.rhead .rl {{ margin-left: auto; font-size: 7.2pt; letter-spacing: 1.8pt; color: {GREY_SOFT}; }}

.main {{ position: absolute; left: {M}pt; top: 82pt; width: 318pt; height: 710pt; overflow: hidden;
  font-size: {K(10)}; line-height: {K(15.6)}; color: {BODY}; }}
.main p {{ margin: 0 0 {K(7)}; text-align: justify; hyphens: auto; }}
.main .term {{ color: {INK}; font-weight: 700; text-decoration: underline; text-decoration-color: {BLUE};
  text-decoration-thickness: 1.2pt; text-underline-offset: 2.2pt; }}
.cap {{ float: left; font-family: 'Serif'; font-weight: 700; color: {BLUE};
  font-size: {K(96)}; line-height: {K(74)}; margin: {K(6)} {K(8)} {K(-2)} {K(-2)}; }}
.pq {{ float: right; width: 146pt; margin: {K(4)} 0 {K(10)} {K(14)}; padding: {K(14)} {K(14)} {K(16)};
  font-style: italic; font-size: {K(12.6)}; line-height: {K(17.4)}; }}
.pq .qm {{ display: block; font-style: normal; font-weight: 700; font-size: {K(38)}; line-height: {K(22)};
  height: {K(20)}; }}

.gloss {{ position: absolute; left: 378pt; top: 82pt; width: 175.3pt; height: 710pt; overflow: hidden;
  display: flex; flex-direction: column; background: {PAPER}; padding: {K(16)} {K(12)} {K(12)}; }}
.ghead {{ font-family: 'Serif'; font-style: italic; font-weight: 700; font-size: {K(22)};
  line-height: {K(24)}; color: {INK}; }}
.gbar {{ display: block; width: 30pt; height: 3pt; margin: {K(9)} 0 {K(8)}; flex: none; }}
.glist {{ flex: none; }}
.g {{ display: flex; gap: {K(7)}; padding: {K(6.2)} 0; border-top: 0.6pt solid var(--rule, {HAIR_PAPER}); }}
.g:first-child {{ border-top: 0; padding-top: {K(2)}; }}
.gn {{ flex: none; width: {K(14)}; font-family: 'Display'; font-size: {K(7.4)}; line-height: {K(11.6)};
  color: {BLUE}; font-variation-settings: 'wght' 700; }}
.gw {{ font-family: 'Serif'; font-weight: 700; font-size: {K(9.2)}; line-height: {K(11.6)}; color: {INK}; }}
.gd {{ font-family: 'Display'; font-size: {K(7.9)}; line-height: {K(10.6)}; color: {GREY};
  font-variation-settings: 'wght' 350; margin-top: {K(1.6)}; }}
.gcrop {{ position: relative; margin-top: auto; overflow: hidden; flex: none; }}
.gcrop img {{ width: 100%; height: 100%; object-fit: cover; display: block; }}
.gcrop .gsq {{ position: absolute; left: 0; bottom: 0; width: 26pt; height: 26pt; }}

/* ---------- exercise pages ---------- */
.ws {{ position: absolute; left: {M}pt; top: 82pt; width: {W - 2 * M}pt; height: 710pt; overflow: hidden;
  display: flex; flex-direction: column; }}
.ex-h {{ display: flex; align-items: center; gap: 9pt; font-family: 'Display'; text-transform: uppercase;
  font-variation-settings: 'wght' 700; padding-bottom: {K(7)}; border-bottom: 0.7pt solid {INK}; }}
.ex-h .bar {{ display: inline-block; width: 22pt; height: 4pt; }}
.ex-n {{ font-size: {K(9)}; letter-spacing: 2pt; }}
.ex-t {{ font-size: {K(15)}; letter-spacing: 2.2pt; color: {INK}; }}
.ex-task {{ margin: {K(7)} 0 {K(4)}; font-style: italic; font-size: {K(9.6)}; line-height: {K(13.6)}; color: {GREY}; }}
.ex-task b {{ font-style: normal; color: {INK}; }}
.it {{ display: flex; gap: 12pt; padding-top: {K(8)}; }}
.no {{ flex: none; width: 14pt; font-family: 'Display'; font-size: {K(15)}; line-height: {K(15.4)};
  font-variation-settings: 'wght' 700, 'wdth' 80; }}
.it-b {{ flex: 1; min-width: 0; }}
.uz {{ margin: 0; font-size: {K(11.2)}; line-height: {K(15.4)}; color: {INK}; }}
.uz .ru {{ font-size: {K(10.2)}; color: {GREY}; }}
.mix {{ margin: 0; font-family: 'Display'; font-size: {K(10.6)}; line-height: {K(15.4)}; color: {INK};
  font-variation-settings: 'wght' 450; }}
.mix .sl {{ color: {BLUE}; margin: 0 {K(5)}; font-variation-settings: 'wght' 700; }}
.wl {{ display: block; height: {K(24)}; border-bottom: 0.7pt solid {HAIR}; }}
.vocab {{ margin-top: auto; padding: {K(12)} {K(16)} {K(10)}; }}
.v-h {{ font-family: 'Serif'; font-style: italic; font-weight: 700; font-size: {K(17)}; line-height: {K(20)};
  color: {INK}; }}
.v-h .gbar {{ margin: {K(6)} 0 {K(4)}; }}
.v-row {{ display: flex; gap: 14pt; padding: {K(3.6)} 0; border-top: 0.6pt solid var(--rule); }}
.v-row.v-cols {{ border-top: 0; font-family: 'Display'; font-size: {K(7)}; letter-spacing: 1.8pt;
  text-transform: uppercase; color: {GREY}; }}
.v-row.v-cols span {{ font: inherit; color: inherit; }}
.v-en {{ flex: none; width: 44%; font-family: 'Serif'; font-weight: 700; font-size: {K(9.8)};
  line-height: {K(12.6)}; color: {INK}; }}
.v-uz {{ flex: 1; font-family: 'Display'; font-size: {K(9.4)}; line-height: {K(12.6)}; color: {BODY};
  font-variation-settings: 'wght' 400; }}
.idea {{ padding-top: {K(10)}; }}
.id-h {{ display: flex; align-items: baseline; gap: 9pt; margin-bottom: {K(3)}; }}
.id-n {{ font-family: 'Display'; font-size: {K(8.6)}; letter-spacing: 1.8pt; text-transform: uppercase;
  font-variation-settings: 'wght' 700; }}
.id-t {{ font-family: 'Serif'; font-weight: 700; font-size: {K(12.4)}; line-height: {K(15)}; color: {INK}; }}
.id-p {{ margin: 0; font-size: {K(9.6)}; line-height: {K(13.4)}; color: {BODY}; }}
.id-p b {{ color: {INK}; }}
.id-l {{ display: flex; flex-wrap: wrap; gap: {K(3.4)} 5pt; align-items: center; margin-top: {K(4.4)}; }}
.try-l {{ font-family: 'Display'; font-size: {K(6.8)}; letter-spacing: 1.6pt; text-transform: uppercase;
  color: {GREY}; margin-right: 3pt; }}
.chip {{ font-family: 'Display'; font-size: {K(7.8)}; line-height: {K(10)}; color: {INK};
  border: 0.8pt solid {BLUE}; padding: {K(1.8)} 6pt {K(1.4)}; border-radius: 10pt;
  font-variation-settings: 'wght' 500; }}
.idea .wl {{ height: {K(21)}; }}
.wt2 {{ margin-top: auto; background: {BLUE}; color: #fff; padding: {K(13)} {K(18)} {K(12)}; }}
.e-label {{ font-family: 'Display'; font-size: {K(14)}; letter-spacing: 2.4pt; text-transform: uppercase;
  font-variation-settings: 'wght' 700; }}
.e-label span {{ font-size: {K(7.4)}; letter-spacing: 1.6pt; margin-left: 8pt; opacity: .85;
  font-variation-settings: 'wght' 500; }}
.wt2 p {{ margin: {K(6)} 0 0; font-style: italic; font-size: {K(11.4)}; line-height: {K(16)}; }}
.wt2 p.rub {{ font-style: normal; font-family: 'Display'; font-size: {K(8.2)}; line-height: {K(11.4)};
  opacity: .92; }}

/* ---------- writing skills page ---------- */
.pq-q {{ margin-top: {K(9)}; padding: {K(9)} {K(12)}; border-left: 3pt solid {BLUE}; background: #F3F8FF;
  font-style: italic; font-size: {K(10.6)}; line-height: {K(15)}; color: {INK}; }}
.pq-l {{ display: block; font-style: normal; font-family: 'Display'; font-size: {K(7)}; letter-spacing: 1.8pt;
  text-transform: uppercase; color: {GREY}; margin-bottom: {K(2)}; }}
.ph-tab {{ margin-top: {K(8)}; }}
.ph-row {{ display: flex; align-items: baseline; gap: 8pt; padding: {K(3.4)} 0; border-bottom: 0.6pt solid {HAIR}; }}
.ph-q {{ flex: 0 0 46%; font-size: {K(9.8)}; line-height: {K(13)}; color: {INK}; font-weight: 700; }}
.ph-arrow {{ flex: none; color: {BLUE}; font-family: 'Display'; font-variation-settings: 'wght' 700; }}
.ph-s {{ flex: 1; font-family: 'Display'; font-size: {K(9.4)}; line-height: {K(13)}; color: {BODY}; }}
.sub-l {{ margin: {K(9)} 0 0; font-family: 'Display'; font-size: {K(9.4)}; letter-spacing: 0.4pt; color: {INK};
  font-variation-settings: 'wght' 600; }}
.starter {{ display: block; margin-top: {K(2)}; font-family: 'Serif'; font-style: italic; color: {GREY};
  font-size: {K(9)}; letter-spacing: 0; font-variation-settings: normal; }}
.ex-gap {{ height: {K(14)}; flex: none; }}
.lk-box {{ display: flex; flex-wrap: wrap; gap: {K(4)} 6pt; padding: {K(9)} {K(11)}; margin-top: {K(6)};
  border: 1pt dashed {BLUE}; }}
.chip.lk {{ font-size: {K(9)}; padding: {K(2)} 8pt {K(1.6)}; }}
.lk-text {{ margin: {K(9)} 0 0; font-size: {K(10.6)}; line-height: {K(24)}; color: {INK}; text-align: justify; }}
.gap {{ display: inline-block; min-width: 82pt; border-bottom: 0.8pt solid {INK}; line-height: {K(14)};
  font-family: 'Display'; font-size: {K(7.4)}; vertical-align: baseline; }}

/* ---------- plan page ---------- */
.pe-row {{ display: flex; align-items: flex-end; gap: 7pt; margin-top: {K(5)}; }}
.pe-tag {{ flex: none; width: 50pt; text-align: center; color: #fff; font-family: 'Display';
  font-size: {K(7.2)}; letter-spacing: 1pt; text-transform: uppercase; padding: {K(2.4)} 0 {K(2)};
  font-variation-settings: 'wght' 700; }}
.pe-given {{ font-size: {K(10.4)}; line-height: {K(14)}; color: {INK}; font-weight: 700; }}
.pe-point {{ align-items: center; }}
.pe-hint {{ flex: 0 0 34%; font-family: 'Display'; font-size: {K(7.8)}; line-height: {K(10.2)}; color: {GREY}; }}
.pe-line {{ flex: 1; height: {K(19)}; border-bottom: 0.7pt solid {HAIR}; }}
.fr .pe-row {{ margin-top: {K(4)}; }}
.fr .pe-row .pe-line {{ height: {K(22)}; }}

/* ---------- writing page ---------- */
.ws > .wt2:first-child {{ margin-top: 0; }}
.wt2 .e-label {{ display: flex; align-items: center; flex-wrap: wrap; gap: 4pt 0; }}
.tbadge {{ display: inline-block; font-family: 'Display'; font-size: {K(7.6)}; letter-spacing: 1.2pt;
  text-transform: uppercase; padding: {K(2.2)} 7pt {K(1.8)}; font-variation-settings: 'wght' 700;
  margin-left: auto; }}
.wt2 .tbadge {{ outline: 1pt solid rgba(255,255,255,.75); }}
.tref {{ font-size: {K(7.4)}; letter-spacing: 1pt; margin-left: 8pt; opacity: .9; font-variation-settings: 'wght' 500; }}
.stage {{ display: flex; align-items: baseline; flex-wrap: wrap; gap: 2pt 9pt; margin: {K(10)} 0 {K(4)};
  padding-bottom: {K(5)}; border-bottom: 0.7pt solid {INK}; }}
.st-n {{ font-family: 'Display'; font-size: {K(8.4)}; letter-spacing: 1.8pt; text-transform: uppercase;
  font-variation-settings: 'wght' 700; }}
.st-t {{ font-family: 'Display'; font-size: {K(13)}; letter-spacing: 1.6pt; text-transform: uppercase;
  color: {INK}; font-variation-settings: 'wght' 700; }}
.st-h {{ flex-basis: 100%; font-style: italic; font-size: {K(9.2)}; line-height: {K(12.6)}; color: {GREY}; }}
.fr {{ margin-top: {K(7)}; }}
.fr-l {{ display: block; font-family: 'Display'; font-size: {K(7.2)}; letter-spacing: 1.8pt; text-transform: uppercase;
  color: {GREY}; font-variation-settings: 'wght' 600; }}
.fr-t {{ margin: {K(1)} 0 0; font-size: {K(10.4)}; line-height: {K(25)}; color: {INK}; }}
.blank {{ display: inline-block; border-bottom: 0.8pt solid {INK}; line-height: {K(12)}; vertical-align: baseline;
  margin: 0 2pt; }}
.blank i {{ font-family: 'Display'; font-style: normal; font-size: {K(6.6)}; color: {GREY_SOFT}; letter-spacing: 0.4pt; }}
.plan-tab {{ margin-top: {K(6)}; }}
.pt-row {{ display: flex; align-items: flex-end; gap: 8pt; padding-top: {K(3)}; }}
.pt-l {{ flex: none; width: 68pt; font-family: 'Display'; font-size: {K(8)}; letter-spacing: 1pt;
  text-transform: uppercase; color: {INK}; font-variation-settings: 'wght' 700; }}
.pt-h {{ flex: 0 0 34%; font-family: 'Display'; font-size: {K(7.6)}; line-height: {K(10)}; color: {GREY}; }}
.pt-line {{ flex: 1; height: {K(20)}; border-bottom: 0.7pt solid {HAIR}; }}
.lines {{ flex: 1; min-height: 0; overflow: hidden; margin-top: {K(4)}; }}
.checks {{ margin-top: auto; padding-top: {K(8)}; display: grid; grid-template-columns: 1fr 1fr; gap: {K(2.6)} 16pt; }}
.ck-h {{ grid-column: 1 / -1; font-family: 'Display'; font-size: {K(8.4)}; letter-spacing: 1.8pt; text-transform: uppercase;
  color: {INK}; font-variation-settings: 'wght' 700; border-top: 0.7pt solid {INK}; padding-top: {K(6)}; }}
.ck {{ display: flex; gap: 6pt; align-items: flex-start; font-family: 'Display'; font-size: {K(8)};
  line-height: {K(10.6)}; color: {BODY}; }}
.ck-box {{ flex: none; width: 8pt; height: 8pt; border: 0.9pt solid {BLUE}; margin-top: 1pt; }}

/* ---------- toolkit ---------- */
.tk-hero, .pr-hero {{ display: flex; gap: 18pt; align-items: flex-end; padding-bottom: {K(12)}; }}
.tk-word {{ flex: none; font-family: 'Display'; font-size: {K(60)}; line-height: {K(54)}; letter-spacing: -1.4pt;
  color: {INK}; font-variation-settings: 'wght' 700, 'wdth' 76; }}
.tk-intro {{ margin: 0; font-style: italic; font-size: {K(10.6)}; line-height: {K(15.4)}; color: {BODY}; }}
.wt-tab {{ margin-top: {K(4)}; }}
.wt-row {{ display: flex; align-items: baseline; gap: 10pt; padding: {K(6)} 0; border-bottom: 0.6pt solid {HAIR}; }}
.wt-row .tbadge {{ flex: none; width: 122pt; margin-left: 0; text-align: center; }}
.wt-c {{ flex: 0 0 34%; font-style: italic; font-size: {K(9.4)}; line-height: {K(12.6)}; color: {INK}; }}
.wt-d {{ flex: 1; font-family: 'Display'; font-size: {K(8.6)}; line-height: {K(11.6)}; color: {BODY}; }}
.wt-p {{ flex: none; font-family: 'Display'; font-size: {K(8.6)}; color: {BLUE}; font-variation-settings: 'wght' 700; }}
.qz {{ display: flex; gap: 10pt; align-items: baseline; padding: {K(4.4)} 0; border-bottom: 0.6pt solid {HAIR}; }}
.qz .no {{ font-size: {K(12)}; }}
.qz-q {{ flex: 1; margin: 0; font-size: {K(9.2)}; line-height: {K(12.6)}; color: {INK}; }}
.qz-a {{ flex: none; width: 110pt; font-family: 'Display'; font-size: {K(7.6)}; letter-spacing: 1pt;
  text-transform: uppercase; color: {GREY}; border-bottom: 0.7pt solid {INK}; padding-bottom: 1pt; }}
.pr-word {{ flex: none; font-family: 'Display'; font-size: {K(66)}; line-height: {K(60)}; color: {INK};
  font-variation-settings: 'wght' 700, 'wdth' 76; letter-spacing: -1pt; }}
.pr-word i {{ font-style: normal; color: {BLUE}; font-size: {K(40)}; margin: 0 2pt; }}
.pr-steps {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8pt; margin-bottom: {K(14)}; }}
.pr-step {{ border-top: 5pt solid var(--c); padding: {K(7)} {K(6)} 0; }}
.pr-l {{ font-family: 'Display'; font-size: {K(9)}; letter-spacing: 1.4pt; text-transform: uppercase;
  color: var(--c); font-variation-settings: 'wght' 700; }}
.pr-step p {{ margin: {K(4)} 0 0; font-size: {K(9.6)}; line-height: {K(13.4)}; color: {INK}; }}
.qp-row {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8pt; margin-top: {K(8)}; }}
.qp {{ background: #F3F8FF; padding: {K(8)}; border-left: 3pt solid {BLUE}; }}
.qp-l {{ display: block; font-family: 'Display'; font-size: {K(8.4)}; letter-spacing: 1pt; text-transform: uppercase;
  color: {INK}; font-variation-settings: 'wght' 700; }}
.qp-t {{ display: block; margin-top: {K(3)}; font-size: {K(9)}; line-height: {K(12.4)}; color: {BODY}; }}
.mk {{ display: flex; gap: 12pt; padding: {K(6)} 0; border-bottom: 0.6pt solid {HAIR}; align-items: baseline; }}
.mk-l {{ flex: none; width: 128pt; font-family: 'Display'; font-size: {K(9.4)}; color: #FF5B3A;
  font-variation-settings: 'wght' 700; }}
.mk-t {{ flex: 1; font-size: {K(9.6)}; line-height: {K(13.4)}; color: {BODY}; }}
.pg-grid {{ columns: 2; column-gap: 20pt; margin-top: {K(8)}; }}
.pg {{ break-inside: avoid; margin-bottom: {K(10)}; }}
.pg-h {{ font-family: 'Display'; font-size: {K(9.6)}; letter-spacing: 1.4pt; text-transform: uppercase;
  color: {BLUE}; font-variation-settings: 'wght' 700; border-bottom: 1.4pt solid {BLUE}; padding-bottom: {K(3)};
  margin-bottom: {K(2)}; }}
.pg-r {{ padding: {K(2.6)} 0; border-bottom: 0.5pt solid {HAIR}; }}
.pg-r b {{ display: block; font-size: {K(9.6)}; line-height: {K(12.4)}; color: {INK}; }}
.pg-r span {{ display: block; font-style: italic; font-size: {K(8.6)}; line-height: {K(11.6)}; color: {GREY}; }}
.ty-hero {{ padding: {K(14)} {K(16)}; }}
.ty-k {{ font-family: 'Display'; font-size: {K(8)}; letter-spacing: 2.4pt; text-transform: uppercase; opacity: .85; }}
.ty-n {{ font-family: 'Display'; font-size: {K(40)}; line-height: {K(42)}; font-variation-settings: 'wght' 700, 'wdth' 80;
  letter-spacing: -0.6pt; }}
.ty-cues {{ margin-top: {K(4)}; }}
.cue {{ display: inline-block; margin-right: 10pt; font-style: italic; font-size: {K(10.4)}; line-height: {K(14)}; }}
.ty-task {{ margin: {K(6)} 0 0; font-family: 'Display'; font-size: {K(9.6)}; line-height: {K(12.6)}; }}
.tp-row {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8pt; margin: {K(10)} 0 {K(10)}; }}
.tp-b {{ border-top: 0.7pt solid {INK}; padding-top: {K(6)}; }}
.tp-n {{ display: inline-block; width: 16pt; height: 16pt; line-height: 16pt; text-align: center; border-radius: 50%;
  font-family: 'Display'; font-size: {K(8.6)}; font-variation-settings: 'wght' 700; margin-right: 5pt; }}
.tp-l {{ font-family: 'Display'; font-size: {K(8.6)}; letter-spacing: 1pt; text-transform: uppercase; color: {INK};
  font-variation-settings: 'wght' 700; }}
.tp-t {{ display: block; margin-top: {K(4)}; font-size: {K(8.8)}; line-height: {K(12)}; color: {BODY}; }}
.slot {{ font-family: 'Display'; font-size: {K(9.2)}; color: {BLUE}; font-variation-settings: 'wght' 600;
  background: #EEF6FF; padding: 0 1pt; }}
.slot::before {{ content: '['; color: {GREY_SOFT}; }}
.slot::after {{ content: ']'; color: {GREY_SOFT}; }}
.id-l.tl {{ margin-top: {K(10)}; }}
.ty-note {{ margin: {K(9)} 0 0; font-size: {K(9.4)}; line-height: {K(13)}; color: {BODY}; padding: {K(7)} {K(10)};
  background: {PAPER}; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 4pt 12pt; margin: {K(9)} 0 {K(2)}; align-items: center;
  font-family: 'Display'; font-size: {K(7.6)}; letter-spacing: 1pt; text-transform: uppercase; color: {BODY}; }}
.lg i {{ display: inline-block; width: 9pt; height: 9pt; background: var(--c); margin-right: 4pt; vertical-align: -1pt; }}
.wc {{ margin-left: auto; color: {GREY}; }}
.sm {{ margin-top: {K(8)}; }}
.sm-t {{ margin: {K(2)} 0 0; font-size: {K(11)}; line-height: {K(19)}; color: {INK}; text-align: justify; }}
.sn {{ background: var(--t); box-decoration-break: clone; -webkit-box-decoration-break: clone; padding: 1pt 1pt; }}
.sn sup {{ font-family: 'Display'; font-size: {K(6.4)}; color: var(--c); font-variation-settings: 'wght' 700;
  margin-right: 2pt; }}

/* ---------- answer key ---------- */
.kwrap {{ position: absolute; left: {M}pt; top: 82pt; width: {W - 2 * M}pt; height: 710pt; display: flex;
  flex-direction: column; }}
.k-hero {{ padding-bottom: 10pt; margin-bottom: 8pt; border-bottom: 0.7pt solid {INK}; }}
.k-word {{ font-family: 'Display'; font-size: 44pt; line-height: 46pt; letter-spacing: -1pt; color: {INK};
  font-variation-settings: 'wght' 700, 'wdth' 76; }}
.k-quiz {{ margin: 6pt 0 0; font-family: 'Display'; font-size: 8.4pt; line-height: 12pt; color: {BODY}; }}
.k-quiz b {{ color: {BLUE}; }}
.kcols {{ flex: 1; min-height: 0; display: flex; gap: 20pt; }}
.kcol {{ flex: 1; min-width: 0; overflow: hidden; }}
.kb-h {{ display: flex; align-items: baseline; gap: 7pt; padding-bottom: {K(5)}; border-bottom: 1.4pt solid {INK}; }}
.kb-n {{ font-family: 'Display'; font-size: {K(18)}; font-variation-settings: 'wght' 700, 'wdth' 80; }}
.kb-t {{ flex: 1; font-family: 'Display'; font-size: {K(10.6)}; letter-spacing: 1pt; text-transform: uppercase;
  color: {INK}; font-variation-settings: 'wght' 700; }}
.kb-h .tbadge {{ margin-left: 0; font-size: {K(6.4)}; }}
.kb-l {{ display: block; margin: {K(7)} 0 {K(2)}; font-family: 'Display'; font-size: {K(7.4)}; letter-spacing: 1.4pt;
  text-transform: uppercase; color: {BLUE}; font-variation-settings: 'wght' 700; }}
.kcol ol {{ margin: 0; padding-left: 14pt; font-size: {K(8.4)}; line-height: {K(11.6)}; color: {BODY}; }}
.kcol li {{ margin-bottom: {K(1.4)}; }}
.kb-p {{ margin: 0 0 {K(3)}; font-size: {K(8.4)}; line-height: {K(11.6)}; color: {BODY}; }}
.kb-p b {{ color: {BLUE}; font-family: 'Display'; }}
.kb-x {{ color: {GREY}; font-style: italic; }}

/* ---------- contents extras ---------- */
.c-extra {{ position: absolute; left: {M}pt; top: 338pt; width: 300pt; display: flex; flex-direction: column; gap: 6pt; }}
.cx {{ display: flex; align-items: baseline; gap: 8pt; font-family: 'Display'; font-size: 10.4pt;
  text-transform: uppercase; letter-spacing: 0.6pt; color: {INK}; }}
.cx b {{ font-variation-settings: 'wght' 700; font-weight: normal; }}
.cx i {{ flex: 1; border-bottom: 0.8pt dotted {GREY_SOFT}; }}

/* ---------- back cover ---------- */
.sheet.back {{ background: {BLUE}; }}
.bk-kicker {{ position: absolute; left: {M}pt; top: 124pt; font-family: 'Display'; font-size: 8.6pt;
  letter-spacing: 2.6pt; text-transform: uppercase; color: #fff; font-variation-settings: 'wght' 600; }}
.bk-word {{ position: absolute; left: 36pt; top: 150pt; font-family: 'Display'; font-size: 104pt;
  line-height: 96pt; letter-spacing: -2.5pt; color: #fff; font-variation-settings: 'wght' 700, 'wdth' 76; }}
.bk-about {{ position: absolute; left: {M}pt; top: 452pt; width: 330pt; margin: 0; font-style: italic;
  font-size: 13pt; line-height: 19pt; color: #fff; }}
.bk-tg {{ position: absolute; color: #fff; font-family: 'Display'; }}
.bk-tg-l {{ font-size: 9pt; letter-spacing: 2.2pt; text-transform: uppercase; font-variation-settings: 'wght' 600; }}
.bk-tg-h {{ font-size: 30pt; line-height: 34pt; margin-top: 6pt; font-variation-settings: 'wght' 700, 'wdth' 82; }}
.bk-tg-u {{ font-size: 8.4pt; letter-spacing: 1pt; margin-top: 8pt; opacity: .9; }}
.bk-foot {{ position: absolute; left: {M}pt; right: {M}pt; bottom: 24pt; display: flex;
  justify-content: space-between; font-family: 'Display'; font-size: 7.2pt; letter-spacing: 1.8pt;
  text-transform: uppercase; color: #fff; border-top: 0.7pt solid rgba(255,255,255,.6); padding-top: 9pt; }}

/* ---------- cover ---------- */
.cv-qr {{ position: absolute; text-align: center; font-family: 'Display'; font-size: 7pt; line-height: 10pt;
  letter-spacing: 1.4pt; text-transform: uppercase; color: {GREY}; padding-top: 6pt; }}
.cv-qr b {{ color: {INK}; font-variation-settings: 'wght' 700; letter-spacing: 0.4pt; font-size: 8.6pt; }}
.cv-kicker {{ position: absolute; left: {M}pt; top: 54pt; font-family: 'Display'; font-size: 8.6pt;
  letter-spacing: 2.6pt; text-transform: uppercase; color: {INK}; font-variation-settings: 'wght' 600; }}
.cv-word {{ position: absolute; left: 36pt; top: 92pt; font-family: 'Display'; font-size: 162pt;
  line-height: 148pt; letter-spacing: -4pt; color: {INK}; font-variation-settings: 'wght' 700, 'wdth' 76; }}
.cv-block {{ position: absolute; background: {BLUE}; color: #fff; padding: 14pt; display: flex;
  flex-direction: column; justify-content: space-between; }}
.cbn {{ font-family: 'Display'; font-size: 64pt; line-height: 60pt; font-variation-settings: 'wght' 700, 'wdth' 78; }}
.cbt {{ font-family: 'Serif'; font-style: italic; font-size: 12pt; line-height: 16pt; }}
.cv-foot {{ position: absolute; left: {M}pt; right: {M}pt; top: 790pt; display: flex;
  justify-content: space-between; font-family: 'Display'; font-size: 7.4pt; letter-spacing: 1.6pt;
  text-transform: uppercase; color: {GREY}; border-top: 0.7pt solid {INK}; padding-top: 9pt; }}

/* ---------- contents ---------- */
.c-word {{ position: absolute; left: 36pt; top: 52pt; font-family: 'Display'; font-size: 104pt;
  line-height: 94pt; letter-spacing: -2.5pt; color: {INK}; font-variation-settings: 'wght' 700, 'wdth' 76; }}
.c-note {{ position: absolute; left: {M}pt; top: 262pt; width: 300pt; font-style: italic; font-size: 11pt;
  line-height: 16pt; color: {GREY}; }}
.clist {{ position: absolute; left: {M}pt; right: {M}pt; top: 434pt; }}
.crow {{ display: flex; align-items: baseline; gap: 14pt; padding: 6.6pt 0; border-top: 0.6pt solid {HAIR}; }}
.crow:first-child {{ border-top: 0.7pt solid {INK}; }}
.cn {{ flex: none; width: 26pt; font-family: 'Display'; font-size: 15pt; color: {BLUE};
  font-variation-settings: 'wght' 700, 'wdth' 80; }}
.ct {{ flex: 1; min-width: 0; display: flex; align-items: baseline; gap: 12pt; }}
.ctt {{ flex: none; font-family: 'Display'; font-size: 11pt; color: {INK}; text-transform: uppercase;
  letter-spacing: 0.6pt; font-variation-settings: 'wght' 600, 'wdth' 88; }}
.cte {{ flex: 1; min-width: 0; font-size: 7.8pt; color: {GREY}; font-style: italic;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.cp {{ flex: none; font-family: 'Display'; font-size: 9pt; color: {INK}; font-variation-settings: 'wght' 700; }}
.clist.two {{ top: 404pt; display: grid; grid-template-columns: 1fr 1fr; grid-auto-flow: column;
  grid-template-rows: repeat(10, auto); column-gap: 24pt; }}
.clist.two .crow {{ padding: 7.4pt 0; }}
.clist.two .crow:nth-child(11) {{ border-top: 0.7pt solid {INK}; }}
.clist.two .ctt {{ flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  font-size: 10.4pt; }}
"""

FIT_JS = """
<script>
(async function(){
  try { await document.fonts.ready; } catch(e) {}
  await Promise.all(Array.from(document.images).map(i => i.complete ? 1 :
    new Promise(r => { i.onload = i.onerror = r; })));
  const PT = 0.75;
  for (const el of document.querySelectorAll('[data-fit]')) {
    const over = () => el.scrollHeight > el.clientHeight + 0.5;
    let k = 1.0;
    el.style.setProperty('--k', k);
    while (over() && k > 0.72) { k = Math.round((k - 0.01) * 100) / 100; el.style.setProperty('--k', k); }
    el.setAttribute('data-k', k);
    el.setAttribute('data-ok', over() ? '0' : '1');
    const list = el.querySelector('.glist');
    if (list) {
      const pad = parseFloat(getComputedStyle(el).paddingBottom) || 0;
      const left = (el.getBoundingClientRect().bottom - pad - list.getBoundingClientRect().bottom) * PT;
      el.setAttribute('data-left', left.toFixed(1));
    }
  }
  document.body.setAttribute('data-done', '1');
})();
</script>
"""


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #
def wrap(body, script=False):
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f'<title>{BOOK_TITLE}</title><style>{CSS}</style></head>'
            f'<body>{body}{FIT_JS if script else ""}</body></html>')


# opener, reading, translation, shuffled sentences, writing skills, plan, essay
PAGES_PER_ARTICLE = 7
TOOLKIT_START = 3


def layout(arts, tk):
    """Every page number the book needs, worked out before anything renders."""
    first = TOOLKIT_START + TOOLKIT_PAGES
    pm = [first + PAGES_PER_ARTICLE * i for i in range(len(arts))]
    page_of_type = {k: TOOLKIT_START + 3 + 2 * i for i, k in enumerate(tk["order"])}
    key_start = first + PAGES_PER_ARTICLE * len(arts)
    key_count = (len(arts) + 1) // 2
    return pm, page_of_type, key_start, key_count


def book_body(arts, fit):
    tk = load_toolkit()
    pm, page_of_type, key_start, _ = layout(arts, tk)
    exercises, essay_words = load_exercises(arts)
    out = (cover_page(arts) + contents_page(arts, pm, key_start)
           + toolkit_pages(tk, exercises, page_of_type, TOOLKIT_START, fit))
    for i, a in enumerate(arts):
        n, p, ex = i + 1, pm[i], exercises[i + 1]
        out += (opener_page(a, n, p) + reading_page(a, n, p + 1, fit)
                + translation_page(a, n, p + 2, ex, fit) + shuffle_page(a, n, p + 3, ex, fit)
                + practice_page(a, n, p + 4, ex, tk, page_of_type, essay_words, fit)
                + plan_page(a, n, p + 5, ex, fit)
                + writing_page(a, n, p + 6, ex, tk, page_of_type, essay_words, fit))
    return out + key_pages(arts, exercises, tk, key_start, fit) + back_page(arts)


def measure(arts):
    """Shrink each text box only as far as it needs to fit, and measure the
    space left under each glossary for its photo detail."""
    path = os.path.join(BUILD, "fit_probe.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(wrap(book_body(arts, {}), script=True))
    dom_path = os.path.join(BUILD, "fit_probe_dom.html")
    if os.path.exists(dom_path):
        os.remove(dom_path)
    with open(dom_path, "wb") as out:
        subprocess.run([L.EDGE_EXE, *L.BASE_FLAGS, "--window-size=794,1123",
                        "--virtual-time-budget=60000", "--dump-dom", furl(path)],
                       stdout=out, stderr=subprocess.DEVNULL)
    L.wait_for_output(dom_path, timeout=600)
    dom = open(dom_path, encoding="utf-8", errors="replace").read()
    if 'data-done="1"' not in dom:
        raise RuntimeError("fit probe did not finish")
    fit, bad = {}, []
    for m in re.finditer(r'<(?:article|aside)([^>]*data-fit="([^"]+)"[^>]*)>', dom):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', m.group(1)))
        fit[m.group(2)] = {"k": float(attrs.get("data-k", 1)),
                           "left": float(attrs.get("data-left", 0) or 0)}
        if attrs.get("data-ok") != "1":
            bad.append(m.group(2))
    return fit, bad


def main():
    os.makedirs(BUILD, exist_ok=True)
    count = next((int(a) for a in sys.argv[1:] if a.isdigit()), DEFAULT_COUNT)
    arts = load_articles(count)
    print(f"Loaded {len(arts)} articles ({LEVEL})")
    for i, a in enumerate(arts):
        print(f"  {i + 1:02d} {title_of(a)}  ({len(plain(passage(a)).split())} words, "
              f"{len(vocab(a))} glossary terms)")

    print("Preparing black-and-white photographs...")
    for i, a in enumerate(arts):
        mono(source_image(a, i + 1), i + 1)

    print("Fitting text...")
    fit, bad = measure(arts)
    for key, v in sorted(fit.items()):
        note = f"scaled to {v['k']:.2f}" if v["k"] < 1 else "fits"
        extra = f", {v['left']:.0f}pt free" if key.startswith("gloss") else ""
        print(f"  {key}: {note}{extra}")
    if bad:
        print("  ! still overflowing:", ", ".join(bad))

    print("Rendering...")
    html = os.path.join(BUILD, "article_book.html")
    with open(html, "w", encoding="utf-8") as f:
        f.write(wrap(book_body(arts, fit)))
    raw = os.path.join(BUILD, "article_book.pdf")
    L.edge_pdf(html, raw)

    doc = pymupdf.open(raw)
    tk = load_toolkit()
    pm, page_of_type, key_start, _ = layout(arts, tk)
    toc = [[1, "Cover", 1], [1, "Contents", 2],
           [1, "Essay toolkit", TOOLKIT_START],
           [2, "Which essay is it?", TOOLKIT_START],
           [2, "Paragraph formula", TOOLKIT_START + 1],
           [2, "Phrases & linkers", TOOLKIT_START + 2]]
    for kind in tk["order"]:
        toc.append([2, tk["types"][kind]["name"], page_of_type[kind]])
    for i, a in enumerate(arts):
        toc.append([1, f"{i + 1:02d} {title_of(a)}", pm[i]])
        toc.append([2, "Exercises", pm[i] + 2])
        toc.append([2, "Writing skills", pm[i] + 4])
        toc.append([2, "Plan", pm[i] + 5])
        toc.append([2, "Writing Task 2", pm[i] + 6])
    toc.append([1, "Answer key", key_start])
    toc.append([1, "Back cover", doc.page_count])
    doc.set_toc(toc)
    doc.set_metadata({"title": f"Articles — {LEVEL} · {BOOK_TITLE}", "author": BOOK_TITLE,
                      "subject": f"{LEVEL} reading articles with glossary, exercises and "
                                 f"Writing Task 2 essays"})
    out = os.path.join(ROOT, OUT_NAME)
    doc.save(out, garbage=3, deflate=True)
    print(f"Article book: {out} ({doc.page_count} pages)")
    doc.close()


if __name__ == "__main__":
    main()
