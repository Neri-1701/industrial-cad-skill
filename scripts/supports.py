"""Run-mounted U-bolt assemblies. Local X follows the pipe, Z points up."""
import math

import cadquery as cq

V = cq.Vector
X, Y, Z = V(1, 0, 0), V(0, 1, 0), V(0, 0, 1)


def box(x, y, z, dx, dy, dz):
    return cq.Solid.makeBox(dx, dy, dz, V(x, y, z))


def support(item, spec, origin, axis, radius, length, add):
    tag = item["tag"]
    station = item["station"]
    up = V(*item.get("up", [0, 0, 1]))
    if up.Length < 1e-8 or abs(axis.dot(up.normalized())) > 1e-6:
        raise ValueError(f"{tag}: up must be perpendicular to the run")
    frame = cq.Plane(origin=origin + axis * station, xDir=axis, normal=up)
    leg, t, span = spec["leg"], spec["thickness"], spec["span"]
    width, pad, arc = spec["wear_length"], spec["wear_wall"], spec["wear_angle"]
    rod, hole = spec["rod_diameter"], spec["hole_diameter"]
    washer, wt = spec["washer_od"], spec["washer_thickness"]
    flats, nut, tail = spec["nut_flats"], spec["nut_height"], spec["tail"]
    offset = spec.get("offset", 0)
    end = spec.get("end_plate", 0)
    gusset = spec.get("gusset", 0)
    seat = radius + pad
    bend = seat + rod / 2
    clearance = max(washer / 2, flats / math.sqrt(3))
    if not (0 < arc <= 180 and 0 < rod < hole < min(washer, flats)
            and min(width, pad, t, wt, nut, tail) > 0 and leg/2-t > clearance
            and span/2-abs(offset) > bend+clearance and bend > clearance
            and (not end or end >= leg) and 0 <= gusset <= leg-t):
        raise ValueError(f"{tag}: invalid support dimensions or insufficient clearance")
    reach = max(width/2, leg/2+gusset, end/2)
    if not reach <= station <= length-reach:
        raise ValueError(f"{tag}: support exceeds visible straight pipe")

    def emit(name, family, shape, description, **meta):
        add(f"{tag}-{name}", family, shape.moved(frame.location), description, group=tag, **meta)

    # Annular sectors, each centred on its contact point with the rod or seat.
    profile = (cq.Workplane("XY").moveTo(-width/2, radius)
               .rect(width, pad, centered=False).revolve(arc, (0, 0), (1, 0)).val())
    for name, angle in (("TOP", 90), ("BOTTOM", -90)):
        emit(name, "wear_plate", profile.rotate(V(), X, angle-arc/2),
             f"R{radius:g} x {pad:g} x {width:g}, {arc:g} deg", length=width)

    y0 = offset-span/2
    angle = box(-leg/2, y0, -seat-t, leg, span, t).fuse(
        box(leg/2-t, y0, -seat-leg, t, span, leg-t))
    depth = seat+t+wt+nut+tail
    path = (cq.Workplane("YZ").moveTo(-bend, -depth).lineTo(-bend, 0)
            .threePointArc((0, bend), (bend, 0)).lineTo(bend, -depth).wire())
    bolt = (cq.Workplane("XY", origin=(0, -bend, -depth)).circle(rod/2)
            .sweep(path).val())
    emit("U", "u_bolt", bolt, f"D{rod:g}, pitch {2*bend:g}, leg {depth:g}",
         length=2*depth+math.pi*bend)
    for side, y in (("L", -bend), ("R", bend)):
        center = Y*y-Z*(seat+t)
        angle = angle.cut(cq.Solid.makeCylinder(hole/2, t+2, center-Z, Z))
        plane = cq.Workplane("XY", origin=center.toTuple())
        ring = plane.circle(washer/2).circle(rod/2).extrude(-wt).val()
        emit("W"+side, "washer", ring, f"{washer:g} x {wt:g}, D{rod:g}")
        fastener = (plane.workplane(offset=-wt).polygon(6, 2*flats/math.sqrt(3))
                    .circle(rod/2).extrude(-nut).val())
        emit("N"+side, "nut", fastener, f"AF{flats:g} x {nut:g}, D{rod:g}")
    emit("L", "angle", angle, f"L{leg:g} x {t:g}, holes D{hole:g}, pitch {2*bend:g}",
         length=span)
    if end:
        y = y0+span if offset >= 0 else y0-t
        emit("END", "end_plate", box(-end/2, y, -seat-(leg+end)/2, end, t, end),
             f"{end:g} x {end:g} x {t:g}")
    if gusset:
        emit("G", "gusset", box(leg/2, offset-t/2, -seat-t-gusset, gusset, t, gusset),
             f"{gusset:g} x {gusset:g} x {t:g}")
