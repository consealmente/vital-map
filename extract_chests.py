#!/usr/bin/env python3
"""Extract chest actors from Fortnite v44.00 via the public FN Api asset service.
Run: python3 extract_chests.py
Requires Python 3 and curl. Resumes from a checkpoint; no API key required.
Outputs raw Unreal coordinates, not screenshot pixel positions.
Only main-grid cells and two observed chest actor classes are supported here.
Other classes and external data layers require validation before calling this complete.
"""
import json, pathlib, re, subprocess, time, urllib.parse

BASE = "https://prod.fn-api.cc"
ROOT = "FortniteGame/Plugins/GameFeatures/Vega_Map/Content/Maps/Vega_Terrain"
EXPECTED = "++Fortnite+Release-44.00-CL-61084164"
CHECKPOINT = pathlib.Path("chest-extraction-checkpoint.json")
OUTPUT = pathlib.Path("chests-gamefiles.json")
TYPES = {"AlwaysSpawn_NormalChest_C": "always_spawn_normal", "Tiered_Chest_Athena_C": "regular"}
last = 0.0

def get(endpoint, **params):
    global last
    url = BASE + endpoint + ("?" + urllib.parse.urlencode(params) if params else "")
    # 2 requests/s, below the documented ~240/min limit.
    time.sleep(max(0, .5 - (time.monotonic() - last)))
    last = time.monotonic()
    return json.loads(subprocess.check_output(["curl", "-fsSL", "--max-time", "90", url]))

def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)

def version():
    s = get("/v1/status")
    v = s["dataset"]["version"]
    if v != EXPECTED:
        raise RuntimeError("Unexpected game version: " + v)
    return v

def extract_cell(cell):
    data = get("/v1/assets/json", path=ROOT + "/_Generated_/" + cell)
    by_name = {}
    for obj in data:
        by_name.setdefault(obj.get("Name"), []).append(obj)
    found, unresolved = [], []
    for actor in data:
        typ = actor.get("Type", "")
        if typ not in TYPES:
            continue
        name = actor["Name"]
        root = actor.get("Properties", {}).get("RootComponent") or {}
        root_name = root.get("ObjectName", "").split(".")[-1].rstrip("'")
        matches = [obj for obj in by_name.get(root_name, []) if name in str(obj.get("Outer", {}))]
        props = matches[0].get("Properties", {}) if len(matches) == 1 else {}
        pos = props.get("RelativeLocation")
        if not isinstance(pos, dict) or not all(isinstance(pos.get(k), (int, float)) for k in ("X","Y","Z")) or props.get("AttachParent"):
            unresolved.append({"actor": name, "cell": cell, "type": typ})
            continue
        found.append({"actor":name,"cell":cell,"class":typ,"type":TYPES[typ],
                      "x":pos["X"],"y":pos["Y"],"z":pos["Z"]})
    return {"chests":found,"unresolved":unresolved}

def main():
    v = version()
    level = get("/v1/assets/json", path=ROOT)
    cells = set()
    for obj in level:
        if obj.get("Type") != "WorldPartitionRuntimeCellDataHashSet": continue
        if obj.get("Properties", {}).get("GridName") != "MainGrid": continue
        name = obj["Outer"]["ObjectName"].split(".")[-1].rstrip("'")
        if re.fullmatch(r"[A-Z0-9]+", name): cells.add(name)
    cells = sorted(cells)
    if not cells: raise RuntimeError("No main-grid cells found")
    state = json.loads(CHECKPOINT.read_text()) if CHECKPOINT.exists() else {"version":v,"cells":{}}
    if state["version"] != v: raise RuntimeError("Checkpoint version mismatch")
    for cell in cells:
        if cell in state["cells"]: continue
        try:
            result = extract_cell(cell)
        except Exception as e:
            print("Stopped at", cell, str(e), flush=True)
            print("Rerun to resume; no failed cell is marked complete.")
            break
        state["cells"][cell] = result
        write(CHECKPOINT, state)
        print(f"{len(state['cells'])}/{len(cells)} cells; {len(result['chests'])} chest actors in {cell}", flush=True)
    version()
    processed = [state["cells"][c] for c in cells if c in state["cells"]]
    chests = {x["actor"]:x for r in processed for x in r["chests"]}
    unresolved = [x for r in processed for x in r["unresolved"]]
    write(OUTPUT, {"version":v,"source":"FN Api /v1/assets/json, parsed Fortnite game files",
          "scope":"MainGrid, two validated actor classes only; no external layers",
          "mainGridCells":len(cells),"processedCells":len(processed),
          "mainGridScanComplete":len(processed)==len(cells),
          "camera":{"orthoWidth":299926,"worldOffset":{"x":8500,"y":508}},
          "chests":list(chests.values()),"unresolved":unresolved})
    print("Wrote", OUTPUT, len(chests), "chest actors;", len(unresolved), "unresolved")

if __name__ == "__main__":
    main()
