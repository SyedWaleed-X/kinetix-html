"""Prints of source text that ignore comments and nothing else (V11-12).

A canvas is bound to the code that draws it, and a comment must not re-render an edit. So the
lexers here may only ever be wrong in one direction: when they cannot be sure where a comment or
a string ends (`unsure`), the whole text counts, comments included.
"""

from __future__ import annotations

import hashlib
import re

_WORD = re.compile(r"[\w$\u0080-\uffff]+")
_REGEX = re.compile(r"/(?![*/])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/[A-Za-z]*")
_STRING = {
    "'": re.compile(r"'(?:\\(?:\r\n|[\s\S])|[^'\\\n])*'"),
    '"': re.compile(r'"(?:\\(?:\r\n|[\s\S])|[^"\\\n])*"'),
}
_SPACE = re.compile(r"\s+")
# After these words a slash opens a regex; after any other name it divides.
_BEFORE_REGEX = frozenset(
    {"return", "typeof", "case", "in", "of", "do", "else", "void", "delete", "throw", "new"}
    | {"instanceof", "yield", "await"}
)
_PAREN_BEFORE_REGEX = frozenset({"if", "while", "for", "with"})
_RISKY = re.compile(r"['\"`]|//|/\*")


class _Unsure(Exception):
    """The lexer cannot tell code from comment here."""


def _tokens(text: str) -> list[str]:
    """The script's tokens with comments gone; whitespace is one space, or one newline where
    a line ends (a newline can end a statement)."""
    out: list[str] = []
    # What encloses the position: "(x" = a paren opened after word x, "{" a brace,
    # "${" a template hole. A template's text is read in one go up to its next hole.
    stack: list[str] = []
    last, i, n = "", 0, len(text)  # last: the last token that is code
    before = ""  # the token before `last`: `x.return / 2` divides

    def add(token: str) -> None:
        nonlocal last, before
        before, last = last, token
        out.append(token)

    def space(newline: bool) -> None:
        if out and out[-1] in (" ", "\n"):
            if newline:
                out[-1] = "\n"
        else:
            out.append("\n" if newline else " ")

    def template(start: int) -> int:
        """Read template text from ``start`` to its end or next hole; the index after it."""
        j = start
        while j < n:
            if text[j] == "\\":
                j += 2
            elif text[j] == "`":
                add(text[start - 1 : j + 1])
                return j + 1
            elif text.startswith("${", j):
                add(text[start - 1 : j + 2])
                stack.append("${")
                return j + 2
            else:
                j += 1
        raise _Unsure

    closed = ""  # what the last ")" closed
    while i < n:
        c = text[i]
        if gap := _SPACE.match(text, i):
            space("\n" in gap[0])
            i = gap.end()
        elif text.startswith("//", i) or (c == "#" and i == 0 and text.startswith("#!")):
            end = text.find("\n", i)
            i = n if end < 0 else end
            space(newline=False)
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                raise _Unsure
            space("\n" in text[i:end])
            i = end + 2
        elif c in _STRING:
            found = _STRING[c].match(text, i)
            if not found:
                raise _Unsure
            add(found[0])
            i = found.end()
        elif c == "`":
            i = template(i + 1)
        elif c == "/":
            keyword = last in _BEFORE_REGEX and before not in (".", "?.")
            if last == "}":  # a block's end or an object's: both readings must agree
                line = text[i + 1 : (text + "\n").index("\n", i)]
                if _RISKY.search(line):
                    raise _Unsure
                regex = False
            elif last == ")":
                regex = closed in _PAREN_BEFORE_REGEX
            elif last in ("++", "--"):
                regex = False
            else:
                divides = bool(_WORD.fullmatch(last)) or last == "]" or last[-1:] in "'\"`/"
                regex = keyword or not last or not divides
            found = _REGEX.match(text, i) if regex else None
            if regex and not found:
                raise _Unsure
            add(found[0] if found else c)
            i += len(found[0]) if found else 1
        elif word := _WORD.match(text, i):
            add(word[0])
            i = word.end()
        else:
            token = text[i : i + 2] if text[i : i + 2] in ("++", "--", "?.") else c
            if c == "(":
                stack.append("(" + (last if before not in (".", "?.") else ""))
            elif c == ")":
                if not stack or stack[-1][0] != "(":
                    raise _Unsure
                closed = stack.pop()[1:]
            elif c == "{":
                stack.append("{")
            elif c == "}":
                if not stack or stack[-1] not in ("{", "${"):
                    raise _Unsure
                if stack.pop() == "${":
                    i = template(i + 1)
                    continue
            add(token)
            i += len(token)
    if stack:
        raise _Unsure
    while out and out[-1] in (" ", "\n"):
        out.pop()
    return out[1:] if out and out[0] in (" ", "\n") else out


def _hash(*parts: str) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(f"{len(part)}:".encode())
        digest.update(part.encode("utf-8", "surrogatepass"))
    return digest.hexdigest()[:32]


def script(text: str) -> str:
    """Print of JavaScript: the same before and after a change to comments or spacing."""
    text = text.replace("\r\n", "\n")
    try:
        tokens = _tokens(text)
    except _Unsure:
        return _hash("raw", text)
    # Spacing matters only where it keeps two words (or two signs) apart.
    kept = [
        t
        for i, t in enumerate(tokens)
        if t != " "
        or (_WORD.match(tokens[i - 1][-1:]) and _WORD.match(tokens[i + 1][:1]))
        or (tokens[i - 1][-1:] in "+-/<" and tokens[i + 1][:1] in "+-/<!")
    ]
    return _hash("js", *kept)


_CSS = re.compile(
    r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|url\(\s*[^"')\s][^)]*\))|/\*.*?\*/""", re.S
)


def style(text: str) -> str:
    """Print of a stylesheet without its comments."""
    bare = _CSS.sub(lambda m: m[1] or " ", text.replace("\r\n", "\n"))
    return _hash("css", *bare.split())


_PIECES = re.compile(
    r"(?is)<!--.*?-->|<script\b(?P<attrs>[^>]*)>(?P<script>.*?)</script\s*>"
    r"|<style\b[^>]*>(?P<style>.*?)</style\s*>"
)
_JS_TYPES = ("", "module", "text/javascript", "application/javascript")


def _is_js(attrs: str) -> bool:
    kind = re.search(r"""(?i)\btype\s*=\s*["']?([^"'\s>]*)""", attrs)
    return (kind[1].lower() if kind else "") in _JS_TYPES


def page_scripts(html: str) -> str:
    """Print of a page's inline scripts (any type: an x-shader block is code too)."""
    parts = []
    for piece in _PIECES.finditer(html):
        if piece["script"] is not None:
            body = piece["script"]
            parts += [piece["attrs"], script(body) if _is_js(piece["attrs"]) else _hash(body)]
    return _hash("scripts", *parts)


def page(html: str) -> str:
    """Print of a whole page: markup, styles and scripts, without any of their comments."""
    styles: list[str] = []
    markup, at = "", 0
    for piece in _PIECES.finditer(html):
        markup += html[at : piece.start()]
        if not piece[0].startswith("<!--"):
            markup += "<>"  # where a style or a script stands
        if piece["style"] is not None:
            styles.append(style(piece["style"]))
        at = piece.end()
    return _hash("page", page_scripts(html), markup + html[at:], *styles)
