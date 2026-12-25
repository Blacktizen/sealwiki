"""Self-tests of public/bin/quote_mask.py: python3 tests/run.py quote_mask"""
import subprocess


def mask_quotes(text):
    """Return the mask for the given command text."""
    return scan(text)[0]


def quoted_flags(text):
    """Return one boolean per character of text: True where the shell reads that character as
    data held by quotes.

    The mask keeps the quote characters, spaces out what they hold, and keeps an escaped pair
    as it is - so walking the mask from one quote character to the next gives exactly the
    quoted data, and nothing else (2026-12-08, lot 9: a > between quotes was read as a
    redirection once shlex had taken the quotes away)."""
    if not isinstance(text, str):
        return []
    mask = mask_quotes(text)
    flags = [False] * len(mask)
    n = len(mask)
    k = 0
    while k < n:
        c = mask[k]
        if c == "\\" and k + 1 < n:
            k += 2  # an escaped pair is data the shell reads outside quotes
        elif c in ("'", '"'):
            j = mask.find(c, k + 1)
            if j == -1:
                for m in range(k + 1, n):
                    flags[m] = True
                return flags
            for m in range(k + 1, j):
                flags[m] = True
            k = j + 1
        else:
            k += 1
    return flags


def quotes_closed(text):
    """Return True if all quotes in the given text are closed."""
    if not isinstance(text, str):
        return False
    return scan(text)[1]


NOTICE = (
    "NAME      quote_mask.py - masks the quoted text of a shell command the way the shell reads it: a $( ), ${ } or backtick opened inside double quotes has its own quotes.\n"
    "READS     nothing: pure module; it works on the command text it is given.\n"
    "WRITES    nothing: scan() returns the mask and whether every quote is closed; --scan prints them.\n"
    "EXAMPLE   python3 quote_mask.py --scan 'echo \"$(grep -c x f)\"'\n"
    "PITFALLS  2026-09-27 echo \"$(grep -c '\"x' f)\" was read as an unterminated quote and refused: the quote inside $( ) does not close the outer one.\n"
)


def _autotest():
    """Run the five built-in test cases and report results."""
    F1 = 'echo "a $(b \')\' c) d" x'
    M1 = 'echo "' + ' ' * 14 + '" x'
    F2 = 'echo "$(grep -c \'"x\' f)" ; ls'
    M2 = 'echo "' + ' ' * 17 + '" ; ls'
    F3 = 'echo "$(tee a.py'
    M3 = 'echo "' + ' ' * 10
    F4 = 'echo \'a"b\' "c\\"d"'
    M4 = 'echo \'   \' "    "'
    F5 = 'echo "${X:-"a b"}" ; ls'
    M5 = 'echo "' + ' ' * 11 + '" ; ls'

    cases = [
        (F1, M1, "CLOSED", 0),
        (F2, M2, "CLOSED", 0),
        (F3, M3, "OPEN", 1),
        (F4, M4, "CLOSED", 0),
        (F5, M5, "CLOSED", 0),
    ]

    all_pass = True
    for idx, (fixture, expected_mask, expected_status, expected_code) in enumerate(cases, 1):
        expected_line1 = "|" + expected_mask + "|"
        proc = subprocess.run(
            [sys.executable, __file__, "--scan", fixture],
            capture_output=True,
            text=True,
        )
        lines = proc.stdout.splitlines()
        got_line1 = lines[0] if len(lines) > 0 else ""
        got_line2 = lines[1] if len(lines) > 1 else ""
        got_code = proc.returncode

        ok = (got_line1 == expected_line1 and got_line2 == expected_status and got_code == expected_code)
        if ok:
            print("PASS test {}: expected [{}] [{}] [{}], got [{}] [{}] [{}]".format(
                idx, expected_line1, expected_status, expected_code,
                got_line1, got_line2, got_code
            ))
        else:
            print("FAIL test {}: expected [{}] [{}] [{}], got [{}] [{}] [{}]".format(
                idx, expected_line1, expected_status, expected_code,
                got_line1, got_line2, got_code
            ))
            all_pass = False

    return 0 if all_pass else 1


def main():
    args = sys.argv[1:]
    if len(args) == 1 and args[0] == "--notice":
        sys.stdout.write(NOTICE)
        sys.exit(0)
    elif len(args) == 2 and args[0] == "--scan":
        text = args[1]
        mask, closed = scan(text)
        print("|" + mask + "|")
        if closed:
            print("CLOSED")
            sys.exit(0)
        else:
            print("OPEN")
            sys.exit(1)
    elif len(args) == 1 and args[0] == "--autotest":
        sys.exit(_autotest())
    else:
        print("usage: quote_mask.py --scan TEXT | --notice | --autotest")
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "quote_mask", sys.argv[1:])
