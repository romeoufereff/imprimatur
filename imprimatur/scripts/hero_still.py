#!/usr/bin/env python3
"""hero_still.py: put an image into a slide's hero-still slot as a data: URI, under the pack's cap.

    hero_still.py --deck-dir D --slide 01-cover.html --image assets/key-art.jpg [--quality 85]

A hero-still template carries ONE pre-rendered image on the element marked `data-hero-still`
(pack-contract.md § hero still). `check_hero.py` FAILs a still that is not a `data:` URI (a path
404s in the review harness and the exports) or whose decoded bytes are over the pack's
`heroStill.maxBytes` (default 400 000). On the game-studio example deck (2026-12-14) the designer
embedded `assets/key-art.jpg` with an ad hoc python substitution: the same class of problem as
the hand-pasted base64 logos that new_slide.py's helper replaced. This is the helper:

  * the image is read (any format Pillow opens; a relative path is the deck's), and written as
    it is when it is a JPEG / PNG / WebP under the cap and no larger than the canvas; otherwise
    it is re-encoded as JPEG at --quality, no larger than the pack's canvas, and stepped down in
    size until it is under the cap;
  * on an <img data-hero-still> it becomes the `src`; on any other element the background-image
    of its inline style (with center / cover / no-repeat), any earlier still's declarations
    replaced, every other declaration kept;
  * exactly one `data-hero-still` element must be on the slide (else the run stops, nothing
    written). Exit 0 and one line: the slide, the bytes, the size.
"""
import argparse
import base64
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

DEFAULT_MAX_BYTES = 400000
TAG_RE = re.compile(r"<(?P<tag>[A-Za-z][\w-]*)(?P<attrs>[^>]*\sdata-hero-still(?:[\s=>/][^>]*)?)>", re.S)
MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def die(msg, code=2):
    print(f"hero_still: {msg}", file=sys.stderr)
    sys.exit(code)


def encode(path, cap, canvas, quality):
    """(mime, bytes, (w, h)) under `cap` bytes, no larger than `canvas`."""
    from PIL import Image
    raw = open(path, "rb").read()
    im = Image.open(io.BytesIO(raw))
    im.load()
    cw, ch = canvas
    if im.format in MIME and len(raw) <= cap and im.width <= cw and im.height <= ch:
        return MIME[im.format], raw, im.size
    im = im.convert("RGB")
    scale = min(1.0, cw / im.width, ch / im.height)
    for _ in range(12):
        w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
        buf = io.BytesIO()
        (im if (w, h) == im.size else im.resize((w, h), Image.LANCZOS)).save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
        data = buf.getvalue()
        if len(data) <= cap:
            return "image/jpeg", data, (w, h)
        scale *= 0.8
    die(f"could not bring {path} under {cap:,} bytes")


def set_attr(attrs, name, value):
    pat = re.compile(rf'(\s{name}\s*=\s*)("[^"]*"|\'[^\']*\')', re.S)
    if pat.search(attrs):
        return pat.sub(lambda m: m.group(1) + '"' + value + '"', attrs, count=1)
    return attrs.rstrip("/").rstrip() + f' {name}="{value}"' + (" /" if attrs.rstrip().endswith("/") else "")


def style_of(attrs):
    m = re.search(r'\sstyle\s*=\s*("([^"]*)"|\'([^\']*)\')', attrs, re.S)
    return (m.group(2) if m.group(2) is not None else m.group(3)) if m else ""


def embed(html, uri):
    """The slide with the still written into its one data-hero-still element."""
    found = list(TAG_RE.finditer(html))
    if len(found) != 1:
        die(f"the slide has {len(found)} element(s) marked data-hero-still; it needs exactly one")
    m = found[0]
    tag, attrs = m.group("tag"), m.group("attrs")
    if tag.lower() == "img":
        attrs = set_attr(attrs, "src", uri)
    else:
        decls = [d.strip() for d in style_of(attrs).split(";") if d.strip()]
        decls = [d for d in decls if not re.match(r"background(-image|-position|-size|-repeat)?\s*:", d, re.I)
                 or (re.match(r"background\s*:", d, re.I) and "url(" not in d)]
        decls += [f"background-image:url({uri})", "background-position:center", "background-size:cover", "background-repeat:no-repeat"]
        attrs = set_attr(attrs, "style", ";".join(decls))
    return html[:m.start()] + f"<{tag}{attrs}>" + html[m.end():]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--deck-dir", required=True)
    ap.add_argument("--slide", required=True, help="the slide file (a name in the deck, or a path)")
    ap.add_argument("--image", required=True, help="the image (a path, relative to the deck when it is there)")
    ap.add_argument("--quality", type=int, default=85, help="JPEG quality when it has to be re-encoded (default 85)")
    a = ap.parse_args(argv)
    deck = os.path.abspath(a.deck_dir)
    slide = a.slide if os.path.isabs(a.slide) else os.path.join(deck, a.slide)
    image = a.image if os.path.isabs(a.image) else (os.path.join(deck, a.image) if os.path.isfile(os.path.join(deck, a.image)) else os.path.abspath(a.image))
    for p in (slide, image):
        if not os.path.isfile(p):
            die(f"no such file: {p}")
    cap, canvas = DEFAULT_MAX_BYTES, (1920, 1080)
    try:
        from ds_config import load
        ds = load(deck_dir=deck)
        cap = int(ds.get("heroStill.maxBytes", DEFAULT_MAX_BYTES) or DEFAULT_MAX_BYTES)
        canvas = tuple(ds.canvas)
    except (Exception, SystemExit):
        pass
    mime, data, size = encode(image, cap, canvas, a.quality)
    html = open(slide, encoding="utf-8").read()
    out = embed(html, f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}")
    with open(slide, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"hero_still: {os.path.basename(slide)} ← {os.path.basename(image)}  {mime}  {len(data):,} bytes "
          f"(cap {cap:,})  {size[0]}×{size[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
