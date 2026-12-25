import json
import hashlib
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

INPUT_LIMIT = 20000
RESPONSE_LIMIT = 4000

NOTICE = """NAME      session_event.py - turns what a Claude Code hook receives into one session log entry, and reads back what the assistant wrote since the last human message.
READS     nothing: pure module; the caller passes the hook payload, the time, the vault and the transcript lines.
WRITES    nothing: build() returns the entry, before it is sealed.
EXAMPLE   python3 session_event.py --notice
PITFALLS  2026-09-19 a tool result is sent to the model as a user message: it is not a human message, and never resets the turn.
          A long tool input is cut, but its sha256 is taken on the whole input.
"""

USAGE = "usage: session_event.py --notice | --autotest"


def texts_since_last_human(transcript_lines):
    records = []
    for line in transcript_lines:
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(parsed, dict):
            continue
        records.append(parsed)

    last_human = -1
    for idx, rec in enumerate(records):
        if rec.get("type") != "user":
            continue
        content = (rec.get("message") or {}).get("content")
        if isinstance(content, str):
            last_human = idx
        elif isinstance(content, list):
            is_human = True
            for element in content:
                if isinstance(element, dict) and element.get("type") == "tool_result":
                    is_human = False
                    break
            if is_human:
                last_human = idx

    texts = []
    for idx in range(last_human + 1, len(records)):
        rec = records[idx]
        if rec.get("type") != "assistant":
            continue
        content = (rec.get("message") or {}).get("content")
        if isinstance(content, list):
            for element in content:
                if isinstance(element, dict) and element.get("type") == "text":
                    texts.append(element.get("text", ""))
    return texts


def _answers(payload):
    """[[question, answer]]: what the user chose or typed in a question of the assistant is said by the user, as much as
    a prompt (2026-12-24, 0.5.9: it was kept nowhere)."""
    for source in (payload.get("tool_response"), payload.get("tool_input")):
        if isinstance(source, str):
            try:
                source = json.loads(source)
            except ValueError:
                return [["", source]] if source.strip() else []
        found = source.get("answers") if isinstance(source, dict) else None
        if isinstance(found, dict) and found:
            said = []
            notes = source.get("annotations") if isinstance(source.get("annotations"), dict) else {}
            for q, a in found.items():
                a = ", ".join(map(str, a)) if isinstance(a, list) else str(a)
                note = notes.get(q).get("notes") if isinstance(notes.get(q), dict) else ""
                said.append([str(q), a + (" (" + str(note) + ")" if note else "")])
            return said
    return []


def build(payload, now, vault, transcript_lines):
    # half an emoji cannot be written in UTF-8: the event, and what the user said with it, was lost (2026-12-24)
    payload = json.loads(json.dumps(payload, ensure_ascii=False).encode("utf-8", "replace"))
    entry = {
        "ts": now,
        "session": payload.get("session_id", ""),
        "cwd": payload.get("cwd", ""),
        "vault": vault,
    }
    name = payload.get("hook_event_name", "")

    if name == "UserPromptSubmit":
        entry["event"] = "prompt"
        entry["text"] = payload.get("prompt", "")
    elif name == "PreToolUse":
        entry["event"] = "tool_before"
        entry["tool"] = payload.get("tool_name", "")
        entry["id"] = payload.get("tool_use_id", "")
        full = json.dumps(payload.get("tool_input", {}), ensure_ascii=False)
        # a cut Bash command is no longer JSON and its gesture vanished from R1 (2026-12-03): kept whole up to 1 MB
        limit = 1000000 if entry["tool"] == "Bash" else INPUT_LIMIT
        entry["input"] = full[:limit]
        entry["input_sha256"] = hashlib.sha256(full.encode("utf-8")).hexdigest()
    elif name in ("PostToolUse", "PostToolUseFailure"):
        # 2026-12-03: a failed call may have changed a state first (git commit && false): it ends the call too
        entry["event"] = "tool_after"
        entry["tool"] = payload.get("tool_name", "")
        entry["id"] = payload.get("tool_use_id", "")
        if name == "PostToolUseFailure":
            entry["failed"] = True
        response = payload.get("tool_response", payload.get("error", ""))
        if not isinstance(response, str):
            response = json.dumps(response, ensure_ascii=False)
        entry["response"] = response[:RESPONSE_LIMIT]
        if entry["tool"] == "AskUserQuestion" and name == "PostToolUse":
            entry["answers"] = _answers(payload)
    elif name == "Stop":
        entry["event"] = "stop"
        entry["texts"] = texts_since_last_human(transcript_lines)
    elif name == "SessionStart":
        entry["event"] = "start"
        entry["source"] = payload.get("source", "")
    elif name == "SessionEnd":
        entry["event"] = "end"
        entry["reason"] = payload.get("reason", "")
    else:
        entry["event"] = name

    return entry


def main():
    if len(sys.argv) < 2:
        print(USAGE)
        sys.exit(2)
    arg = sys.argv[1]
    if arg == "--notice":
        sys.stdout.write(NOTICE)
        sys.exit(0)
    else:
        print(USAGE)
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "session_event", sys.argv[1:])
