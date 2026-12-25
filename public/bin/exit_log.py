"""exit_log.py - runs a tool's main(), keeps a copy of what it prints on stdout and stderr, and logs every non-zero exit (a refusal, a failure, or a returned non-zero code) to that tool's block log, then exits with the tool's own code."""

import os
import sys
import inspect

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import block_log


class Tee:
    """Wraps a stream, capturing all written text into the shared parts list."""

    def __init__(self, stream, parts):
        self.stream = stream
        self.parts = parts

    def write(self, text):
        self.parts.append(text)
        return self.stream.write(text)

    def flush(self):
        return self.stream.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


def _wants_argv(main):
    # a positional parameter with no default means main takes argv.
    try:
        sig = inspect.signature(main)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD):
            if param.default is param.empty:
                return True
    return False


def _record(tool, text, argv, version, home, number):
    try:
        block_log.record_block(
            tool,
            "exit_" + str(number),
            {"argv": list(argv), "cwd": os.getcwd()},
            text[-2000:],
            version,
            None,
            home=home,
        )
    except Exception as error:
        sys.stderr.write("BLOCK LOG FAILED: " + str(error) + "\n")


def run(main, tool, argv, version="", home=None):
    """Run main() with stdout and stderr teed; log non-zero exits to block_log; return None on a clean return."""
    parts = []
    tee_out = Tee(sys.stdout, parts)
    tee_err = Tee(sys.stderr, parts)
    sys.stdout = tee_out
    sys.stderr = tee_err
    try:
        if _wants_argv(main):
            result = main(list(argv))
        else:
            result = main()
    except SystemExit as e:
        code = e.code
        if code == 0 or code is None:
            raise
        number = code if isinstance(code, int) else 1
        text = "".join(parts)
        if not isinstance(code, int):
            text += str(code)
        _record(tool, text, argv, version, home, number)
        raise
    except Exception as e:
        # an uncaught exception is logged as exit_1, then re-raised untouched.
        text = "".join(parts) + "\n" + type(e).__name__ + ": " + str(e)
        _record(tool, text, argv, version, home, 1)
        raise
    finally:
        sys.stdout = tee_out.stream
        sys.stderr = tee_err.stream
    if isinstance(result, int) and not isinstance(result, bool) and result != 0:
        # a non-zero int returned by main is logged, then raised as SystemExit.
        text = "".join(parts)
        _record(tool, text, argv, version, home, result)
        raise SystemExit(result)
    return None


# --- fixtures for autotest ---


ARGV = ["--role", "far"]
ARGV2 = ["--x", "y"]


NOTICE = (
    "NAME      exit_log.py - runs a tool's main(), keeps a copy of what it prints, and logs every non-zero exit (a refusal, a failure, or a non-zero code returned by main) to that tool's block log, then exits with the tool's own code.\n"
    "READS     nothing but what the tool prints while it runs.\n"
    "WRITES    one line per non-zero exit: a sys.exit code, a non-zero int that main returns, or an uncaught exception (logged as exit_1). stdout and stderr are copied into the line's reason; BLOCK LOG FAILED on stderr if that line cannot be written.\n"
    "EXAMPLE   python3 exit_log.py --notice\n"
    "PITFALLS  2026-10-02 every refusal must be logged, or the tools never learn from them: delegate.py refused for weeks without a single line.\n"
)


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--notice":
        sys.stdout.write(NOTICE)
        sys.exit(0)
    else:
        sys.stderr.write("usage: exit_log.py --notice | --autotest\n")
        sys.exit(2)


if __name__ == "__main__":
    main()
