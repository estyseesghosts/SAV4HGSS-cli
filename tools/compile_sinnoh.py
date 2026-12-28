"""Resolve Platinum gym script symbols and map entrance coordinates at the reviewed revision."""
import json
import subprocess
import sys
from pathlib import Path

repo = Path(sys.argv[1])
registry = Path(__file__).resolve().parents[1] / "registry"
rules = json.loads((registry / "platinum-us.badge-rules.json").read_text())
if subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip() != rules["source"]["commit"]:
    raise ValueError("Use the pokeplatinum commit in platinum-us.badge-rules.json")


def symbols(name):
    result = {}
    value = -1
    for line in (repo / "generated" / (name + ".txt")).read_text().splitlines():
        key, sep, val = line.partition(" = ")
        value = (int(val) if val.isdecimal() else result[val]) if sep else value + 1
        result[key] = value
    return result


flags = symbols("vars_flags")
maps = symbols("map_headers")
items = symbols("items")
trainers = symbols("trainers")
gyms = []
for rule in rules["rules"]:
    gym = rule["badge"]
    folder = Path(rule["source"]["file"]).parent.name
    on, off, work = [], [], {}
    for effect in rule["effects"]:
        match effect["op"]:
            case "trainer.defeat":
                on.append(flags["TRAINER_DEFEATED_FLAGS_START"] + trainers[effect["trainer"]])
            case "flag.set":
                on.append(flags[effect["flag"]])
            case "flag.clear":
                off.append(flags[effect["flag"]])
            case "var.set":
                work[flags[effect["var"]] - flags["VARS_START"]] = int(effect["value"])
            case "badge.give":
                assert effect["badge"] == gym["symbol"]
            case _:
                raise ValueError(effect)
    reward = rule["conditionalReward"]
    gyms.append(dict(leader=gym["leader"], badge=gym["id"], map=maps["MAP_HEADER_" + folder.upper()],
                     set=on, clear=off, work=work, tm=items[reward["item"]], received=flags[reward["receivedFlag"]]))

warps = {}
for name, index in maps.items():
    if index >= maps["MAP_HEADER_COUNT"]:
        continue
    folder = name.removeprefix("MAP_HEADER_").lower()
    path = repo / "res/field/maps" / folder / "events.json"
    if path.exists():
        points = [[e["x"], e["z"]] for e in json.loads(path.read_text()).get("warp_events", [])]
        if points:
            warps[folder] = dict(map=index, points=points)
output = dict(commit=rules["source"]["commit"], gyms=gyms, warps=warps)
(registry / "sinnoh.json").write_text(json.dumps(output, separators=(",", ":")) + "\n")
print(len(warps), "maps,", sum(len(m["points"]) for m in warps.values()), "warps")
