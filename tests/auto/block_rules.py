"""Self-tests of public/bin/block_rules.py: python3 tests/run.py block_rules"""
import subprocess


def _autotest():
    failures = 0

    # Test 1
    try:
        h1 = block_id("Bash", {"a": 1, "b": 2})
        h2 = block_id("Bash", {"b": 2, "a": 1})
        h3 = block_id("Read", {"a": 1, "b": 2})
        assert h1 == h2, f"block_id mismatch: {h1} != {h2}"
        assert len(h1) == 16, f"length {len(h1)}"
        assert h1 != h3, f"block_id collision: {h1}"
        blk = make_block("Bash", "r", {"c": "ls"}, "no", "2026-09-26T00:00:00", "abc", SPEC_RC, "live")
        expected_keys = ["kind", "id", "time", "tool", "rule", "input", "reason", "tool_version", "replay", "source"]
        assert list(blk.keys()) == expected_keys, f"keys {list(blk.keys())}"
        try:
            make_block("", "r", {}, "", "t", None, None, "s")
            assert False, "empty tool did not raise"
        except ValueError:
            pass
        try:
            make_block("g", "r", {}, "", "t", None, {"argv": ["x"], "blocked_if": {"rc": 1, "stdout_contains": "d"}}, "s")
            assert False, "two-key blocked_if did not raise"
        except ValueError:
            pass
        assert check_replay(SPEC_OUT) == "", f"SPEC_OUT invalid: {check_replay(SPEC_OUT)}"
        assert check_replay({"argv": [], "blocked_if": {"rc": 1}}) != "", "empty argv accepted"
        print("PASS 1: block_id / make_block / check_replay")
    except Exception as e:
        print(f"FAIL 1: expected id-order/keys/ValueError, got {e}")
        failures += 1

    # Test 2
    try:
        assert judge(SPEC_RC, True, 5, "") == "reproduced", f"got {judge(SPEC_RC, True, 5, '')}"
        assert judge(SPEC_RC, True, 0, "") == "no_longer_reproduced", f"got {judge(SPEC_RC, True, 0, '')}"
        assert judge(SPEC_RC, True, 1, "") == "not_replayable", f"got {judge(SPEC_RC, True, 1, '')}"
        assert judge(SPEC_RC, False, 0, "") == "not_replayable", f"got {judge(SPEC_RC, False, 0, '')}"
        assert judge(SPEC_OUT, True, 0, "a deny b") == "reproduced", f"got {judge(SPEC_OUT, True, 0, 'a deny b')}"
        assert judge(SPEC_OUT, True, 0, "") == "no_longer_reproduced", f"got {judge(SPEC_OUT, True, 0, '')}"
        assert judge(SPEC_OUT, True, 2, "") == "not_replayable", f"got {judge(SPEC_OUT, True, 2, '')}"
        print("PASS 2: judge all seven cases")
    except Exception as e:
        print(f"FAIL 2: expected outcomes reproduced/no_longer_reproduced/not_replayable, got {e}")
        failures += 1

    # Test 3
    try:
        records, bad = parse_lines(LINES)
        assert len(records) == 2, f"expected 2 records, got {len(records)}"
        assert records[0]["kind"] == "block", f"first kind {records[0].get('kind')}"
        assert records[1]["kind"] == "replay", f"second kind {records[1].get('kind')}"
        assert bad == 3, f"expected bad=3, got {bad}"
        print("PASS 3: parse_lines 2 records, bad=3")
    except Exception as e:
        print(f"FAIL 3: expected 2 records and bad=3, got {e}")
        failures += 1

    # Test 4
    try:
        lt = latest(RECORDS)
        assert list(lt.keys()) == ["A", "B"], f"keys {list(lt.keys())}"
        assert lt["A"]["count"] == 2, f"count {lt['A']['count']}"
        assert lt["A"]["outcome"] == "no_longer_reproduced", f"outcome {lt['A']['outcome']}"
        assert lt["A"]["replayed_at"] == "t5", f"replayed_at {lt['A']['replayed_at']}"
        assert lt["A"]["block"]["time"] == "t1", f"block time {lt['A']['block']['time']}"
        assert lt["B"]["outcome"] == "never_replayed", f"B outcome {lt['B']['outcome']}"
        assert lt["B"]["replayed_at"] is None, f"B replayed_at {lt['B']['replayed_at']}"
        s = summary(RECORDS)
        expected_summary = {"reproduced": 0, "no_longer_reproduced": 1, "not_replayable": 0, "never_replayed": 1}
        assert s == expected_summary, f"summary {s}"
        assert is_duplicate(RECORDS, B("A", "t3")) is True, "should be duplicate"
        assert is_duplicate(RECORDS, B("A", "t9")) is False, "should not be duplicate"
        print("PASS 4: latest / summary / is_duplicate")
    except Exception as e:
        print(f"FAIL 4: expected A/B states and summary counts, got {e}")
        failures += 1

    # Test 5
    try:
        try:
            make_replay("A", "t", None, "maybe", 0, "")
            assert False, "invalid outcome did not raise"
        except ValueError:
            pass
        r = make_replay("A", "t", None, "reproduced", 5, "x" * 400)
        assert len(r["detail"]) == 300, f"detail len {len(r['detail'])}"
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--notice"], capture_output=True, text=True)
        assert p.returncode == 0, f"notice rc={p.returncode}"
        assert p.stdout.startswith("NAME      block_rules.py"), f"notice stdout starts with {p.stdout[:40]!r}"
        p2 = subprocess.run([sys.executable, os.path.abspath(__file__)], capture_output=True, text=True)
        assert p2.returncode == 2, f"no-arg rc={p2.returncode}"
        assert p2.stdout == _USAGE, f"no-arg stdout={p2.stdout!r}"
        print("PASS 5: make_replay / subprocess notice and usage")
    except Exception as e:
        print(f"FAIL 5: expected ValueError, detail=300, subprocess codes 0/2, got {e}")
        failures += 1

    return failures


ENTRY = _autotest
