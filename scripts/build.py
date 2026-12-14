"""Build a local visual review pack from an editable request."""
import argparse
import csv
import json
import re
import tempfile
from pathlib import Path

import cadquery as cq
from components import piping, vessel


def validate(parts, step):
    remaining = cq.importers.importStep(str(step)).solids().vals()
    report = {}
    for tag, (_,shape,_) in parts.items():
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


def build(data, folder):
    if data["units"]!="mm" or not data["source"] or not isinstance(data["assumptions"],list):
        raise ValueError("Specify units, source and assumptions")
    parts = {}
    assembly = cq.Assembly(name="Review")
    def add(tag,kind,shape,note):
        if not re.fullmatch(r"[A-Za-z0-9_-]+",tag) or tag in parts:
            raise ValueError(f"Invalid or duplicate tag {tag}")
        shape = shape.clean()
        if len(shape.Solids())!=1 or not shape.isValid() or shape.Volume()<=0:
            raise ValueError(tag)
        parts[tag] = (kind,shape,note)
        assembly.add(shape,name=tag)
    {"piping":piping,"vessel":vessel}[data["type"]](data,add)
    step = folder/"model.step"
    assembly.export(str(step))
    report = dict(step=validate(parts,step),source=data["source"],assumptions=data["assumptions"],
                  clashes="not_run",engineering="not_evaluated")
    (folder/"validation.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    (folder/"input.json").write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")
    colors = {"Cuerpo":"#84abc8","Cabezal":"#6296bd","Silleta":"#beaff2","Tubo":"#84cdf0",
              "valve":"#ffaa58","Internos":"#feca75","union":"#beaff2"}
    meshes = []
    with (folder/"parts.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["tag","family","description"])
        for tag,(kind,shape,note) in parts.items():
            writer.writerow([tag,kind,note])
            points,faces = shape.tessellate(.15,.23)
            meshes.append(dict(tag=tag,kind=kind,color=colors.get(kind,"#56dbbd"),note=note,
                               vertices=[[round(x,4) for x in v.toTuple()] for v in points],faces=faces))
    template = Path(__file__).with_name("viewer.html.in").read_text(encoding="utf-8")
    status = " · ".join([data["source"],*data["assumptions"]])
    values = {"__MESH__":meshes,"__STATUS__":status}
    def encode(match):
        return json.dumps(values[match.group()],separators=(",",":")).replace("<",r"\u003c")
    html = re.sub("__MESH__|__STATUS__",encode,template)
    (folder/"index.html").write_text(html,encoding="utf-8")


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
        build(data,path)
        path.rename(args.out)
    print(args.out/"index.html")
