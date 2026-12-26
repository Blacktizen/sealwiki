#!/usr/bin/env python3
"""hook.py - one process for all the checks of one Claude Code event: hook.py session_log write_guard verrou:pre

Each check is a module played as its own program would be, one after the other, on the same payload (0.6.0; before,
three programs started at every gesture). What they answer is merged into one answer. A check that breaks never
silences the others, and before a gesture it refuses what writes."""
import importlib
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def play(name, text):
    """(what the check answers, what it says on stderr, its exit code)."""
    module, _, word = name.partition(":")
    real = sys.stdin, sys.stdout, sys.stderr, sys.argv
    out, err = io.StringIO(), io.StringIO()
    sys.stdin, sys.stdout, sys.stderr, sys.argv = io.StringIO(text), out, err, [module + ".py"] + word.split()
    code = 0
    try:
        import i18n
        i18n.install()
        main = importlib.import_module(module).main
        if module in ("session_log", "r1_guard"):  # their refusals and troubles are kept
            import exit_log
            exit_log.run(main, module, sys.argv[1:])
        else:
            code = main()
    except SystemExit as stop:
        code = stop.code
    except BaseException as error:  # noqa: B902 - a broken check must not silence the next ones
        err.write(module + " DOWN: " + type(error).__name__ + ": " + str(error) + "\n")
        code = 1
        if word == "pre" or module == "write_guard":
            tool = ""
            try:
                tool = json.loads(text).get("tool_name")
                import verrou_ferme
                out.write(verrou_ferme.pre_error(tool, error) or "")
            except Exception:
                if tool != "Read":
                    out.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                                 "permissionDecisionReason": "sealwiki: " + str(error)}}))
        elif module == "r1_guard" and '"stop_hook_active": true' not in text and '"stop_hook_active":true' not in text:
            out.write(json.dumps({"decision": "block", "reason": "R1 GUARD DOWN: " + str(error)}))
    finally:
        sys.stdin, sys.stdout, sys.stderr, sys.argv = real
    return out.getvalue(), err.getvalue(), code if isinstance(code, int) else int(code is not None)


def merge(answers):
    """One answer: the first refusal before a gesture, every reason to go on at the end of a turn, all the context."""
    refused, reasons, context, rest = None, [], [], {}
    for answer in answers:
        inner = answer.get("hookSpecificOutput") or {}
        if inner.get("permissionDecision") == "deny":
            refused = refused or answer
        if answer.get("decision") == "block":
            reasons.append(str(answer.get("reason", "")))
        if inner.get("additionalContext"):
            context.append(inner["additionalContext"])
        rest.update({k: v for k, v in answer.items() if k != "hookSpecificOutput"})
        rest.setdefault("hookSpecificOutput", {}).update(inner)
    if refused:
        return refused
    if reasons:
        rest["reason"] = "\n\n".join(reasons)
    if context:
        rest["hookSpecificOutput"]["additionalContext"] = "\n\n".join(context)
    if not rest.get("hookSpecificOutput"):
        rest.pop("hookSpecificOutput", None)
    return rest


def main(names):
    text = sys.stdin.read()
    said = ""
    try:
        import memory_copy
        event = json.loads(text)
        memory_copy.at_event(event)  # what git erased is back before anything reads the memory
        if event.get("hook_event_name") == "UserPromptSubmit":
            import i18n
            said = i18n.tr(memory_copy.to_say(event.get("cwd") or ""))
    except Exception as error:
        sys.stderr.write("memory_copy DOWN: " + str(error) + "\n")
    answers, plain, failed = [], [said] if said else [], 0
    for name in names:
        out, err, code = play(name, text)
        sys.stderr.write(err)
        failed = failed or code
        for line in out.splitlines():
            try:
                answer = json.loads(line)
            except ValueError:
                answer = None
            if isinstance(answer, dict):
                answers.append(answer)
            elif line.strip():
                plain.append(line)
    if answers:
        if plain:
            answers.append({"hookSpecificOutput": {"additionalContext": "\n".join(plain)}})
        print(json.dumps(merge(answers), ensure_ascii=False))
        return 0  # Claude Code reads an answer only when the program ends well
    if plain:
        print("\n".join(plain))
    return failed


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
