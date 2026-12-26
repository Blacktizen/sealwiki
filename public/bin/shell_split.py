import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shell_quotes


def clean_segment(seg):
    s = seg.strip()
    while True:
        if s.startswith("("):
            s = s[1:].strip()
        elif s.startswith("{") and (len(s) == 1 or s[1] in (" ", "\t")):
            s = s[1:].strip()
        else:
            break

    while True:
        m = shell_quotes.mask_quotes(s)
        if s.endswith(")") and m.count(")") > m.count("("):
            s = s[:-1].strip()
        elif s == "}" or s.endswith(" }") or s.endswith("\t}"):
            s = s[:-1].strip()
        else:
            break
    return s


def split_segments(text):
    masked = shell_quotes.mask_quotes(text)
    segments = []
    start = 0
    i = 0
    n = len(masked)

    while i < n:
        # An escaped character is never a separator (find -exec ... \;)
        if masked[i] == "\\":
            i += 2
            continue
        # Two-character separators first
        if i + 1 < n and masked[i:i + 2] in ("||", "&&"):
            seg = text[start:i]
            cleaned = clean_segment(seg)
            if cleaned:
                segments.append(cleaned)
            start = i + 2
            i += 2
            continue

        # Single-character separators
        c = masked[i]
        if (c in (";", "\n") or (c == "|" and (i == 0 or masked[i - 1] != ">"))) or (  # >| is a redirection
                c == "&" and
                (i == 0 or masked[i - 1] not in ("<", ">")) and
                (i + 1 >= n or masked[i + 1] != ">")
        ):
            seg = text[start:i]
            cleaned = clean_segment(seg)
            if cleaned:
                segments.append(cleaned)
            start = i + 1
            i += 1
            continue

        i += 1

    # Last segment
    seg = text[start:]
    cleaned = clean_segment(seg)
    if cleaned:
        segments.append(cleaned)

    return segments


