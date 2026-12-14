"""Self-test: builds the examples and sweeps fitting orientations through a STEP round trip.

    python scripts/selftest.py
"""
import csv
import itertools
import json
import sys
import tempfile
from pathlib import Path

import cadquery as cq

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from build import build, validate  # noqa: E402
from components import V, X, Y, Z, bolt_offsets, bolt_pattern, faces, fitting  # noqa: E402

AXES = [X, -X, Y, -Y, Z, -Z]
FAR = V(-12345.6, 9876.5, 4321.0)  # Far from the origin, where OCCT booleans are touchy.
THREADED = {"elbow": {"kind": "elbow", "half": 33, "radius": 16, "band": 12, "band_radius": 18.3},
            "tee": {"kind": "tee", "half": 33, "radius": 16, "band": 12, "band_radius": 18.3}}
WELDED = {"elbow": {"kind": "elbow", "bend_radius": 152.4},
          "elbow45": {"kind": "elbow", "bend_radius": 152.4},
          "tee": {"kind": "tee", "half": 105},
          "flange": {"kind": "flange", "half": 85.9, "flange_od": 254, "flange_thickness": 31.8,
                     "hub_radius": 73, "bolts": 8, "bolt_diameter": 19, "bolt_circle": 200}}


def roundtrip(parts):
    with tempfile.TemporaryDirectory() as tmp:
        step = Path(tmp)/"t.step"
        assembly = cq.Assembly()
        for tag, part in parts.items():
            assembly.add(part["shape"], name=tag)
        assembly.export(str(step))
        validate(parts, step)


def check_ports(tag, shape, center, ports, spec):
    for (d, r, _), arm in zip(ports, faces(spec, [p[0] for p in ports])):
        target = center+d*arm
        face = min(shape.Faces(), key=lambda f: (f.Center()-target).Length)
        if (face.Center()-target).Length > 0.05 or abs(abs(face.normalAt(face.Center()).dot(d))-1) > 1e-4:
            raise AssertionError(f"{tag}: port face misplaced")


def sweep():
    parts, count = {}, 0
    families = [(THREADED, 13.335, 9.425), (WELDED, 57.15, 48.59)]
    for library, outer, bore in families:
        for a, b in itertools.permutations(AXES, 2):
            if abs(a.dot(b)) > 1e-9:
                continue
            cases = [("elbow", [a, b])]
            if "elbow45" in library:
                cases.append(("elbow45", [a, (b-a).normalized()]))
            cases.append(("tee", [a, -a, b]))
            if "flange" in library:
                cases.append(("flange", [a]))
            for name, dirs in cases:
                spec = library[name]
                ports = [(d, outer, bore) for d in dirs]
                center = FAR+V(count*400, 0, 0)
                shape = fitting(V(), ports, spec).translate(center).clean()
                if len(shape.Solids()) != 1 or not shape.isValid():
                    raise AssertionError(f"{name} {dirs}: invalid solid")
                tag = f"F{count}"
                check_ports(tag, shape, center, ports, spec)
                parts[tag] = dict(shape=shape)
                count += 1
    # Equal butt-weld tees, NPS 1/2 to 12 (OD, wall XS, ASME B16.9 centre-to-end).
    for od, wall, half in [(21.3, 3.73, 25.4), (26.7, 3.91, 28.6), (33.4, 4.55, 38.1), (48.3, 5.08, 57.2),
                           (60.3, 5.54, 63.5), (88.9, 7.62, 85.9), (114.3, 8.56, 104.8),
                           (168.3, 10.97, 142.9), (219.1, 12.7, 177.8), (273.1, 15.09, 215.9),
                           (323.9, 17.48, 254.0)]:
        r = od/2
        ports = [(X, r, r-wall), (-X, r, r-wall), (Y, r, r-wall)]
        spec = {"kind": "tee", "half": half}
        center = FAR+V(count*400, 0, 0)
        shape = fitting(V(), ports, spec).translate(center).clean()
        check_ports(f"T{od}", shape, center, ports, spec)
        parts[f"F{count}"] = dict(shape=shape)
        count += 1
    roundtrip(parts)
    return count


def check_drilling():
    spec = {"kind": "flange", "half": 70, "flange_od": 190, "flange_thickness": 20}
    for fields in ({}, {"holes": {"count": 4, "circle": 148, "hole": 14, "clocking": 15}}):
        for blind in (False, True):
            for axis in (X, -Y, Z):
                config = dict(spec, blind=blind, **fields)
                solid = fitting(V(), [(axis, 45, 40)], config)
                offsets = list(bolt_offsets(bolt_pattern(config, 56.25, 95), axis, 56.25, 95))
                assert len(offsets) == fields.get("holes", {}).get("count", 8)
                assert solid.isValid() and len(solid.Solids()) == 1
                for offset in offsets:
                    for depth in (.01, 10, 19.99):
                        assert not solid.isInside(offset+axis*depth)
                assert solid.isInside(axis*10) == blind


def check_supports(folder, report):
    from supports import support
    with (folder/"parts.csv").open(encoding="utf-8-sig") as stream:
        rows = {r["tag"]: r for r in csv.DictReader(stream)}
    assert len(report["step"]) == 65
    assert [float(rows[k]["length_mm"]) for k in ("P1", "P2", "P3")] == [407, 135.5, 528.5]
    assert float(rows["S2-U"]["y"]) == 1331.5
    assert {k for k in rows if rows[k]["family"] == "gasket"} == {"V-G1", "V-G2", "J-G1"}
    assert sum(r["family"] == "stud" for r in rows.values()) == 12
    assert sum(r["family"] == "nut" and "-J" in r["tag"] for r in rows.values()) == 24
    data = json.loads((folder/"input.json").read_text())
    spec = data["support_library"]["short"]
    for station, up in [(10, Z), (395, Z), (190, Y)]:
        try:
            support({"tag": "S", "station": station, "up": up.toTuple()},
                    spec, V(), Y, 45, 407, None)
        except ValueError:
            continue
        raise AssertionError("Invalid support accepted")


def examples():
    for path in sorted((HERE.parent/"examples").glob("*.json")):
        with tempfile.TemporaryDirectory() as tmp:
            report = build(json.loads(path.read_text(encoding="utf-8")), Path(tmp))
            if path.name == "piping-supports.json":
                check_supports(Path(tmp), report)
        if report["clashes"]:
            raise AssertionError(f"{path.name}: unexpected clashes {report['clashes']}")
        print(f"ok  {path.name}: {len(report['step'])} sólidos")


if __name__ == "__main__":
    check_drilling()
    examples()
    print(f"ok  barrido de orientaciones: {sweep()} accesorios con viaje redondo STEP")
