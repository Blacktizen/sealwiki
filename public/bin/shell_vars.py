import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DELIM_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def heredoc_regions(text):
    """Return the (start, end, quoted) spans of the heredoc bodies in text
    (the delimiter line excluded, quoted True when the delimiter is written
    'DELIM', \"DELIM\" or \\DELIM), or None when a heredoc cannot be read:
    an unreadable delimiter, or a body whose delimiter line never comes."""
    if not isinstance(text, str):
        return []
    regions = []
    pending = []
    i = 0
    n = len(text)
    state = 0  # 0 outside, 1 single-quoted, 2 double-quoted
    while i < n:
        c = text[i]
        if state == 1:
            if c == "'":
                state = 0
            i += 1
        elif state == 2:
            if c == "\\" and i + 1 < n:
                i += 2
            elif c == '"':
                state = 0
                i += 1
            else:
                i += 1
        elif c == "\\" and i + 1 < n:
            i += 2
        elif c == "#" and (i == 0 or text[i - 1] in " \t\n;|&("):
            e = text.find("\n", i)
            i = n if e == -1 else e
        elif c == "'":
            state = 1
            i += 1
        elif c == '"':
            state = 2
            i += 1
        elif text[i:i + 2] == "<<" and text[i + 2:i + 3] != "<" and (i == 0 or text[i - 1] != "<"):
            q = i + 2
            dash = False
            if q < n and text[q] == "-":
                dash = True
                q += 1
            while q < n and text[q] in (" ", "\t"):
                q += 1
            quoted = False
            if q < n and text[q] in ("'", '"'):
                quoted = True
                m = DELIM_NAME_RE.match(text, q + 1)
                close = text.find(text[q], q + 1) if m is not None else -1
                if m is None or close == -1:
                    return None
                delim = m.group(0)
                end = close + 1
            elif q < n and text[q] == "\\":
                quoted = True
                m = DELIM_NAME_RE.match(text, q + 1)
                if m is None:
                    return None
                delim = m.group(0)
                end = q + 1 + len(delim)
            else:
                m = DELIM_NAME_RE.match(text, q)
                if m is None:
                    return None
                delim = m.group(0)
                end = q + len(delim)
            pending.append((delim, dash, quoted))
            i = end
        elif c == "\n" and pending:
            j = i + 1
            for delim, dash, quoted in pending:
                body_start = j
                closed = False
                while j < n:
                    e = text.find("\n", j)
                    e = n if e == -1 else e
                    line = text[j:e]
                    if (line.lstrip("\t") if dash else line) == delim:
                        regions.append((body_start, j, quoted))
                        j = e + 1
                        closed = True
                        break
                    j = e + 1
                if not closed:
                    return None
            pending = []
            i = j
        else:
            i += 1
    if pending:
        return None
    return regions


def blank_quoted_bodies(mask, regions):
    """Return mask with the characters of every quoted heredoc body replaced
    by spaces: a quoted body is data, never a sign of doubt."""
    chars = list(mask)
    for a, b, quoted in regions:
        if quoted:
            for k in range(a, b):
                chars[k] = " "
    return "".join(chars)
