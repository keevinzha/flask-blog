"""Render the original Markdown without normalizing the stored document."""

import hashlib
import html
import re

import markdown
import nh3
import yaml
from markdown.extensions.toc import TocExtension
from markdown.extensions.codehilite import CodeHiliteExtension

HEADER = re.compile(
    r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.S
)
TAGS = {
    "a",
    "p",
    "blockquote",
    "del",
    "em",
    "strong",
    "b",
    "i",
    "s",
    "sup",
    "sub",
    "mark",
    "hr",
    "br",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "ul",
    "ol",
    "li",
    "input",
    "pre",
    "code",
    "div",
    "span",
    "img",
    "table",
    "thead",
    "tbody",
    "th",
    "td",
    "tr",
    "tfoot",
    "details",
    "summary",
    "kbd",
    "figure",
    "figcaption",
    "abbr",
    "dl",
    "dt",
    "dd",
    "ins",
    "small",
}
ATTRS = {
    "*": {"id", "title", "class"},
    "a": {"href", "name"},
    "img": {"src", "alt", "width", "height"},
    "input": {"checked", "disabled", "type"},
    "ol": {"start"},
    "td": {"rowspan", "colspan", "align"},
    "th": {"rowspan", "colspan", "align"},
}


def split_header(text):
    m = HEADER.match(text)
    if not m or len(m[1]) > 32768:
        return {}, text
    try:
        data = yaml.safe_load(m[1])
    except (yaml.YAMLError, RecursionError, ValueError):
        return {}, text
    return (data, text[m.end() :]) if isinstance(data, dict) else ({}, text)


def article_heading(body):
    """Find the first nonempty ATX H1 outside code, comments and display math."""
    offset = int(body.startswith("\ufeff"))
    fence = None
    for line in body[offset:].splitlines(keepends=True):
        start = offset
        offset += len(line)
        if fence:
            if fence == "-->":
                if "-->" in line:
                    fence = None
            elif line.strip().rstrip(fence[0]) == "" and len(line.strip()) >= len(
                fence
            ):
                fence = None
            continue
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            fence = marker[1]
        elif line.strip() == "$$":
            fence = "$$"
        elif line.lstrip().startswith("<!--") and "-->" not in line:
            fence = "-->"
        elif re.match(r"^ {0,3}#[ \t]", line):
            text = line.rstrip().lstrip()[1:]
            if len(text) > 8192:
                return None
            text = re.sub(r"[ \t]+#+$", "", text).strip()
            if text:
                # An explicit closing marker keeps a literal trailing # in C#.
                rendered = markdown.markdown("# " + text + " #")
                plain = html.unescape(re.sub(r"<[^>]+>", "", rendered)).strip()
                if plain:
                    gap = re.match(r"[ \t]*(?:\r\n|\r|\n)", body[offset:])
                    return plain, start, offset + (gap.end() if gap else 0)
    return None


# Only the four audited inline coding diagrams in the original entropy article.
DIAGRAMS = [
    "7ddc4fb415c1cc64f9b830661cd1350179664dd601033bdfd00d8b72f6855b00",
    "afaf7f92c784f8b6b3894aa4e5148b06eaad8a08f870fecf336215d7f740867e",
    "e6c9585f5c7b326758f80449d57f02ba81cb18308b6ad3f1ee09f84011c89ed4",
    "f21a8c1ac4c49bc30eab137f098d9dbfceb837fd444f6b897b1d1cc52ef63504",
]


def clean(raw):
    diagrams = {}

    def keep_diagram(match):
        key = hashlib.sha256(match[1].encode()).hexdigest()
        if key not in DIAGRAMS:
            return match[0]
        marker = 'src="/legacy-diagram/' + key + '"'
        diagrams[marker] = match[0]
        return marker

    raw = re.sub(r'src="(data:image/svg\+xml;[^"]+)"', keep_diagram, raw)

    def attribute(tag, name, value):
        if tag == "input" and name == "type" and value != "checkbox":
            return None
        return value

    result = nh3.clean(
        raw,
        tags=TAGS,
        attributes=ATTRS,
        attribute_filter=attribute,
        set_tag_attribute_values={"input": {"type": "checkbox", "disabled": ""}},
        url_schemes={"https", "http", "mailto"},
        link_rel="noopener noreferrer",
    )

    for marker, original in diagrams.items():
        result = result.replace(marker, original)
    return result


def separate_formulas(text):
    # Typora accepts a display delimiter immediately adjacent to prose.
    result = []
    fence = None
    opened = False
    for line in text.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if fence:
            if line.strip().rstrip(fence[0]) == "" and len(line.strip()) >= len(fence):
                fence = None
        elif marker:
            fence = marker[1]
        elif line.strip() in ("$$", "> $$"):
            blank = ">" if ">" in line else ""
            if not opened:
                result.append(blank)
            result.append(line)
            if opened:
                result.append(blank)
            opened = not opened
            continue
        result.append(line)
    return "\n".join(result)


def render_markdown(content, title=None):
    _, body = split_header(content)
    md = markdown.Markdown(
        extensions=[
            TocExtension(baselevel=2),
            "fenced_code",
            "tables",
            "footnotes",
            "mdx_truly_sane_lists",
            "pymdownx.tilde",
            "pymdownx.tasklist",
            "pymdownx.arithmatex",
            CodeHiliteExtension(
                linenums=False, css_class="highlight", guess_lang=False
            ),
        ],
        extension_configs={
            "pymdownx.arithmatex": {"generic": True, "smart_dollar": True},
            "pymdownx.tilde": {"subscript": False},
        },
    )
    # Allow a soft line break before the closing dollar, but keep the
    # whitespace and currency guards for prose such as "$100，$200".
    inline = md.inlinePatterns["arithmatex-inline"]
    inline.compiled_re = re.compile(
        inline.compiled_re.pattern.replace(
            r"(?<!\s)(?:\$)", r"(?<!\s)(?:[ \t]*\n[ \t]*)?(?:\$)(?!\d)"
        ).replace(r"(\$)(?!\s)", r"(\$)(?!\s|\d[\d,.]*(?:[，。；、元]|\s|$))"),
        inline.compiled_re.flags,
    )
    raw = md.convert(separate_formulas(body))
    if title:

        def deduplicate(match):
            if html.unescape(re.sub("<[^>]+>", "", match[2])).strip() == title.strip():
                return '<span id="' + match[1] + '"></span>'
            return match[0]

        raw = re.sub(
            r'<h2 id="([^"]+)">(.*?)</h2>', deduplicate, raw, count=1, flags=re.S
        )
    return clean(raw), clean(md.toc)
