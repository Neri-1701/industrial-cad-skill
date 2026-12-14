"""Self-test: builds the examples and sweeps fitting orientations through a STEP round trip.

    python scripts/selftest.py
"""
import itertools
import json
import sys
import tempfile
from pathlib import Path

import cadquery as cq

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from build import build, validate  # noqa: E402
from components import V, X, Y, Z, faces, fitting  # noqa: E402

AXES = [X, -X, Y, -Y, Z, -Z]
FAR = V(-12345.6, 9876.5, 4321.0)  # Far from the origin, where OCCT booleans are touchy.
THREADED = {"elbow": {"kind": "elbow", "half": 33, "radius": 16, "band": 12, "band_radius": 18.3},
            "tee": {"kind": "tee", "half": 33, "radius": 16, "band": 12, "band_radius": 18.3}}
WELDED = {"elbow": {"kind": "elbow", "bend_radius": 152.4},
          "elbow45": {"kind": "elbow", "bend_radius": 152.4},
          "tee": {"kind": "tee", "half": 105}}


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
    roundtrip(parts)
    return count


def examples():
    for path in sorted((HERE.parent/"examples").glob("*.json")):
        with tempfile.TemporaryDirectory() as tmp:
            report = build(json.loads(path.read_text(encoding="utf-8")), Path(tmp))
        if report["clashes"]:
            raise AssertionError(f"{path.name}: unexpected clashes {report['clashes']}")
        print(f"ok  {path.name}: {len(report['step'])} sólidos")


if __name__ == "__main__":
    examples()
    print(f"ok  barrido de orientaciones: {sweep()} accesorios con viaje redondo STEP")
