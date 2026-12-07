"""Lays out the mock frames of an addon panel the way the game does, to find
texts drawn over each other without starting the game, and to draw a preview.

Anchors follow WoW's rules: each SetPoint fixes one x (left / centre / right)
and one y (top / centre / bottom) of the frame; two different ones on an axis
give the size, else SetSize / SetWidth / SetHeight (or a text's width) does.
A frame that gets an edge and the centre on the same axis from two points
(for example TOPLEFT plus RIGHT) is reported: the game then takes its size
from the two and ignores SetHeight, which is how texts ended up on top of
each other in 1.14.0.
"""
import re

X_PART = {"LEFT": "l", "RIGHT": "r", "TOP": "c", "BOTTOM": "c", "CENTER": "c",
          "TOPLEFT": "l", "BOTTOMLEFT": "l", "TOPRIGHT": "r", "BOTTOMRIGHT": "r"}
Y_PART = {"TOP": "t", "BOTTOM": "b", "LEFT": "c", "RIGHT": "c", "CENTER": "c",
          "TOPLEFT": "t", "TOPRIGHT": "t", "BOTTOMLEFT": "b", "BOTTOMRIGHT": "b"}
FONT = {"GameFontNormalLarge": (8.0, 16), "GameFontNormal": (6.6, 13)}
SMALL = (5.6, 11)
CODES = re.compile(r"\|c[0-9a-fA-F]{8}|\|r|\|T[^|]*\|t")


_RAWGET = None


def G(t, k):
    """rawget: the mock answers a no-op function for unknown fields."""
    if _RAWGET is None or t is None or isinstance(t, (bool, int, float, str)):
        return None
    try:
        v = _RAWGET(t, k)
    except Exception:
        return None
    return None if callable(v) and not hasattr(v, "keys") else v


def plain(text):
    return CODES.sub("", text or "")


def text_size(f):
    cw, h = FONT.get(G(f, "font"), SMALL)
    t = plain(G(f, "text"))
    w = len(t) * cw
    return w, h


class Layout:
    def __init__(self, lua, root, width, height):
        global _RAWGET
        _RAWGET = lua.eval("function(t, k) if type(t) == 'table' then return rawget(t, k) end end")
        self.lua = lua
        self.root = root
        self.rects = {}
        self.problems = []
        self.objects = []
        all_ = lua.globals().Mock.all
        for i in range(1, len(all_) + 1):
            f = all_[i]
            if self.inside(f):
                self.objects.append(f)
        self.rects[self.key(root)] = (0.0, 0.0, float(width), float(height))

    @staticmethod
    def key(f):
        return str(f)

    def inside(self, f):
        p = f
        while p is not None:
            if str(p) == str(self.root):
                return True
            p = G(p, "parent")
        return False

    def shown(self, f):
        p = f
        while p is not None:
            if G(p, "shown") is False:
                return False
            if str(p) == str(self.root):
                return True
            p = G(p, "parent")
        return True

    def size(self, f):
        w, h = G(f, "lw"), G(f, "lh")
        if G(f, "kind") == "FontString":
            tw, th = text_size(f)
            if not w:
                w = tw
            elif G(f, "wrap") is False or G(f, "wrap") is None:
                w = w  # cut at its width
            if not h:
                h = th
        return w, h

    def rect(self, f, depth=0):
        k = self.key(f)
        if k in self.rects:
            return self.rects[k]
        if depth > 60:
            raise RuntimeError("anchor loop")
        self.rects[k] = None
        allp = G(f, "allPoints")
        if allp is not None and allp is not True and allp is not False:
            r = self.rect(allp, depth + 1)
            self.rects[k] = r
            return r
        if allp is True:
            r = self.rect(G(f, "parent"), depth + 1)
            self.rects[k] = r
            return r
        xs, ys = {}, {}
        pts = G(f, "points") or {}
        for i in range(1, (len(pts) if pts else 0) + 1):
            pt = pts[i]
            point, rel, relpoint, ox, oy = pt[1], pt[2], pt[3], pt[4] or 0, pt[5] or 0
            if not isinstance(rel, type(f)) or rel is None:
                # SetPoint("TOPLEFT", 10, -5): relative to the parent
                if isinstance(rel, (int, float)):
                    ox, oy, rel, relpoint = rel, relpoint or 0, G(f, "parent"), point
                else:
                    rel = G(f, "parent")
            relpoint = relpoint or point
            rr = self.rect(rel, depth + 1)
            if rr is None:
                continue
            l, t, r_, b = rr
            ax = {"l": l, "r": r_, "c": (l + r_) / 2}[X_PART[relpoint]]
            ay = {"t": t, "b": b, "c": (t + b) / 2}[Y_PART[relpoint]]
            xv, yv = ax + ox, ay - oy
            for axis, part, v in (("x", X_PART[point], xv), ("y", Y_PART[point], yv)):
                d = xs if axis == "x" else ys
                if part in d and abs(d[part] - v) > 0.5:
                    self.problems.append(f"{self.name(f)}: two different {axis} '{part}' anchors")
                d[part] = v
        if not xs and not ys:
            self.rects[k] = None
            return None
        w, h = self.size(f)
        box = []
        for d, size, a, b_, axis in ((xs, w, "l", "r", "x"), (ys, h, "t", "b", "y")):
            if "c" in d and (a in d or b_ in d):
                self.problems.append(f"{self.name(f)}: an edge and the centre on {axis}"
                                     " (e.g. TOPLEFT + RIGHT): its size comes from both")
            lo, hi = d.get(a), d.get(b_)
            if lo is None and hi is None:
                c = d.get("c", 0)
                lo, hi = c - (size or 0) / 2, c + (size or 0) / 2
            elif lo is None:
                lo = (2 * d["c"] - hi) if "c" in d else hi - (size or 0)
            elif hi is None:
                hi = (2 * d["c"] - lo) if "c" in d else lo + (size or 0)
            box += [lo, hi]
        r = (box[0], box[2], box[1], box[3])
        self.rects[k] = r
        return r

    def name(self, f):
        t = plain(G(f, "text")) if G(f, "kind") in ("FontString", "Button") else ""
        return f"{G(f, "kind")}{' ' + repr(t[:30]) if t else ''}"

    def run(self):
        for f in self.objects:
            self.rect(f)
        return self

    def texts(self):
        out = []
        for f in self.objects:
            if G(f, "kind") == "FontString" and self.shown(f) and plain(G(f, "text")).strip():
                r = self.rects.get(self.key(f))
                if r:
                    # the drawn text: its own width, or less when it is cut
                    tw, th = text_size(f)
                    l, t, r_, b = r
                    # cut ("...") at its box when it has a width or is one line
                    w = min(tw, r_ - l) if (G(f, "lw") or G(f, "wrap") is False) else tw
                    if G(f, "justify") == "RIGHT":
                        l = r_ - w
                    elif G(f, "justify") == "CENTER":
                        l = (l + r_ - w) / 2
                    cy = (t + b) / 2
                    out.append((f, (l, cy - th / 2, l + w, cy + th / 2)))
        return out

    def overlaps(self, tolerance=1.0):
        """Pairs of shown texts drawn over each other."""
        texts = self.texts()
        found = []
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                a, ra = texts[i]
                b, rb = texts[j]
                if (ra[0] < rb[2] - tolerance and rb[0] < ra[2] - tolerance and
                        ra[1] < rb[3] - tolerance and rb[1] < ra[3] - tolerance):
                    found.append((plain(G(a, "text")), plain(G(b, "text"))))
        return found

    def outside(self, container, tolerance=1.0):
        """Shown texts of `container` that stick out of it."""
        cr = self.rects.get(self.key(container))
        out = []
        for f, r in self.texts():
            p = f
            while p is not None and str(p) != str(container):
                p = G(p, "parent")
            if p is None or cr is None:
                continue
            if (r[0] < cr[0] - tolerance or r[2] > cr[2] + tolerance or
                    r[1] < cr[1] - tolerance or r[3] > cr[3] + tolerance):
                out.append(plain(G(f, "text")))
        return out

    def draw(self, path, scale=2):
        from PIL import Image, ImageDraw, ImageFont
        l, t, r, b = self.rects[self.key(self.root)]
        img = Image.new("RGB", (int((r - l) * scale), int((b - t) * scale)), (16, 16, 16))
        d = ImageDraw.Draw(img, "RGBA")
        try:
            fonts = {s: ImageFont.truetype("DejaVuSans.ttf", s * scale) for s in (9, 11, 13)}
        except OSError:
            fonts = {s: ImageFont.load_default() for s in (9, 11, 13)}

        def box(rr):
            return [rr[0] * scale, rr[1] * scale, rr[2] * scale, rr[3] * scale]
        for f in self.objects:
            if not self.shown(f):
                continue
            rr = self.rects.get(self.key(f))
            if not rr:
                continue
            if G(f, "kind") == "Texture" and G(f, "color") is not None:
                c = G(f, "color")
                d.rectangle(box(rr), fill=(int(c[1] * 255), int(c[2] * 255), int(c[3] * 255), int(c[4] * 255)))
            elif G(f, "kind") == "Button" and G(f, "template") == "UIPanelButtonTemplate":
                d.rectangle(box(rr), fill=(120, 20, 15), outline=(200, 160, 60))
            elif G(f, "kind") == "EditBox":
                d.rectangle(box(rr), fill=(0, 0, 0), outline=(140, 140, 140))
            elif G(f, "kind") == "CheckButton":
                d.rectangle(box((rr[0] + 4, rr[1] + 4, rr[2] - 4, rr[3] - 4)), outline=(200, 200, 200))
        for f in self.objects:
            if G(f, "kind") == "Button" and G(f, "template") == "UIPanelButtonTemplate" and self.shown(f):
                rr = self.rects.get(self.key(f))
                if rr and plain(G(f, "text")):
                    tc = getattr(f, "tone_rgb", None)
                    d.text(((rr[0] + rr[2]) / 2 * scale, (rr[1] + rr[3]) / 2 * scale), plain(G(f, "text")),
                           font=fonts[9], fill=(255, 210, 0), anchor="mm")
        for f, rr in self.texts():
            size = 13 if G(f, "font") == "GameFontNormalLarge" else (11 if G(f, "font") == "GameFontNormal" else 9)
            c = G(f, "textColor")
            gold = G(f, "font") in ("GameFontNormal", "GameFontNormalLarge", "GameFontNormalSmall", None)
            fill = (int(c[1] * 255), int(c[2] * 255), int(c[3] * 255)) if c else \
                ((255, 210, 0) if gold else ((150, 150, 150) if G(f, "font") == "GameFontDisableSmall" else (235, 235, 235)))
            d.text((rr[0] * scale, rr[1] * scale), plain(G(f, "text")), font=fonts[size], fill=fill)
        img.save(path)
