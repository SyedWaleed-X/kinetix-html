"""Comments are not code, and code is never taken for a comment (V11-12)."""

import os
import time
from pathlib import Path

import pytest

from kinetix import cache, codeprint


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("x = 1; // note", "x = 1;", True),
        ("x = 1; /* a\n b */ y()", "x = 1;\ny()", True),
        ("x = y /* '; */ + 1", "x = y + 1", True),
        ("v = (a) / 2; // half", "v = (a) / 2; // two", True),
        ("v = a[0] / 2 // it's", "v = a[0] / 2", True),
        ("s = `a${ b /* n */ }c`", "s = `a${ b }c`", True),
        ("f({ a: `${{ x: 1 }.x}` }) // n", "f({ a: `${{ x: 1 }.x}` })", True),
        ("x.return / 2 // it's", "x.return / 2", True),
        ("s = 'a // b'", "s = 'a // c'", False),
        ("s = 'a' // b", "s = 'b' // b", False),
        ("s = `//${ '/*' }`; t", "s = `//${ '/*' }`; u", False),
        (r"r = /[/]'\/\//.test(q); a", r"r = /[/]'\/\//.test(q); b", False),
        ("if (x) /'/.test(y); z = 1 // '", "if (x) /'/.test(y); z = 2 // '", False),
        ("return /'/ // q\n+ 1", "return /'/ // q\n+ 2", False),
        ("if (a) {} /'/.test(b); z = 1 //'", "if (a) {} /'/.test(b); z = 2 //'", False),
        (
            r"if (a) {} /x\/*/.test(b); z = 1; /* */",
            r"if (a) {} /x\/*/.test(b); z = 2; /* */",
            False,
        ),
        ("it's broken // a", "it's broken // b", False),  # unsure: every byte counts
        ("a\nb", "a b", False),  # a newline can end a statement
        ("a + +b", "a ++b", False),
        ("return x", "returnx", False),
    ],
)
def test_comments_are_not_code_and_code_is_never_a_comment(a: str, b: str, same: bool) -> None:
    assert (codeprint.script(a) == codeprint.script(b)) is same


def test_every_byte_of_a_real_script_counts() -> None:
    """Change any one character of code: the print must move (comments aside)."""
    code = "const a = k.shader(`vec4 p(vec2 u) { return u.x / 2.0; } // glsl`); f(/a'b/g, 'x//y');"
    whole = codeprint.script(code)
    for i, c in enumerate(code):
        if not c.isspace():
            swapped = code[:i] + ("q" if c != "q" else "w") + code[i + 1 :]
            assert codeprint.script(swapped) != whole, (i, c)


def test_a_page_ignores_its_comments_and_nothing_else() -> None:
    page = "<p>a</p><!-- n --><style>/* s */ p { color: red }</style><script>// n\nx = 1</script>"
    bare = "<p>a</p><style> p { color: red }</style><script>x = 1</script>"
    assert codeprint.page(page) == codeprint.page(bare)
    for old, new in (("<p>a", "<p>b"), ("red", "tan"), ("x = 1", "x = 2")):
        assert codeprint.page(page) != codeprint.page(page.replace(old, new)), old
    assert codeprint.page_scripts(page) == codeprint.page_scripts(page.replace("red", "tan"))
    assert codeprint.page_scripts(page) != codeprint.page_scripts(page.replace("= 1", "= 2"))


def test_a_file_state_notices_a_swap_that_keeps_size_and_time(tmp_path: Path) -> None:
    file = tmp_path / "a.bin"
    file.write_bytes(b"one")
    before, state = cache.file_sha256(file), cache.file_state(file)
    assert file.read_bytes() and cache.file_state(file) == state, "reading is not a change"
    stat = file.stat()
    time.sleep(0.05)  # the file system's clock ticks every few ms
    file.write_bytes(b"two")
    os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert cache.file_state(file)[:2] == state[:2], "size and mtime say nothing happened"
    assert cache.file_state(file) != state and cache.file_sha256(file) != before
