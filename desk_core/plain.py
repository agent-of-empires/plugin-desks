"""A card's Markdown and HTML as rows of plain text for the terminal (view.py): {text, style?, indent?, open?}.
A link's address is a row of its own, so that where it goes always shows."""
import html
import re

FENCE = re.compile(r"^\s*(```|~~~)")
CODE = re.compile(r"(`+)(.+?)\1")
URL = r"(?:[^\s()<>\"']|\([^\s()<>\"']*\))+"  # with brackets in pairs, as in /wiki/Desk_(furniture)
LINK = re.compile(rf"!?\[([^\[\]]*)\]\(\s*<?({URL})>?[^)]*\)|(https?://{URL})")
COMMENT = re.compile(r"<!--.*?-->", re.S)
A = re.compile(r"""<a\s[^<>]*?href\s*=\s*["']?([^"'\s<>]+)["']?[^<>]*>(.*?)</a\s*>""", re.I | re.S)
IMG = re.compile(r"""<img\b(?:[^<>]*?\balt\s*=\s*["']([^"']*)["'])?[^<>]*>""", re.I)
# the HTML a card may hold (page-src/src/sanitize.ts); any other "<word>" is text
CELL = re.compile(r"</t[hd]\s*>\s*(?=<t[hd]\b)", re.I)
BLOCK = re.compile(r"</?(?:p|div|aside|ul|ol|table|thead|tbody|tr|details|summary|blockquote|pre|h[1-6]|br|hr)\b[^<>]*>|</li\s*>", re.I)
INLINE = re.compile(r"</?(?:t[hd]|kbd|mark|code|sub|sup|strong|em|b|i|del|a)\b[^<>]*>", re.I)
RULE = re.compile(r"^\s*\|?[\s:|*_-]*-{2,}[\s:|*_-]*\|?\s*$")
MARKS = re.compile(r"(\*\*|__|~~)(?=\S)(.+?)(?<=\S)\1|(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])")


def web(url):
    """Whether it may open. "https://github.com@evil.example" starts with a name it does not lead to: refused."""
    return bool(re.fullmatch(r"https?://[^\s/?#@\\]+(?:[/?#]\S*)?", str(url or ""), re.I))


def raw(text):
    """Words as they were typed, a row a line."""
    return [{"text": x} for x in str(text or "").splitlines()]


def line(text, code, style=None):
    """One line of Markdown: its row, then a row per address it links to. code: what "\\0<n>\\0" stands for."""
    urls = []

    def link(m):
        url = html.unescape(m[2] or m[3])
        if not m[2]:
            url = url.rstrip(".,;:!?")
        if web(url):
            urls.append(url)
        return m[1] if m[2] else m[0]
    text = html.unescape(INLINE.sub("", LINK.sub(link, text)))
    head = re.match(r"^\s{0,3}#{1,6}\s+(.*)", text)
    quote = re.match(r"^\s*>\s?(.*)", text)
    item = re.match(r"^(\s*)(?:[-*+]|(\d+[.)]))\s+(?:\[([ xX])\]\s)?(.*)", text)
    indent = 0
    if head:
        text, style = head[1].rstrip("# "), style or "head"
    elif quote:
        text, style, indent = quote[1], style or "dim", 2
    elif item:
        box = "" if item[3] is None else "☐ " if item[3] == " " else "☑ "
        text, indent = f"{item[2] or '•'} {box}{item[4]}", min(len(item[1]), 8)
    elif text.strip().startswith("|"):
        text = " | ".join(c.strip() for c in text.strip().strip("|").split("|"))
    while (plain := MARKS.sub(lambda m: m[2] or m[3], text)) != text:
        text = plain
    text = re.sub("\0(\\d+)\0", lambda m: code[int(m[1])], text).strip()
    more = {**({"style": style} if style else {}), **({"indent": indent} if indent else {})}
    if len(urls) == 1 and text == urls[0]:
        return [{"text": text, "open": {"url": text}, **({"indent": indent} if indent else {})}]
    return [*([{"text": text, **more}] if text else []),
            *({"text": u, "indent": indent + 2, "open": {"url": u}} for u in dict.fromkeys(urls))]


def rows(text, style=None):
    """The whole text; an empty line stays one, never two in a row nor at an end."""
    out, fence, part = [], None, []

    def flush():
        code = []  # set aside, as no mark or tag in it is one

        def keep(m):
            code.append(m[2])
            return f"\0{len(code) - 1}\0"
        s = CODE.sub(keep, "\n".join(part).replace("\0", ""))
        s = A.sub(lambda m: f"[{m[2]}]({m[1]})", COMMENT.sub("", s))
        s = IMG.sub(lambda m: m[1] or "", BLOCK.sub("\n", re.sub(r"<li\b[^<>]*>", "\n- ", CELL.sub(" | ", s), flags=re.I)))
        for x in s.split("\n"):
            if RULE.match(x) and "|" in x:
                continue
            if not x.strip() or RULE.match(x):
                out.append({"text": ""})
            else:
                out.extend(line(x, code, style))
        part.clear()
    for x in str(text or "").splitlines():
        m = FENCE.match(x)
        if m and fence in (None, m[1]):
            flush()
            fence = None if fence else m[1]
        elif fence:
            out.append({"text": x, "style": "code", "indent": 2})
        else:
            part.append(x)
    flush()
    out = [r for i, r in enumerate(out) if r["text"] or (i and out[i - 1]["text"])]
    return out[:-1] if out and not out[-1]["text"] else out
