"""Editable review geometry. All inputs are millimetres."""
import math
import cadquery as cq

V = cq.Vector
X, Y, Z = V(1,0,0), V(0,1,0), V(0,0,1)


def cylinder(point, axis, radius, length):
    return cq.Solid.makeCylinder(radius, length, point, axis)


def hexagon(p, axis, flats, length):
    plane = cq.Plane(origin=p, normal=axis)
    return cq.Workplane(plane).polygon(6, flats/math.cos(math.pi/6)).extrude(length).val()


def fitting(center, directions, spec, bore):
    kind = spec["kind"]
    arm = spec["half"]
    radius = spec["radius"]
    d = directions[0]
    if radius <= bore or arm <= 0:
        raise ValueError("Invalid fitting dimensions")
    if kind in ("elbow", "tee"):
        if len(directions) != (2 if kind == "elbow" else 3):
            raise ValueError("Wrong branch count")
        dots = sorted(round(a.dot(b), 6) for i,a in enumerate(directions) for b in directions[:i])
        if dots != ([0] if kind=="elbow" else [-1,0,0]):
            raise ValueError("Expected orthogonal branches")
        if kind=="tee":
            branch = next(u for u in directions if all(u.dot(v)>-0.99 for v in directions))
            run = next(u for u in directions if abs(u.dot(branch))<0.1)
            body = cylinder(center-run*arm,run,radius,2*arm).fuse(cylinder(center,branch,radius,arm))
            hole = cylinder(center-run*arm,run,bore,2*arm).fuse(cylinder(center,branch,bore,arm))
            for u in directions:
                body = body.fuse(cylinder(center+u*(arm-spec["band"]),u,spec["band_radius"],spec["band"]))
            return body.cut(hole)
        # Make the rounded corner in a consistent local frame.
        axis = next(d.cross(e).normalized() for e in directions if abs(d.dot(e))<0.1)
        plane = cq.Plane(origin=center, xDir=d, normal=axis)
        body = cq.Solid.makeSphere(radius, angleDegrees1=-90)
        hole = cq.Solid.makeSphere(bore, angleDegrees1=-90)
        for direction in directions:
            u = V(direction.dot(d), direction.dot(plane.yDir), 0)
            body = body.fuse(cylinder(V(),u,radius,arm),
                             cylinder(u*(arm-spec["band"]),u,spec["band_radius"],spec["band"]))
            hole = hole.fuse(cylinder(V(),u,bore,arm+1))
        return body.cut(hole).moved(plane.location)
    if len(directions)!=2 or directions[1].dot(d)>-0.999999:
        raise ValueError("Inline fitting needs two opposed ports")
    base = center-d*arm
    body = cylinder(base,d,radius,2*arm)
    if kind=="union":
        width = spec["nut_length"]
        body = body.fuse(hexagon(center-d*(width/2),d,spec["flats"],width))
    elif kind=="valve":
        stem = V(*spec["stem"]).normalized()
        if abs(stem.dot(d))>1e-6:
            raise ValueError("Valve stem must be perpendicular")
        hub = cylinder(center-d*(arm*.55),d,spec["body_radius"],arm*1.1)
        height = spec["height"]
        shaft = cylinder(center,stem,radius*.35,height)
        plane = cq.Plane(origin=center+stem*height, xDir=d, normal=stem)
        length = spec["lever"]
        lever = cq.Workplane(plane).center(length*.35,0).box(length,radius*.8,radius*.4).val()
        body = body.fuse(hub,shaft,lever)
    else:
        raise ValueError(kind)
    return body.cut(cylinder(base,d,bore,2*arm))


def piping(data, add):
    nodes = data["nodes"]
    library = data["library"]
    ports = {name:[] for name in nodes}
    outer = data["od"]/2
    bore = outer-data["wall"]
    if not 0 < bore < outer:
        raise ValueError("Invalid pipe wall")
    for tag,a,b in data["runs"]:
        p,q = (V(*nodes[key]["xyz"]) for key in (a,b))
        d = (q-p).normalized()
        ports[a].append(d)
        ports[b].append(-d)
        start,end = (library[nodes[key]["component"]]["half"] for key in (a,b))
        length = (q-p).Length-start-end
        if length<=0:
            raise ValueError(tag)
        base = p+d*start
        tube = cylinder(base,d,outer,length).cut(cylinder(base,d,bore,length))
        add(tag,"Tubo",tube,f"{a} → {b} · {length:g} mm visibles")
    for name,node in nodes.items():
        spec = library[node["component"]]
        if spec["kind"]=="interface":
            continue
        center = V(*node["xyz"])
        add(name,spec["kind"],fitting(center,ports[name],spec,bore),node["component"])


def head(radius, depth, lip):
    points = [(lip+depth*math.sin(i*math.pi/48),radius*math.cos(i*math.pi/48)) for i in range(1,25)]
    return (cq.Workplane("XY").moveTo(0,0).lineTo(0,radius).lineTo(lip,radius)
            .spline(points,includeCurrent=True).close().revolve(360,(0,0),(1,0)).val())


def vessel(data, add):
    radius = data["id"]/2
    wall, length, lip = data["wall"], data["length"], data["lip"]
    if min(radius,wall,length,lip)<=0:
        raise ValueError("Positive dimensions required")
    outside = radius+wall
    inner = cylinder(V(),X,radius,length)
    shell = cylinder(V(),X,outside,length).cut(inner)
    cap = head(outside,radius/2+wall,lip).cut(head(radius,radius/2,lip))
    add("Left","Cabezal",cap.rotate(V(),Z,180),"2:1")
    add("Right","Cabezal",cap.translate(X*length),"2:1")
    for nozzle in data["nozzles"]:
        spec = data["library"][nozzle["component"]]
        angle = math.radians(nozzle["angle"])
        d = Z*math.cos(angle)-Y*math.sin(angle)
        p = X*nozzle["x"]
        r = spec["od"]/2
        h = nozzle["projection"]
        t = spec["flange_thickness"]
        if not (r<p.x<length-r and h>outside+t and 0<spec["wall"]<r<spec["flange_od"]/2):
            raise ValueError(nozzle["tag"])
        neck = cylinder(p,d,r,h)
        shell = shell.cut(neck)
        disk = cylinder(p+d*(h-t),d,spec["flange_od"]/2,t)
        body = neck.cut(inner).fuse(disk).cut(cylinder(p,d,r-spec["wall"],h+1))
        if nozzle.get("blind"):
            body = body.fuse(cylinder(p+d*h,d,spec["flange_od"]/2,t))
        add(nozzle["tag"],"Boquilla",body,nozzle["component"])
    add("Shell","Cuerpo",shell,f"DI {radius*2:g} mm")
    for tag,x,width,height in data.get("saddles",[]):
        block = cq.Solid.makeBox(width,1.5*radius,height-radius*.55,V(x-width/2,-.75*radius,-height))
        add(tag,"Silleta",block.cut(cylinder(V(),X,outside,length)),"Perfil simplificado")
    for tag,x,thickness in data.get("plates",[]):
        add(tag,"Internos",cylinder(X*x,X,radius,thickness),"Placa esquemática")
