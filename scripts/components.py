"""Editable review geometry. All inputs are millimetres."""
import math
from supports import support
import cadquery as cq

V = cq.Vector
X, Y, Z = V(1,0,0), V(0,1,0), V(0,0,1)
INLINE = ("union","valve","coupling","reducer","flange_joint")


def cylinder(point, axis, radius, length):
    return cq.Solid.makeCylinder(radius, length, point, axis)


def cone(point, axis, r1, r2, length):
    return cq.Solid.makeCone(r1, r2, length, point, axis)


def hexagon(p, axis, flats, length):
    plane = cq.Plane(origin=p, normal=axis)
    return cq.Workplane(plane).polygon(6, flats/math.cos(math.pi/6)).extrude(length).val()


def deflection(a, b):
    """Deflection of a bend whose ports point along a and b (0 = straight)."""
    return math.pi-math.acos(max(-1.0,min(1.0,a.dot(b))))


def faces(spec, directions):
    """Centre-to-face distance for every port, in the order of directions."""
    kind = spec["kind"]
    if kind=="interface":
        return [spec.get("half",0)]*len(directions)
    if kind=="elbow" and "bend_radius" in spec:
        return [spec["bend_radius"]*math.tan(deflection(*directions)/2)]*2
    if kind=="reducer":
        return [spec["length"]/2]*2
    if kind=="tee" and len(directions)==3:
        branch = tee_branch(directions)
        return [spec.get("branch_half",spec["half"]) if d is branch else spec["half"] for d in directions]
    return [spec["half"]]*len(directions)


def tee_branch(directions):
    for u in directions:
        if all(abs(u.dot(v))<1e-6 for v in directions if v is not u):
            return u
    raise ValueError("Expected a straight run and an orthogonal branch")


def bend(center, a, b, outer, bore, radius):
    """Butt-weld elbow swept on its bend radius, between the two tangent points."""
    delta = deflection(a,b)
    if not 1e-3<delta<math.pi-1e-3:
        raise ValueError("Bend angle must be between 0 and 180 degrees")
    t = radius*math.tan(delta/2)
    canon = (cq.Workplane("XZ").center(radius,0).circle(outer).circle(bore)
             .revolve(math.degrees(delta),(-radius,0,0),(-radius,1,0)).val())
    # Canonical frame: start face at (R,0,0), sweep towards +Y about the Z axis.
    end = V(radius*math.cos(delta),radius*math.sin(delta),0)
    if min((f.Center()-end).Length for f in canon.Faces())>1e-3:
        canon = canon.mirror("XZ")
    ydir = -a
    zdir = -(a.cross(b)).normalized()
    xdir = ydir.cross(zdir)
    origin = center-(xdir*radius+ydir*t)
    return canon.moved(cq.Plane(origin=origin, xDir=xdir, normal=zdir).location)


def bolt_pattern(spec, inner, rim):
    """Use an explicit pattern when available, otherwise fit a review pattern."""
    if "holes" in spec:
        return spec["holes"]
    if spec.get("bolts"):
        return dict(count=spec["bolts"], circle=spec["bolt_circle"],
                    hole=1.125*spec["bolt_diameter"])
    return dict(count=8 if rim >= 90 else 4, circle=inner+rim, hole=(rim-inner)/2)


def bolt_offsets(pattern, axis, inner, rim):
    count = pattern["count"]
    circle, hole = pattern["circle"]/2, pattern["hole"]/2
    if (type(count) is not int or count < 2 or not 0 < hole
            or circle-hole <= inner or circle+hole >= rim
            or circle*math.sin(math.pi/count) <= hole):
        raise ValueError("Bolt holes do not fit the flange face")
    frame = cq.Plane(origin=V(), normal=axis)
    clocking = math.radians(pattern.get("clocking", 0))
    for i in range(count):
        angle = 2*math.pi*(i+.5)/count + clocking
        yield (frame.xDir*math.cos(angle) + frame.yDir*math.sin(angle))*circle


def flange_holes(pattern, face, axis, depth, inner, rim):
    return [cylinder(face+offset-axis*0.01, axis, pattern["hole"]/2, depth+0.02)
            for offset in bolt_offsets(pattern, axis, inner, rim)]


def fitting(center, ports, spec, drill=True):
    """ports: list of (direction, outer_radius, bore_radius) pointing out of the node."""
    kind = spec["kind"]
    directions = [d for d,_,_ in ports]
    arms = faces(spec, directions)
    outer = max(r for _,r,_ in ports)
    radius = spec.get("radius", outer)
    d, _, bore = ports[0]
    if any(radius<=b for _,_,b in ports) or min(arms)<=0:
        raise ValueError("Invalid fitting dimensions")
    if kind=="flange":
        # Loose weld-neck flange: the node is the gasket face, the hub points to the pipe.
        if len(ports)!=1:
            raise ValueError("Flange needs exactly one port")
        thick = spec["flange_thickness"]
        if arms[0]<=thick:
            raise ValueError("Flange half must exceed its thickness")
        body = cylinder(center,d,spec["flange_od"]/2,thick).fuse(
            cone(center+d*thick,d,spec.get("hub_radius",radius*1.25),radius,arms[0]-thick))
        if drill:
            inner, rim = max(radius, spec.get("hub_radius",radius*1.25)), spec["flange_od"]/2
            body = body.cut(*flange_holes(bolt_pattern(spec, inner, rim), center, d, thick, inner, rim))
        return body if spec.get("blind") else body.cut(cylinder(center-d,d,bore,arms[0]+2))
    if kind=="plug":
        if len(ports)!=1:
            raise ValueError("Plug needs exactly one port")
        body = cylinder(center-d*arms[0], d, radius, 2*arms[0])
        return body.fuse(hexagon(center-d*arms[0], -d, spec["flats"], spec["head"]))
    if kind=="elbow":
        if len(ports)!=2 or directions[0].dot(directions[1])<-0.999999:
            raise ValueError("Elbow needs two non-opposed ports")
        if "bend_radius" in spec:
            if ports[0][1:]!=ports[1][1:]:
                raise ValueError("Butt-weld elbow joins two equal pipes")
            return bend(center, directions[0], directions[1], radius, bore, spec["bend_radius"])
        # Built in a fixed local frame (first port = +X, bend plane = XY, sphere poles on Z)
        # and then placed, so the result does not depend on the global orientation.
        a, b = directions
        frame = cq.Plane(origin=center, xDir=a, normal=a.cross(b).normalized())
        cos = a.dot(b)
        local = [X, V(cos, math.sqrt(max(0.0,1-cos*cos)), 0)]
        body = cq.Solid.makeSphere(radius, V(), Z, angleDegrees1=-90)
        hole = cq.Solid.makeSphere(bore, V(), Z, angleDegrees1=-90)
        for u,(_,_,b_),arm in zip(local,ports,arms):
            body = body.fuse(cylinder(V(),u,radius,arm))
            if "band" in spec:
                body = body.fuse(cylinder(u*(arm-spec["band"]),u,spec["band_radius"],spec["band"]))
            hole = hole.fuse(cylinder(V(),u,b_,arm+1))
        return body.cut(hole).moved(frame.location)
    if kind=="tee":
        if len(ports)!=3:
            raise ValueError("Tee needs three ports")
        branch = tee_branch(directions)
        run = next(u for u in directions if u is not branch)
        if not any(abs(u.dot(run)+1)<1e-6 for u in directions):
            raise ValueError("Tee run ports must be opposed")
        info = {id(u):(r,b) for u,r,b in ports}
        r_run, b_run = info[id(run)]
        r_branch, b_branch = info[id(branch)]
        run_radius = spec.get("radius", r_run)
        branch_radius = spec.get("branch_radius", spec.get("radius", r_branch))
        arm = spec["half"]
        harm = arms[directions.index(branch)]
        if branch_radius>run_radius+1e-6:
            raise ValueError("Tee branch cannot exceed the run")
        if harm<=run_radius:
            raise ValueError("Tee branch half must exceed the run radius")
        # Fixed local frame: run on X, branch on +Z. Equal-radius cylinders meet in a
        # degenerate curve that breaks after STEP exchange, so near the junction the branch
        # is 4 % slimmer and recovers its full size at `s`, outside the run body; the port
        # face keeps the pipe dimensions.
        s = (run_radius+harm)/2
        def neck(r_full, r_main):
            r_join = min(r_full, r_main*0.96)
            if r_join>=r_full:
                return cylinder(V(),Z,r_full,harm)
            return cylinder(V(),Z,r_join,s).fuse(cylinder(Z*s,Z,r_full,harm-s))
        body = cylinder(-X*arm,X,run_radius,2*arm).fuse(neck(branch_radius,run_radius))
        hole = cylinder(-X*arm,X,b_run,2*arm).fuse(neck(b_branch,b_run))
        if "band" in spec:
            for u,a in ((X,arm),(-X,arm),(Z,harm)):
                body = body.fuse(cylinder(u*(a-spec["band"]),u,spec["band_radius"],spec["band"]))
        return body.cut(hole).moved(cq.Plane(origin=center, xDir=run, normal=branch).location)
    if len(ports)!=2 or directions[1].dot(d)>-0.999999:
        raise ValueError(f"{kind} needs two opposed ports")
    arm = arms[0]
    base = center-d*arm
    if kind=="reducer":
        (_,r1,b1),(_,r2,b2) = ports
        if abs(r1-r2)<1e-6:
            raise ValueError("Reducer joins two different pipes")
        start = center+d*arm
        return cone(start,-d,r1,r2,2*arm).cut(cone(start,-d,b1,b2,2*arm))
    if ports[0][1:]!=ports[1][1:]:
        raise ValueError(f"{kind} joins two equal pipes; use a reducer")
    if kind=="flange_joint":
        gap = spec.get("gap",3)
        thick = spec["flange_thickness"]
        hub = spec.get("hub_radius",radius*1.25)
        if arm<=gap/2+thick:
            raise ValueError("Flange length must exceed gap and thickness")
        body = cylinder(center-d*(gap/2),d,spec.get("gasket_radius",hub),gap)
        for u in (d,-d):
            body = body.fuse(cylinder(center+u*(gap/2),u,spec["flange_od"]/2,thick),
                             cone(center+u*(gap/2+thick),u,hub,radius,arm-gap/2-thick))
        inner, rim = max(radius, hub, spec.get("gasket_radius",hub)), spec["flange_od"]/2
        body = body.cut(*flange_holes(bolt_pattern(spec, inner, rim), center-d*gap/2-d*thick,
                                     d, gap+2*thick, inner, rim))
        return body.cut(cylinder(base,d,bore,2*arm))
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
        body = body.fuse(hub,shaft)
        if "flange_od" in spec:
            t = spec["flange_thickness"]
            for u in (d,-d):
                body = body.fuse(cylinder(center+u*(arm-t),u,spec["flange_od"]/2,t))
            if drill:
                pattern = bolt_pattern(spec, radius, spec["flange_od"]/2)
                tool = flange_holes(pattern, V(), d, t, radius, spec["flange_od"]/2)
                for u in (d,-d):
                    body = body.cut(*(hole.translate(center+u*(arm-t/2)-d*t/2) for hole in tool))
        if "handwheel" in spec:
            wheel = spec["handwheel"]
            body = body.fuse(cylinder(center+stem*height,stem,wheel/2,max(wheel*.06,4)))
        else:
            plane = cq.Plane(origin=center+stem*height, xDir=d, normal=stem)
            length = spec["lever"]
            body = body.fuse(cq.Workplane(plane).center(length*.35,0).box(length,radius*.8,radius*.4).val())
    elif kind!="coupling":
        raise ValueError(kind)
    return body.cut(cylinder(base,d,bore,2*arm))


def pipes(data):
    """Pipe families by name. A request without 'pipes' keeps one default pipe."""
    table = dict(data.get("pipes",{}))
    if "od" in data:
        table.setdefault("default",{"od":data["od"],"wall":data["wall"]})
    for name,p in table.items():
        if not 0<p["wall"]<p["od"]/2:
            raise ValueError(f"Invalid pipe wall {name}")
    return table


def connections(spec, library, directions):
    """Reserve the full stack on each side of a valve or split joint."""
    kind = spec["kind"]
    if kind != "flange_pair" and "mate" not in spec:
        return faces(spec, directions), None
    if kind not in ("valve", "flange_pair") or len(directions) != 2 or directions[0].dot(directions[1]) > -0.999999:
        raise ValueError("Mating flanges require an inline valve or flange_pair")
    mate = library[spec["mate"]]
    if mate["kind"] != "flange" or mate.get("blind") or spec["gap"] <= 0:
        raise ValueError("Expected a weld neck and positive gasket thickness")
    if kind == "valve" and "flange_od" not in spec:
        raise ValueError("Valve requires flanged ends")
    seat = spec["half"] + spec["gap"] if kind == "valve" else spec["gap"]/2
    return [seat + mate["half"]]*2, mate


def joint_hardware(pattern, axis, gasket_radius, rim, hub, gap, backs):
    """Return a centred stud pattern and its solid tools in the joint frame."""
    count = pattern["count"]
    circle = pattern["circle"] / 2
    diameter = pattern["diameter"]
    hole = pattern["hole"] / 2
    length = pattern["length"]
    flats = pattern["nut_flats"]
    height = pattern["nut_height"]
    nut_radius = flats / math.sqrt(3)
    half_stack = gap / 2
    protrusion = (length - gap - sum(backs) - 2*height) / 2
    if (type(count) is not int or count < 2 or height <= 0 or protrusion <= 0
            or not 0 < diameter/2 < hole < flats/2
            or circle-hole <= gasket_radius or circle+hole >= rim
            or circle-nut_radius <= hub or circle+nut_radius > rim
            or circle*math.sin(math.pi/count) <= nut_radius):
        raise ValueError("Bolt pattern, nut clearance or stud length does not fit the flange stack")
    inner, outer = backs
    for offset in bolt_offsets(pattern, axis, max(hub, gasket_radius), rim):
        cutter = cylinder(offset-axis*(inner+half_stack+0.01), axis, hole,
                          inner+gap+outer+0.02)
        start = offset-axis*(inner+half_stack+height+protrusion)
        stud = cylinder(start, axis, diameter/2, length)
        nuts = []
        for direction, back in ((-axis, inner), (axis, outer)):
            seat = offset+direction*(half_stack+back)
            nuts.append(hexagon(seat, direction, flats, height).cut(
                cylinder(seat, direction, diameter/2, height)))
        yield cutter, stud, nuts


def add_stack(name, center, ports, spec, mate, add):
    if ports[0][1:] != ports[1][1:]:
        raise ValueError(f"{name}: mating pipes must match")
    gap = spec["gap"]
    pair = spec["kind"] == "flange_pair"
    radius = spec["gasket_radius"]
    rim = min(mate["flange_od"], spec.get("flange_od", math.inf))/2
    pattern = spec.get("studs")

    pair_holes, valve_holes = [], []
    for i, (axis, outer, bore) in enumerate(ports):
        base = -gap/2 if pair else spec["half"]
        joint_origin = axis*(base+gap/2)
        joint_tag = f"{name}-J{i+1}"
        if not bore < radius <= rim:
            raise ValueError(f"{name}: invalid gasket radius")
        holes = []
        if not pair or i == 0:
            ring = cylinder(V(), axis, radius, gap).cut(cylinder(V(), axis, bore, gap))
            add(f"{name}-G{i+1}", "gasket", ring.translate(center+axis*base),
                f"OD {2*radius:g}, ID {2*bore:g}, t {gap:g}", group=name)
            hub = max(mate.get("hub_radius", outer*1.25), outer)
            backs = (mate["flange_thickness"] if pair else spec["flange_thickness"],
                     mate["flange_thickness"])
            if pattern:
                for j, (cutter, stud, nuts) in enumerate(
                        joint_hardware(pattern, axis, radius, rim, hub, gap, backs), 1):
                    holes.append(cutter.translate(joint_origin))
                    diameter, length = pattern["diameter"], pattern["length"]
                    add(f"{joint_tag}-S{j}", "stud", stud.translate(center+joint_origin),
                        f"D{diameter:g} x {length:g}", group=name, length=length)
                    for k, nut in enumerate(nuts, 1):
                        add(f"{joint_tag}-S{j}-N{k}", "nut", nut.translate(center+joint_origin),
                            f"D{diameter:g}, AF{pattern['nut_flats']:g} x {pattern['nut_height']:g}",
                            group=name)
            else:
                inner = max(hub, radius)
                shared = bolt_pattern(mate, inner, rim)
                holes = flange_holes(shared, axis*(base-backs[0]), axis,
                                     sum(backs)+gap, inner, rim)
            if pair:
                pair_holes = holes
            else:
                valve_holes.extend(holes)
        flange = fitting(V(), [(axis, outer, bore)], mate, drill=False).translate(axis*(base+gap))
        flange_holes = pair_holes if pair else holes
        if flange_holes:
            flange = flange.cut(*flange_holes)
        add(f"{name}-F{i+1}", "flange", flange.translate(center), spec["mate"], group=name)
    return valve_holes


def piping(data, add):
    nodes = data["nodes"]
    library = data["library"]
    table = pipes(data)
    tolerance = data.get("fit_tolerance",0.01)  # mm; drawings round face-to-face chains.
    ports = {name:[] for name in nodes}
    runs = []
    for run in data["runs"]:
        if isinstance(run,dict):
            tag,a,b,pipe = run["tag"],run["from"],run["to"],run.get("pipe","default")
        else:
            tag,a,b = run[:3]
            pipe = run[3] if len(run)>3 else "default"
        if a not in nodes or b not in nodes or pipe not in table:
            raise ValueError(f"Run {tag}: unknown node or pipe")
        p,q = (V(*nodes[key]["xyz"]) for key in (a,b))
        if (q-p).Length<=0:
            raise ValueError(f"Run {tag}: zero length")
        d = (q-p).normalized()
        outer = table[pipe]["od"]/2
        ports[a].append((d,outer,outer-table[pipe]["wall"]))
        ports[b].append((-d,outer,outer-table[pipe]["wall"]))
        runs.append((tag,a,b,pipe,p,q,d,len(ports[a])-1,len(ports[b])-1))
    arms, mates, visible = {}, {}, {}
    if len({run[0] for run in runs}) != len(runs):
        raise ValueError("Duplicate run tag")
    for name,node in nodes.items():
        if not ports[name]:
            raise ValueError(f"Node {name} has no runs")
        try:
            arms[name], mates[name] = connections(library[node["component"]], library, [u for u,_,_ in ports[name]])
        except (ValueError,TypeError,KeyError) as error:
            raise ValueError(f"Node {name}: {error!r}") from None
    for tag,a,b,pipe,p,q,d,ia,ib in runs:
        start,end = arms[a][ia],arms[b][ib]
        length = (q-p).Length-start-end
        if length<-tolerance:
            raise ValueError(f"Run {tag}: fittings overlap by {-length:.1f} mm")
        if length<=tolerance:
            continue  # Fittings made up face to face (within fit_tolerance), no pipe between them.
        outer = table[pipe]["od"]/2
        # Build at the origin and translate: OCCT booleans are more robust near the origin.
        tube = cylinder(V(),d,outer,length).cut(cylinder(V(),d,outer-table[pipe]["wall"],length))
        visible[tag] = (p+d*start, d, outer, length)
        tube = tube.translate(p+d*start)
        add(tag,"Tubo",tube,f"{a} → {b} · {pipe} · {length:g} mm visibles",pipe=pipe,length=length)
    for name,node in nodes.items():
        spec = library[node["component"]]
        center = V(*node["xyz"])
        holes = add_stack(name, center, ports[name], spec, mates[name], add) if mates[name] else []
        if spec["kind"] in ("interface", "flange_pair"):
            continue
        try:
            shape = fitting(V(),ports[name],spec, drill=not holes)
            if holes:
                shape = shape.cut(*holes)
            shape = shape.translate(center)
        except ValueError as error:
            raise ValueError(f"Node {name}: {error}") from None
        add(name,spec["kind"],shape,node["component"], group=name if mates[name] else None)

    support_tags = set(nodes)
    for item in data.get("supports", []):
        if item["tag"] in support_tags:
            raise ValueError(f"Duplicate group {item['tag']}")
        support_tags.add(item["tag"])
        if item["run"] not in visible:
            raise ValueError(f"Support {item['tag']}: expected a visible run")
        support(item, data["support_library"][item["component"]], *visible[item["run"]], add)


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
        rim = spec["flange_od"]/2
        pattern = bolt_pattern(spec, r, rim)
        holes = flange_holes(pattern, p+d*(h-t), d, 2*t if nozzle.get("blind") else t, r, rim)
        add(nozzle["tag"],"Boquilla",body.cut(*holes),nozzle["component"])
    add("Shell","Cuerpo",shell,f"DI {radius*2:g} mm")
    for tag,x,width,height in data.get("saddles",[]):
        block = cq.Solid.makeBox(width,1.5*radius,height-radius*.55,V(x-width/2,-.75*radius,-height))
        add(tag,"Silleta",block.cut(cylinder(V(),X,outside,length)),"Perfil simplificado")
    for tag,x,thickness in data.get("plates",[]):
        add(tag,"Internos",cylinder(X*x,X,radius,thickness),"Placa esquemática")
