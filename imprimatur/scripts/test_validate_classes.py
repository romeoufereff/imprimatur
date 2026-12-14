#!/usr/bin/env python3
"""validate.py's two checks for text that ships unstyled: a pack token class that does not
exist (FAIL), and visible text nothing gives a font size (WARN). Seeded on the active pack's
own prefix, tokens and content template, so it holds on any pack."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate  # noqa: E402
import waivers  # noqa: E402
from ds_config import load  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"  — {str(detail)[:400]}"))


def page(body, style=""):
    return f"<html><head><style>{style}</style></head><body><div id='slide'>{body}</div></body></html>"


def main():
    ds = load()
    p = ds.token_prefix
    colour = sorted(ds.tokens())[0]
    size = sorted(ds.type_scale())[0]
    ok_text = f'class="text-{p}-{colour} text-{p}-{size}"'

    bad = [f"text-{p}-bogus", f"bg-{p}-bogus/50", f"border-t-{p}-bogus", f"hover:bg-{p}-nope", f"!border-{p}-nope"]
    got = validate.undefined_classes(page(f'<div class="{" ".join(bad)}">x</div>'), ds)
    check("an unknown text-, bg- or border- token class is found, with its variants and opacity",
          got == sorted(bad), got)
    good = (f"text-{p}-{colour} text-{p}-{size} bg-{p}-{colour}/40 border-{p}-{colour} border-l-{p}-{colour} "
            f"text-white bg-gradient-to-r border-2 text-[22px] md:text-{p}-{colour}")
    got = validate.undefined_classes(page(f'<div class="{good}">x</div>'), ds)
    check("the pack's own tokens and Tailwind's own utilities pass", not got, got)
    got = validate.undefined_classes(page(f'<div class="bg-{p}-{size}">x</div>'), ds)
    check("a size name does not make a background class real", got == [f"bg-{p}-{size}"], got)
    got = validate.undefined_classes(page(f'<div class="text-{p}-own">x</div>', f".text-{p}-own {{ color: red }}"), ds)
    check("a class the slide's own <style> defines is real", not got, got)
    got = validate.undefined_classes(page(f'<!-- <div class="text-{p}-old"> --><script>x = "class=\'text-{p}-js\'"</script>'), ds)
    check("classes in comments and scripts are not markup", not got, got)

    unsized = lambda body, style="": validate.unsized_text(page(body, style), ds)
    got = unsized(f'<div class="text-{p}-{colour}">Revenue by region</div>')
    check("text with a colour class and no size class is found",
          [(t, x) for t, _c, x in got] == [("div", "Revenue by region")], got)
    for name, body, style in (
            ("its own size class", f"<div {ok_text}>Revenue</div>", ""),
            ("a size class on an element around it", f"<div class='text-{p}-{size}'><p><b>Revenue</b></p></div>", ""),
            ("an arbitrary size", "<div class='text-[28px]'>Revenue</div>", ""),
            ("a stock Tailwind size", "<div class='lg:text-3xl'>Revenue</div>", ""),
            ("an inline font-size", "<div style='font-size:28px'>Revenue</div>", ""),
            ("a CSS rule for its class", "<div class='lbl'>Revenue</div>", ".lbl { font-size: 24px }"),
            ("a CSS rule for its tag under an id", "<p>Revenue</p>", "#slide p { font: 24px/1.4 serif }"),
            ("an SVG font-size attribute", "<svg><g font-size='24'><text>Revenue</text></g></svg>", ""),
            ("hidden text", "<div class='sr-only'>Revenue</div><div hidden>More</div>", ""),
            ("speaker notes", "<aside class='notes'><p>Say this</p></aside>", ""),
            ("no letters or digits", "<div>→ ·</div>", "")):
        got = unsized(body, style)
        check(f"no size finding for {name}", not got, got)
    got = unsized(f"<div class='text-{p}-{size}'></div><span>after it</span>")
    check("a size does not carry past its element", [x for _t, _c, x in got] == ["after it"], got)

    tpl = os.path.join(ds.templates_dir, ds.pick_template("content") + ".html")
    source = open(tpl, encoding="utf-8").read()
    start = source.index('id="slide"')
    cut = source.index(">", start) + 1
    seeded = (source[:cut] + f'<div class="text-{p}-bogus">Seeded label</div>' + source[cut:])
    check("the real template is clean on both counts",
          not validate.undefined_classes(source, ds) and not validate.unsized_text(source, ds),
          (validate.undefined_classes(source, ds), validate.unsized_text(source, ds)))
    with tempfile.TemporaryDirectory() as d:
        here = os.path.join(d, os.path.basename(tpl))
        open(here, "w", encoding="utf-8").write(seeded)
        tokens, gradients = validate.canonical_tokens(ds)
        fails, warns = validate.check_file(here, ds, tokens, gradients, validate.allowed_hexes(ds), None)
    hit = [f for f in fails if f.startswith("undefined class")]
    check("validate.py FAILs the seeded slide, naming the class", len(hit) == 1 and f"text-{p}-bogus" in hit[0], fails)
    check("… and WARNs that its text has no size", any("no font-size class" in w and "Seeded label" in w for w in warns),
          warns)
    check("the FAIL has a waiver id of its own",
          hit and waivers.static_id(hit[0]) == "static.undefined-class", hit and waivers.static_id(hit[0]))

    print(f"\n{results.count(True)}/{len(results)} passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
