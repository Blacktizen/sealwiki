import os
import sys
import json
import hashlib
import tempfile
import datetime


def page_digest(vault):
    result = {}
    vault = os.path.abspath(vault)
    for dirpath, dirnames, filenames in os.walk(vault):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")
                       and not (dirpath == vault and d == "raw")]
        for fname in filenames:
            if not fname.endswith(".md"):
                continue
            if fname.startswith("."):
                continue
            full = os.path.join(dirpath, fname)
            rel = os.path.relpath(full, vault).replace(os.sep, "/")
            if rel == "log.md":
                continue
            skip = any(p.startswith(".") for p in rel.split("/")[:-1])
            if skip:
                continue
            if rel.split("/")[0] == "raw":
                continue
            with open(full, "rb") as f:
                data = f.read()
            result[rel] = hashlib.sha256(data).hexdigest()
    return result


def seal_path(root):
    return os.path.join(root, ".sealwiki", "cloture.json")


def last_seal(root):
    sp = seal_path(root)
    if not os.path.isfile(sp):
        return None
    try:
        with open(sp, "r") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, dict):
        return None
    if "ts" not in data or "session" not in data or "pages" not in data:
        return None
    return data


def seal(root, vault, session, when):
    pages = page_digest(vault)
    seal_dir = os.path.join(root, ".sealwiki")
    os.makedirs(seal_dir, exist_ok=True)
    target = os.path.join(seal_dir, "cloture.json")
    payload = {"ts": when, "session": session, "pages": pages}
    fd, tmp = tempfile.mkstemp(dir=seal_dir)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f)
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return pages


def changed_pages(root, vault, since):
    current = page_digest(vault)
    sealed = last_seal(root)
    if sealed is not None:
        sealed_pages = sealed["pages"]
        out = set()
        for p in current:
            if p not in sealed_pages or current[p] != sealed_pages[p]:
                out.add(p)
        for p in sealed_pages:
            if p not in current:
                out.add(p)
        return sorted(out)
    if since is None:
        return sorted(current.keys())
    since_dt = datetime.datetime.fromisoformat(since)
    since_dt = since_dt.astimezone().replace(tzinfo=None) if since_dt.tzinfo else since_dt
    vault_abs = os.path.abspath(vault)
    out = []
    for p in current:
        full = os.path.join(vault_abs, p.replace("/", os.sep))
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(full))
        if mtime >= since_dt:
            out.append(p)
    return sorted(out)


def main():
    args = sys.argv[1:]
    if args == ["--notice"]:
        print("NAME: cloture_preuve.py")
        print("READS: vault (.md), .sealwiki/cloture.json")
        print("WRITES: .sealwiki/cloture.json uniquement")
        print("EXAMPLE: --autotest")
        sys.exit(0)
    else:
        sys.stderr.write("usage: cloture_preuve.py --notice | --autotest\n")
        sys.exit(2)


if __name__ == "__main__":
    main()
