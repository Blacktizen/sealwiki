import sys
import re
import hashlib

GENESIS = "0" * 64
MARKER = re.compile(r"^<!-- chain history sha256=([0-9a-f]{64}) -->$")
SEAL = re.compile(r"^<!-- chain prev=([0-9a-f]{64}) hash=([0-9a-f]{64}) -->$")


def has_seal(text):
    for line in text.split("\n"):
        if SEAL.fullmatch(line) or MARKER.fullmatch(line):
            return True
    return False


def split(text):
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = MARKER.fullmatch(line)
        if m:
            head = "\n".join(lines[:i]) + ("\n" if i > 0 else "")
            h = hashlib.sha256(head.encode("utf-8")).hexdigest()
            for hl in head.split("\n"):
                if SEAL.fullmatch(hl):
                    return ("", None, "history block holds seals")
            if h != m.group(1):
                return ("", None, "history block was rewritten")
            tail = "\n".join(lines[i + 1:]) if i + 1 < len(lines) else ""
            for tl in tail.split("\n"):
                if MARKER.fullmatch(tl):
                    return ("", None, "second history marker")
            return (tail, h, None)
    return (text, GENESIS, None)


def seal_text(text):
    if has_seal(text):
        return (None, "already sealed: nothing written")
    if not text or text.endswith("\n"):
        suffix = ""
    else:
        suffix = "\n"
    head = text + suffix
    h = hashlib.sha256(head.encode("utf-8")).hexdigest()
    suffix += "<!-- chain history sha256=" + h + " -->\n"
    return (suffix, None)


def seal_file(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except Exception:
        return (2, "cannot read " + path)
    suffix, err = seal_text(text)
    if err is not None:
        return (3, "REFUSED " + err)
    idx = suffix.find("sha256=")
    h = suffix[idx + 7:idx + 7 + 64]
    with open(path, "a", encoding="utf-8") as f:
        f.write(suffix)
    return (0, "SEALED " + path + " sha256=" + h)


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "seal":
        path = sys.argv[2]
        code, msg = seal_file(path)
        if code == 0:
            print(msg)
        else:
            print(msg, file=sys.stderr)
        sys.exit(code)
    else:
        print("usage: history_seal.py seal <log.md> | --autotest", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
