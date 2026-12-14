"""Build a local visual review pack from an editable request."""
import argparse
import csv
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path

import cadquery as cq
from components import piping, vessel

STEEL = 7.85e-6  # kg/mm3, used when the request gives no density


def validate(parts, step):
    remaining = cq.importers.importStep(str(step)).solids().vals()
    report = {}
    for tag, part in parts.items():
        shape = part["shape"]
        solid = min(remaining,key=lambda item:(shape.Center()-item.Center()).Length)
        remaining.remove(solid)
        shift = (solid.Center()-shape.Center()).Length
        delta = abs(solid.Volume()/shape.Volume()-1)
        if not solid.isValid() or shift>0.01 or delta>1e-5:
            raise ValueError(f"STEP mismatch {tag}: {shift}, {delta}")
        report[tag] = dict(center_error_mm=shift,relative_volume_error=delta)
    if remaining:
        raise ValueError("Unexpected STEP solids")
    return report


def clashes(parts, tolerance):
    """Pairs of solids sharing more than `tolerance` mm3. Touching faces are not clashes."""
    items = [(tag,part["shape"],part["shape"].BoundingBox()) for tag,part in parts.items()]
    found = []
    for i,(a,sa,ba) in enumerate(items):
        for b,sb,bb in items[i+1:]:
            if (ba.xmin>bb.xmax or bb.xmin>ba.xmax or ba.ymin>bb.ymax or bb.ymin>ba.ymax
                    or ba.zmin>bb.zmax or bb.zmin>ba.zmax):
                continue
            volume = sa.intersect(sb).Volume()
            if volume>tolerance:
                found.append(dict(a=a,b=b,volume_mm3=round(volume,1)))
    return found


def build(data, folder):
    if data["units"]!="mm" or not data["source"] or not isinstance(data["assumptions"],list):
        raise ValueError("Specify units, source and assumptions")
    parts = {}
    assembly = cq.Assembly(name="Review")
    def add(tag,kind,shape,note,**meta):
        if not re.fullmatch(r"[A-Za-z0-9_-]+",tag) or tag in parts:
            raise ValueError(f"Invalid or duplicate tag {tag}")
        shape = shape.clean()
        if len(shape.Solids())!=1 or not shape.isValid() or shape.Volume()<=0:
            raise ValueError(f"{tag}: geometry is not a single valid solid")
        parts[tag] = dict(kind=kind,shape=shape,note=note,**meta)
        assembly.add(shape,name=tag)
    {"piping":piping,"vessel":vessel}[data["type"]](data,add)
    step = folder/"model.step"
    assembly.export(str(step))
    check = data.get("clash_check",True)
    report = dict(step=validate(parts,step),source=data["source"],assumptions=data["assumptions"],
                  clashes=clashes(parts,data.get("clash_tolerance",1.0)) if check else "not_run",
                  engineering="not_evaluated")
    (folder/"validation.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    (folder/"input.json").write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")
    density = data.get("density",STEEL)
    colors = {"Cuerpo":"#84abc8","Cabezal":"#6296bd","Silleta":"#beaff2","Tubo":"#84cdf0",
              "valve":"#ffaa58","Internos":"#feca75","union":"#beaff2","elbow":"#6296bd",
              "tee":"#56dbbd","reducer":"#feca75","flange_joint":"#beaff2","coupling":"#beaff2",
              "plug":"#f2a7c3","flange":"#beaff2"}
    colors.update(angle="#e5a758", wear_plate="#53cfc2", u_bolt="#ff8276",
                  nut="#d6dce8", washer="#a8b4ca", end_plate="#e5a758",
                  gusset="#e5a758", gasket="#eb8496", stud="#b5c3d9")
    meshes = []
    bom = defaultdict(lambda:dict(count=0,length=0.0,mass=0.0))
    with (folder/"parts.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["tag","family","description","pipe","length_mm","x","y","z","volume_mm3","mass_kg"])
        for tag,part in parts.items():
            shape,kind,note = part["shape"],part["kind"],part["note"]
            center = shape.Center()
            mass = shape.Volume()*density
            length = part.get("length","")
            writer.writerow([tag,kind,note,part.get("pipe",""),f"{length:.1f}" if length!="" else "",
                             *(f"{v:.1f}" for v in center.toTuple()),f"{shape.Volume():.0f}",f"{mass:.2f}"])
            key = (kind,part.get("pipe") or note)
            bom[key]["count"] += 1
            bom[key]["length"] += length or 0
            bom[key]["mass"] += mass
            points,faces = shape.tessellate(.15,.23)
            meshes.append(dict(tag=tag,group=part.get("group"),kind=kind,color=colors.get(kind,"#56dbbd"),note=note,
                               vertices=[[round(x,4) for x in v.toTuple()] for v in points],faces=faces))
    with (folder/"bom.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["family","item","count","length_m","mass_kg"])
        for (kind,item),row in sorted(bom.items()):
            writer.writerow([kind,item,row["count"],f"{row['length']/1000:.3f}" if row["length"] else "",
                             f"{row['mass']:.1f}"])
    template = Path(__file__).with_name("viewer.html.in").read_text(encoding="utf-8")
    status = " · ".join([data["source"],*data["assumptions"]])
    values = {"__MESH__":meshes,"__STATUS__":status}
    def encode(match):
        return json.dumps(values[match.group()],separators=(",",":")).replace("<",r"<")
    html = re.sub("__MESH__|__STATUS__",encode,template)
    (folder/"index.html").write_text(html,encoding="utf-8")
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input",type=Path)
    parser.add_argument("--out",required=True,type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    if args.out.exists():
        raise FileExistsError(args.out)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        path = Path(tmp)/"review"
        path.mkdir()
        report = build(data,path)
        path.rename(args.out)
    if isinstance(report["clashes"],list) and report["clashes"]:
        print(f"Interferencias: {len(report['clashes'])} (ver validation.json)")
    print(args.out/"index.html")
