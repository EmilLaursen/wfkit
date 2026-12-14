import argparse
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def saved_variables(path):
    if path:
        return Path(path)
    wow = os.environ.get("WOW_DIR")
    if not wow:
        raise SystemExit("set WOW_DIR or pass --sv")
    flavor = os.environ.get("WOW_FLAVOR", "_forever_")
    found = glob.glob(os.path.join(wow, flavor, "WTF", "Account", "*", "SavedVariables", "WFKit.lua"))
    if not found:
        raise SystemExit("no WFKit.lua SavedVariables found, /reload in game first")
    return Path(max(found, key=os.path.getmtime))


def load_db(sv):
    out = subprocess.run(["luajit", str(HERE / "svdump.lua"), str(sv)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout).get("WFKitDB", {})


def find_char(db, name):
    found = []
    for guid, snap in db.get("snapshots", {}).items():
        c = snap.get("character") or {}
        if c.get("name", "").lower() == name.lower():
            found.append((snap.get("meta", {}).get("time", 0), guid, snap))
    if not found:
        known = sorted((s.get("character") or {}).get("name", "?") for s in db.get("snapshots", {}).values())
        raise SystemExit(f"no snapshot for {name}, known: {', '.join(known)}")
    _, guid, snap = max(found, key=lambda x: x[0])
    return guid, snap


def game_state(snap):
    binds = {}
    for b in (snap.get("bindings") or {}).get("keys", []):
        for k in ("key1", "key2"):
            if b.get(k):
                binds[b[k]] = b["command"]
    bars, missing = {}, 0
    for a in snap.get("actionBars") or []:
        if a.get("spec"):
            bars[int(a["slot"])] = a["spec"]
        else:
            missing += 1
    if missing:
        raise SystemExit("the snapshot has no slot specs yet, /reload in game with the new WFKit and try again")
    return binds, bars


def lua_string(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def lua_key(k):
    if isinstance(k, int):
        return f"[{k}]"
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k):
        return k
    return f"[{lua_string(k)}]"


def lua_table(entries):
    lines = ["{"]
    for k, v in entries:
        value = "false" if v == "" else lua_string(v)
        lines.append(f"  {lua_key(k)} = {value},")
    lines.append("}")
    return "\n".join(lines)


def binding_order(key):
    parts = key.split("-")
    return (len(parts), parts[-1].zfill(3) if parts[-1].isdigit() else parts[-1], key)


def pull(a):
    db = load_db(saved_variables(a.sv))
    _, snap = find_char(db, a.char)
    name = snap["character"]["name"]
    binds, bars = game_state(snap)
    opts = f"{{ char = {lua_string(name)} }}"
    text = (f"WFKit.Bind({lua_table(sorted(binds.items(), key=lambda kv: binding_order(kv[0])))}, {opts})\n\n"
            f"WFKit.Bars({lua_table(sorted(bars.items()))}, {opts})\n")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    print(f"wrote {len(binds)} bindings and {len(bars)} action slots for {name} to {out}")
    if a.toc:
        toc = Path(a.toc)
        rel = os.path.relpath(out, toc.parent).replace(os.sep, "\\")
        lines = toc.read_text().splitlines()
        if rel not in [l.strip() for l in lines]:
            lines.append(rel)
            toc.write_text("\n".join(lines) + "\n")
            print(f"added {rel} to {toc}")


def config_state(config_dir, name, cls):
    out = subprocess.run(["luajit", str(HERE / "wfconfig.lua"), str(config_dir), name, cls],
                         capture_output=True, text=True)
    if out.returncode:
        raise SystemExit(out.stderr.strip())
    data = json.loads(out.stdout)
    for w in data.get("warnings") or []:
        print(f"config warning: {w}", file=sys.stderr)
    bars = {int(k): v for k, v in (data.get("bars") or {}).items()}
    return data.get("binds") or {}, bars


def verdict(want, game, base):
    if want == game:
        return "same"
    if base is None:
        return "apply" if game == "" else "unmanaged"
    if game == base:
        return "apply"
    if want == base:
        return "drift"
    if game == "":
        return "apply"
    return "conflict"


def status(a):
    db = load_db(saved_variables(a.sv))
    guid, snap = find_char(db, a.char)
    c = snap["character"]
    game_binds, game_bars = game_state(snap)
    want_binds, want_bars = config_state(a.config, c["name"], c.get("class", ""))
    base = (db.get("base") or {}).get(guid) or {}
    base_binds = base.get("binds") or {}
    base_bars = {int(k): v for k, v in (base.get("bars") or {}).items()}
    print(f"{c['name']}, snapshot {snap.get('meta', {}).get('date', '?')}")
    rows = []
    for key, want in want_binds.items():
        v = verdict(want, game_binds.get(key, ""), base_binds.get(key))
        if v != "same":
            rows.append(("bind", key, v, want, game_binds.get(key, "")))
    for slot, want in want_bars.items():
        v = verdict(want, game_bars.get(slot, ""), base_bars.get(slot))
        if v != "same":
            rows.append(("bar", str(slot), v, want, game_bars.get(slot, "")))
    for key, cmd in game_binds.items():
        if key not in want_binds and a.all:
            rows.append(("bind", key, "not in config", "", cmd))
    for slot, sp in game_bars.items():
        if slot not in want_bars and a.all:
            rows.append(("bar", str(slot), "not in config", "", sp))
    if not rows:
        print("config and game agree")
        return
    print(f"{'kind':<5} {'key':<14} {'state':<14} {'config':<32} game")
    for kind, key, v, want, game in sorted(rows, key=lambda r: (r[2], r[0], r[1])):
        print(f"{kind:<5} {key:<14} {v:<14} {want or '-':<32} {game or '-'}")
    print("apply: WFKit sets it at login or /wf binds, /wf bars. drift: changed in game, pull keeps it."
          " unmanaged or conflict: decide, /wf binds force or pull.")


def main():
    p = argparse.ArgumentParser(description="Key bindings and action bars as code: pull the game state, compare")
    p.add_argument("--sv", help="path to WFKit.lua SavedVariables, default from WOW_DIR")
    sub = p.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("pull", help="write a character's current bindings and action bars as a Lua config file")
    pp.add_argument("char")
    pp.add_argument("out", help="Lua file to write, for example WFKitConfig/Chars/Name.lua")
    pp.add_argument("--toc", help="config .toc to add the file to")
    ps = sub.add_parser("status", help="compare config, game and what WFKit last applied")
    ps.add_argument("char")
    ps.add_argument("config", help="config addon folder, for example WFKitConfig")
    ps.add_argument("--all", action="store_true", help="also list game bindings and slots the config does not mention")
    a = p.parse_args()
    {"pull": pull, "status": status}[a.cmd](a)


if __name__ == "__main__":
    main()
