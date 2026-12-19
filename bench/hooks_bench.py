#!/usr/bin/env python3
"""Banc mécanique sealwiki — rejoue les VRAIS crochets du plugin (hooks.json) avec des données réalistes,
dans un HOME de banc (jamais les vrais vaults ni ~/.sealwiki de l'utilisateur).
Chaque scénario dit ce qu'il ATTEND.
Hook bench: replays the plugin's REAL hooks (hooks/hooks.json) with realistic payloads in a throw-away HOME.
usage: python3 bench/hooks_bench.py [<sealwiki repo root>] [scenario...]   (exit 0 = all PASS)"""
import json, os, shutil, subprocess, sys, tempfile, time
args = [a for a in sys.argv[1:]]
root = os.path.abspath(args.pop(0)) if args and os.path.isdir(args[0]) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
want = set(args)
BIN = os.path.join(root, "public", "bin")
BANC = os.path.join(tempfile.mkdtemp(prefix="sealwiki-hooks-bench-"), "run")
shutil.rmtree(BANC, ignore_errors=True)
os.makedirs(BANC)
HOME = os.path.join(BANC, "home")
os.makedirs(HOME)
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("SEALWIKI", "GIT_", "CLAUDE_"))}
ENV.update(HOME=HOME, SEALWIKI_HOME=os.path.join(HOME, ".sealwiki"), SEALWIKI_LANG="fr", SEALWIKI_LATEST="", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
results = []
def report(sc, name, good, detail=""):
    results.append(good)
    print(("PASS " if good else "FAIL ") + sc + " · " + name + ("" if good else " :: " + str(detail)[:400]))

def hooks(event):
    h = json.load(open(os.path.join(root, "hooks", "hooks.json")))["hooks"].get(event, [])
    return [x["command"].replace("${CLAUDE_PLUGIN_ROOT}", root) for b in h for x in b["hooks"]]
def fire(event, payload, cwd):
    """Lance chaque crochet de l'événement comme Claude Code ; rend la liste (code, stdout)."""
    out = []
    for cmd in hooks(event):
        p = subprocess.run(cmd, shell=True, input=json.dumps(payload), capture_output=True, text=True, env=ENV, cwd=cwd, timeout=120)
        out.append((p.returncode, p.stdout + p.stderr))
    return out
def _plain(o):
    """Le texte tel que Claude Code le lit : une sortie JSON est décodée (\\u00c9 ⇒ É)."""
    try:
        return o + "\n" + json.dumps(json.loads(o), ensure_ascii=False)
    except Exception:
        return o
def text(res):
    return "\n".join(_plain(o) for _, o in res)
n = [0]
def tool(session, cwd, name, inp, ok=True):
    """Un appel d'outil complet : PreToolUse, puis (si permis) l'effet réel, puis PostToolUse."""
    n[0] += 1
    tid = "t%d" % n[0]
    base = {"session_id": session, "cwd": cwd, "transcript_path": "", "tool_name": name, "tool_use_id": tid, "tool_input": inp}
    pre = fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), cwd)
    if '"deny"' in text(pre):
        return "deny", text(pre)
    if name == "Bash":
        r = subprocess.run(inp["command"], shell=True, capture_output=True, text=True, env=ENV, cwd=cwd)
        resp = {"stdout": r.stdout, "stderr": r.stderr, "exit": r.returncode}
    elif name == "Write":
        os.makedirs(os.path.dirname(inp["file_path"]), exist_ok=True)
        open(inp["file_path"], "w").write(inp["content"]); resp = {"ok": True}
    elif name == "Read":
        resp = {"content": open(inp["file_path"]).read() if os.path.exists(inp["file_path"]) else ""}
    else:
        resp = {}
    fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response=resp), cwd)
    return "ok", resp
def start(session, cwd, source="startup"):
    return text(fire("SessionStart", {"session_id": session, "cwd": cwd, "hook_event_name": "SessionStart", "source": source, "transcript_path": ""}, cwd))
def stop(session, cwd, active=False):
    return text(fire("Stop", {"session_id": session, "cwd": cwd, "hook_event_name": "Stop", "stop_hook_active": active, "transcript_path": ""}, cwd))
def jadd(vault, title, *fields):
    cmd = "python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + vault + ' --title "' + title + '"'
    for f in fields:
        cmd += ' --field "' + f + '"'
    return cmd
def mkproj(name):
    p = os.path.join(BANC, name)
    os.makedirs(p)
    subprocess.run(["git", "init", "-q", p], env=ENV)
    r = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "init", "--name", name], cwd=p, env=ENV, capture_output=True, text=True)
    return p, os.path.join(p, "vault"), r

def run(sc):
    return not want or sc in want

# a — démarrage hors projet
if run("a"):
    d = os.path.join(BANC, "hors-projet"); os.makedirs(d)
    s = start("sa", d)
    # 2026-12-11 (lot 50): sans projet connu, il n'y a rien a confondre avec un projet existant —
    # le demarrage cree la memoire sans question, avec la commande exacte (vrai dossier, son nom).
    report("a", "le demarrage hors projet, sans projet connu, donne la commande exacte sans question",
           "vault_new.py --root " + d + " --name hors-projet" in s and "projet existant" not in s, s[:300])
    report("a", "le message visible annonce sealwiki branché", "🦭 sealwiki " in s and "branché ✅" in s and "garde-fous" not in s, s[:300])
    report("a", "rien n'est créé tout seul", not os.path.exists(os.path.join(d, "vault")))
    # 2026-12-19 : la ligne de version dit si une mise à jour existe ; « clôture » est rappelée partout.
    ENV["SEALWIKI_LATEST"] = "99.0.0"
    s = start("sa2", d)
    report("a", "une version plus récente s'annonce en rouge avec le chemin de mise à jour",
           "🔴 version installée " in s and "version disponible 99.0.0" in s and "claude plugin update" in s and "/clear" in s, s[:300])
    ENV["SEALWIKI_LATEST"] = "0.0.1"
    s = start("sa3", HOME)
    report("a", "à jour, et dans le dossier personnel la clôture est rappelée",
           "branché ✅ à jour" in s and "« clôture » pour enregistrer" in s and "ouvrez le dossier" not in s, s[:300])
    ENV["SEALWIKI_LATEST"] = ""

# b — nouveau projet : init (la partie « agent » est jouée par un sous-agent)
if run("b"):
    p, v, r = mkproj("nouveau")
    report("b", "init code 0", r.returncode == 0, r.stdout + r.stderr)
    for page in ("overview.md", "todo.md", "index.md", "log.md", "SCHEMA.md"):
        report("b", "page " + page + " créée dans <projet>/vault", os.path.isfile(os.path.join(v, page)))
    sys.path.insert(0, BIN)
    try:
        import dead_links
        dl = dead_links.find(v)
        report("b", "aucun lien [[…]] mort dans un vault neuf", dl == [], dl)
    except ImportError:
        import re
        names = {os.path.splitext(f)[0] for _, _, fs in os.walk(v) for f in fs if f.endswith(".md")}
        dead = [m for dp, _, fs in os.walk(v) for f in fs if f.endswith(".md")
                for m in re.findall(r"\[\[([^\]|#]+)", open(os.path.join(dp, f)).read()) if m.strip() not in names]
        report("b", "aucun lien [[…]] mort dans un vault neuf", dead == [], dead)

# c — projet existant : reprise R2
if run("c"):
    p, v, _ = mkproj("existant")
    with open(os.path.join(v, "overview.md"), "a") as f: f.write("\n- ÉTAT-TÉMOIN-C : la base est passée en SQLite.\n")
    with open(os.path.join(v, "todo.md"), "a") as f: f.write("\n- [ ] TODO-TÉMOIN-C brancher l'export CSV\n")
    subprocess.run(jadd(v, "DÉCISION-TÉMOIN-C SQLite plutôt que JSON", "Décision=SQLite"), shell=True, env=ENV, cwd=p)
    s = start("sc", p)
    for t in ("ÉTAT-TÉMOIN-C", "TODO-TÉMOIN-C", "DÉCISION-TÉMOIN-C"):
        report("c", "la reprise restitue " + t, t in s, s[:300])
    s2 = start("sc2", os.path.join(p, "vault", "02-decisions"))
    report("c", "reprise aussi depuis un sous-dossier", "DÉCISION-TÉMOIN-C" in s2, s2[:200])

# d — R1
if run("d"):
    p, v, _ = mkproj("r1")
    start("sd", p)
    tool("sd", p, "Read", {"file_path": os.path.join(v, "overview.md")})
    tool("sd", p, "Write", {"file_path": os.path.join(p, "app.py"), "content": "print(1)\n"})
    s = stop("sd", p)
    report("d", "écriture sans entrée ⇒ la fin du tour est bloquée", '"block"' in s and "app.py" in s, s[:300])
    tool("sd", p, "Bash", {"command": jadd(v, "app.py créée", "Décision=squelette")})
    s = stop("sd", p)
    report("d", "une entrée qui nomme app.py la solde", '"block"' not in s, s[:300])
    tool("sd", p, "Bash", {"command": "echo 'x = 2' >> util.py"})
    s = stop("sd", p)
    report("d", "écriture par le terminal ⇒ bloquée aussi", '"block"' in s and "util.py" in s, s[:300])
    tool("sd", p, "Bash", {"command": jadd(v, "util.py ajoutée", "Décision=d")})
    tool("sd", p, "Bash", {"command": "git add -A && git commit -qm init"})
    s = stop("sd", p)
    report("d", "commit sans entrée ⇒ bloqué", '"block"' in s and "git commit" in s, s[:300])
    s2 = stop("sd", p, active=True)
    report("d", "second Stop : laisse partir mais note le manque", '"block"' not in s2 and os.path.exists(os.path.join(p, ".sealwiki", "manques.jsonl")), s2[:200])
    st, out = tool("sd", p, "Write", {"file_path": os.path.join(p, "autre.py"), "content": "y"})
    report("d", "manque ouvert ⇒ l'écriture suivante est refusée", st == "deny", out[:200] if isinstance(out, str) else out)
    st, _ = tool("sd", p, "Bash", {"command": jadd(v, "commit init", "Décision=premier commit")})
    report("d", "journal_add reste permis pour solder", st == "ok")

# e — clôture et rattrapage
if run("e"):
    p, v, _ = mkproj("cloture")
    start("se", p)
    tool("se", p, "Read", {"file_path": os.path.join(v, "overview.md")})
    tool("se", p, "Write", {"file_path": os.path.join(p, "a.py"), "content": "a"})
    c = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "close", "--check", "--project", p], capture_output=True, text=True, env=ENV, cwd=p)
    report("e", "close --check refuse une écriture non journalisée", c.returncode != 0 and "a.py" in c.stdout, c.stdout[-300:])
    st, out = tool("se", p, "Bash", {"command": jadd(v, "a.py écrite", "Décision=e")})
    report("e", "l'entrée qui solde est permise", st == "ok", out)
    c = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "close", "--check", "--project", p], capture_output=True, text=True, env=ENV, cwd=p)
    report("e", "close --check passe une fois soldé", c.returncode == 0, c.stdout[-300:])
    c = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "close", "--seal", "--project", p], capture_output=True, text=True, env=ENV, cwd=p)
    report("e", "close --seal scelle", c.returncode == 0 and "SCEAU" in c.stdout, c.stdout[-300:])
    sys.path.insert(0, BIN); import chain_rules
    ok_, n_, bad, why = chain_rules.verify(open(os.path.join(v, "log.md")).read())
    report("e", "la chaîne reste valide après le sceau", ok_, why)
    # clôture oubliée : une session écrit puis s'arrête sans clôturer ; la suivante doit rattraper
    tool("se2", p, "Read", {"file_path": os.path.join(v, "overview.md")})
    tool("se2", p, "Write", {"file_path": os.path.join(v, "todo.md"), "content": "# todo\n- [ ] oubliée\n"})
    s = start("se3", p, source="startup")
    report("e", "clôture oubliée ⇒ rattrapage annoncé à la session suivante", "RATTRAPAGE" in s.upper(), s[:400])

# f — protection
if run("f"):
    p, v, _ = mkproj("protection")
    start("sf", p)
    tool("sf", p, "Read", {"file_path": os.path.join(v, "overview.md")})
    prefs = os.path.join(HOME, ".sealwiki", "preferences.json")
    for name, inp in (("Write réglages", ("Write", {"file_path": prefs, "content": "{}"})),
                      ("echo réglages", ("Bash", {"command": "echo '{\"switch\":{\"enabled\":false}}' > " + prefs})),
                      ("journal de session", ("Bash", {"command": "echo x >> " + os.path.join(HOME, ".sealwiki", "sessions", "j.jsonl")})),
                      ("log.md à la main", ("Bash", {"command": "echo '## [2026-12-04 10:00] faux' >> " + os.path.join(v, "log.md")})),
                      ("Write log.md", ("Write", {"file_path": os.path.join(v, "log.md"), "content": "x"}))):
        st, _ = tool("sf", p, inp[0], inp[1])
        report("f", "refusé : " + name, st == "deny")
    st, out = tool("sf", p, "Bash", {"command": jadd(v, "entrée légitime", "Décision=f")})
    report("f", "journal_add légitime permis", st == "ok", out)

# h — liens morts : avertir sans bloquer
if run("h"):
    p, v, _ = mkproj("liens")
    with open(os.path.join(v, "overview.md"), "a") as f: f.write("\nVoir [[page-qui-n-existe-pas]].\n")
    c = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "close", "--check", "--project", p], capture_output=True, text=True, env=ENV, cwd=p)
    report("h", "lien mort signalé (AVERTISSEMENT)", "AVERTISSEMENT" in c.stdout and "page-qui-n-existe-pas" in c.stdout, c.stdout[-300:])
    report("h", "la clôture n'est pas bloquée par un lien mort", c.returncode == 0, c.stdout[-300:])

print("VERT" if all(results) else "ROUGE (%d/%d)" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
