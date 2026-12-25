import re
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quote_mask

# Fixtures
H1 = "python3 - <<'EOF'\nprint('<path>')\nEOF\nls"
H2 = "cat <<-END > out.py\n\tx = 1\n\tEND\necho done"
H3 = "cat <<A <<B\na1\nA\nb1\nb2\nB"
H4 = 'grep x <<< "a" ; echo "<<EOF"'
H5 = "cat <<EOF\nno end"
M1 = "echo 'a\nb' <<EOF\nbody\nEOF"
M2 = "cat <<EOF\ndon't\nEOF\necho 'x'"
P1 = 'python3 -c "\n# not a comment\n" # real'

# Functions
def mask_quotes(text):
    # a quote inside $( ) opened in double quotes has its own quotes (quote_mask.py).
    return quote_mask.scan(text)[0]


def quotes_closed(text):
    return quote_mask.quotes_closed(text)

def quoted_flags(text):
    # one boolean per character: True where the shell reads it as data held by quotes (quote_mask.py).
    return quote_mask.quoted_flags(text)

def strip_comments(text):
    if not isinstance(text, str):
        return ""
    masked = mask_quotes(text)
    res = []
    i = 0
    n = len(text)
    while i < n:
        if masked[i] == "#" and (i == 0 or masked[i-1] in (" ", "\t", "\n", ";", "|", "&", "(")):
            k = masked.find("\n", i)
            if k == -1:
                k = n
            while res and res[-1] in (" ", "\t"):
                res.pop()
            i = k
        else:
            res.append(text[i])
            i += 1
    return ''.join(res)

def extract_heredocs(text):
    if not isinstance(text, str):
        return ("", [])
    out = []
    bodies = []
    pending = []
    line_start = 0
    i = 0
    n = len(text)
    state = 0  # 0 OUTSIDE, 1 SIMPLE, 2 DOUBLE

    while i < n:
        c = text[i]
        if state == 1:  # SIMPLE
            out.append(c)
            if c == "'":
                state = 0
            elif c == "\n":
                line_start = i + 1
            i += 1
        elif state == 2:  # DOUBLE
            # a "<<EOF" quoted inside $( ), ${ } or backticks opened in double quotes is not a heredoc.
            if text[i:i+2] in ("$(", "${") or c == "`":
                e = quote_mask.region_end(text, i + (1 if c == "`" else 2), "tick" if c == "`" else ("paren" if text[i+1] == "(" else "brace"))
                e = n if e == -1 else e
                out.append(text[i:e])
                if "\n" in text[i:e]:
                    line_start = text.rfind("\n", i, e) + 1
                i = e
            elif c == '\\' and i + 1 < n:
                out.append(text[i:i+2])
                if text[i+1] == "\n":
                    line_start = i + 2
                i += 2
            else:
                out.append(c)
                if c == '"':
                    state = 0
                elif c == "\n":
                    line_start = i + 1
                i += 1
        else:  # OUTSIDE
            # a. backslash
            if c == '\\' and i + 1 < n:
                out.append(text[i:i+2])
                i += 2
            # a comment is never a heredoc operator (ls # <<EOF hid the next lines).
            elif c == "#" and (i == 0 or text[i-1] in " \t\n;|&("):
                e = text.find("\n", i)
                e = n if e == -1 else e
                out.append(text[i:e])
                i = e
            # b. quotes
            elif c == "'":
                out.append(c)
                state = 1
                i += 1
            elif c == '"':
                out.append(c)
                state = 2
                i += 1
            # c. heredoc detection
            elif text[i:i+2] == "<<" and text[i+2:i+3] != "<" and (i == 0 or text[i-1] != "<"):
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
                    q += 1
                m = re.match(r"[A-Za-z_][A-Za-z0-9_]*", text[q:])
                if not m:
                    out.append("<<")
                    i += 2
                else:
                    end = q + len(m.group(0)) + (1 if quoted else 0)
                    pending.append((m.group(0), dash))
                    out.append(text[i:end])
                    i = end
            # d. newline with pending
            elif c == "\n" and pending:
                line = text[line_start:i]
                j = i + 1
                for delim, dash in pending:
                    body_lines = []
                    while j < n:
                        e = text.find("\n", j)
                        if e == -1:
                            e = n
                        l = text[j:e]
                        j = e + 1
                        cmp = l.lstrip("\t") if dash else l
                        if cmp == delim:
                            break
                        else:
                            body_lines.append(cmp)
                    bodies.append({"delimiter": delim, "body": "\n".join(body_lines), "line": line})
                pending = []
                if j < n:
                    out.append("\n")
                i = j
                line_start = j
            # e. newline without pending
            elif c == "\n":
                out.append(c)
                line_start = i + 1
                i += 1
            # f. other
            else:
                out.append(c)
                i += 1

    # End of text, pending not closed
    for delim, dash in pending:
        bodies.append({"delimiter": delim, "body": "", "line": text[line_start:]})

    return "".join(out), bodies

NOTICE = """NAME      shell_quotes.py - masks quoted text, strips comments and lifts heredoc bodies out of a shell command, so that only real shell syntax is judged.
READS     nothing: pure module; it works on the command text it is given.
WRITES    nothing: every function returns a new string, a boolean or a list.
EXAMPLE   python3 shell_quotes.py --notice
PITFALLS  2026-09-25 a Python heredoc whose body held '<path>' was refused as a write: a heredoc body is data, not shell.
          2026-09-25 a trailing comment naming the delegation tool exempted a real write: a comment is never shell."""

usage_str = "usage: shell_quotes.py --notice | --autotest"


def _cli():
    if len(sys.argv) > 1:
        if sys.argv[1] == "--notice":
            print(NOTICE)
            sys.exit(0)
        else:
            print(usage_str)
            sys.exit(2)
    else:
        print(usage_str)
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(_cli, "shell_quotes", sys.argv[1:])
