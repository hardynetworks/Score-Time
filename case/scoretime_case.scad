// Score Time LED scoreboard case
// Parametric OpenSCAD model for 3 chained 64x32 P2.5 HUB75 panels + Raspberry Pi 4.
//
// Coordinates (one section): X = along the scoreboard width, Y = height,
// Z = depth. Z = 0 is the outside of the back wall, the panel face is at Z = depth.
// Print every section lying on its back (Z up): no supports needed.
//
// The case is split into 3 sections, one per panel, so each part is about
// 163 x 85 x 81 mm and fits a 350 x 350 mm bed easily. The section seams sit
// exactly behind the panel seams.
//
// Panel mounting: each panel is bolted to its own printed INNER FRAME on the
// bench (4 short M3 screws into the panel's brass inserts). The panel + frame
// module then drops into the case (the OUTER FRAME) and is held by 4 M3 screws
// from the back of the case into heat-set inserts in the inner frame.
//
// Choose what to render with `part` (also settable from the command line:
//   openscad -D 'part="left"' -o left.stl scoretime_case.scad )

part = "assembly"; // assembly | exploded | left | middle | right | frame | pin | zero_adapter | middle_with_board | foot | frame_mockup | back_view
board = "pi4";
show_feet = true;       // draw the feet in the assembly previews      // board shown in previews: pi4 | zero2

/* ---------- Panel (measured by Cade, 2026-12-20) ---------- */
panel_w = 159;          // measured
panel_h = 79.8;         // measured
panel_t = 15.12;        // measured, incl. the bumps on the back
// Panels sit on a 160 mm pitch (64 px x 2.5 mm) so the pixel spacing stays
// even across the seams; that leaves a ~1 mm gap between 159 mm panels.
panel_pitch = 160;
panel_clr = 0.4;        // clearance between panel and top/bottom/end walls

// Panel mounting holes (brass M3 inserts), measured from the panel's LEFT and BOTTOM edges
// (looking at the back of the panel).
panel_hole_x = [16.1, 16.1 + 124.65];     // measured: 16.1 from the side edge, 124.65 c-c
panel_hole_spacing_y = 64.7;              // measured: 64.7 c-c top to bottom (centred on the panel)
panel_hole_y = [(panel_h - panel_hole_spacing_y) / 2, (panel_h + panel_hole_spacing_y) / 2];
panel_holes = [for (x = panel_hole_x, y = panel_hole_y) [x - panel_w / 2, y - panel_h / 2]];

/* ---------- Inner frame (one per panel) ---------- */
frame_t = 5;            // plate thickness behind the panel
frame_rim = 7;          // width of the outer rim
frame_bar = 12;         // width of the two vertical bars through the panel holes
frame_inset = 0.5;      // frame is this much smaller than the panel on every side
frame_cbore = 6.2;      // counterbore for the M3 screw heads into the panel
frame_cbore_d = 2.5;    // depth of that counterbore
// Points where the inner frame screws to the case, from panel centre.
// They sit on the vertical bars, between the panel holes.
frame_mounts = [for (x = panel_hole_x, y = [-18, 18]) [x - panel_w / 2, y]];
frame_boss_d = 11;
frame_boss_h = 5;       // bosses stick out behind the frame
insert_d = 4.0;         // M3 heat-set insert hole (short M3 x 5.7 insert)
insert_depth = 6;

/* ---------- Shell ---------- */
wall = 2.4;             // top / bottom / end walls
back_t = 3;             // back wall
joint_t = 3;            // internal wall at each section seam
cavity = 58;            // back wall to inner frame: Pi + HAT + cables measured 50 mm, on 5 mm standoffs

/* ---------- Frame screw tubes ---------- */
// The inner frame is screwed from the back: a screwdriver goes through the tube,
// and an M3 x 10 screw goes through the tube's end cap into the frame's insert.
tube_od = 10;
tube_bore = 6.6;        // fits an M3 screw head and a screwdriver
tube_cap = 2.5;         // end cap the screw head bears on
m3_clear = 3.4;

/* ---------- Section joints ---------- */
joint_frame = 12;       // solid band at top and bottom of each joint wall
// Sections bolt together with M4: the LEFT wall of each seam has M4 heat-set
// insert pads, the RIGHT wall has clearance holes for the bolt.
m4_clear = 4.5;
m4_insert_d = 5.6;      // hole for an M4 heat-set insert (check your insert's spec)
m4_insert_len = 8;      // insert pad depth
joint_pad = 14;         // pad length along Z
pin_d = 4;              // alignment pin diameter (print `pin` or use 4 mm dowel)
pin_len = 10;
pin_clr = 0.25;

/* ---------- Raspberry Pi 4 (middle section) ---------- */
pi_w = 85; pi_h = 56;
pi_holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 52.5], [61.5, 52.5]];
pi_standoff_h = 5;
pi_standoff_od = 6;
pi_screw_hole = 2.5;    // M2.5 self-tapping, or melt in a heat-set insert

/* ---------- Pi Zero 2 W adapter (optional) ---------- */
// The case keeps the Pi 4 standoffs. To use a Pi Zero 2 W instead, print
// `zero_adapter`: a flat plate that screws onto the Pi 4 standoffs and
// carries Pi Zero standoffs. Swap boards any time without reprinting the case.
zero_w = 65; zero_h = 30;
zero_holes = [[3.5, 3.5], [61.5, 3.5], [3.5, 26.5], [61.5, 26.5]];
adapter_t = 2.5;
adapter_standoff_h = 4;
m25_clear = 2.8;
m25_head = 5;            // counterbore for M2.5 screw heads

/* ---------- Power (right section) ---------- */
power_pass = [16, 9];   // rounded pass-through in the right end wall for the PSU cable
cable_slot = [22, 9];   // back-wall cable slot in the right section (alternative route)

/* ---------- Feet (optional, for shelf use) ---------- */
// Two bolt-on feet, one under each end section. Each foot uses 2 M4 heat-set
// inserts pressed into pads in the bottom wall and 2 M4 x 12 bolts. The feet
// stick out behind the case so it can't tip backwards, and leave the wall-mount
// keyholes free (just leave the feet off when hanging it).
foot_w = 18;            // width along the scoreboard
foot_h = 8;             // thickness
foot_back = 30;         // how far the foot sticks out behind the case
foot_front = 6;         // and in front of the panels
foot_x = 13;            // foot centre, measured in from each outer end
foot_hole_z = [15, 50]; // bolt positions, measured from the back of the case
foot_pad = [12, 9, 13]; // insert pad size inside the bottom wall (x, y, z)
foot_bolt_head = 8;     // counterbore for the M4 bolt heads
foot_bolt_head_depth = 4;

/* ---------- Vents and wall mount ---------- */
vent_w = 2.5;
vent_pitch = 6;
keyhole_big = 9;
keyhole_small = 4.5;
keyhole_len = 10;

$fn = 40;

/* ---------- Derived ---------- */
pitch = panel_pitch;
module_t = frame_t + panel_t;   // panel + inner frame
depth = back_t + cavity + module_t;
H = panel_h + 2 * panel_clr + 2 * wall;
end_extra = wall + panel_clr;
panel_z = depth - panel_t;      // panel back plane
module_z = depth - module_t;    // inner frame back plane
tube_top = module_z - frame_boss_h;

function sec_w(t) = (t == "middle") ? pitch : pitch + end_extra;
function has_left_end(t) = t == "left";
function has_right_end(t) = t == "right";
function foot_cx(t) = (t == "left") ? foot_x : sec_w(t) - foot_x;
function panel_cx(t) = (t == "left") ? end_extra + pitch / 2 : pitch / 2;

/* ---------- Helpers ---------- */
module slot2d(len, w) {
    hull() { translate([-len / 2 + w / 2, 0]) circle(d = w); translate([len / 2 - w / 2, 0]) circle(d = w); }
}

module screw_tube_solid(x, y) {
    translate([x, y, 0]) cylinder(d = tube_od, h = tube_top);
}
module screw_tube_hole(x, y) {
    translate([x, y, -1]) cylinder(d = tube_bore, h = tube_top - tube_cap + 1);
    translate([x, y, -1]) cylinder(d = m3_clear, h = tube_top + 2);
}

module keyhole_boss(x, y)  { translate([x - 9, y - 10, 0]) cube([18, 22, back_t + 4]); }
module keyhole_cut(x, y) {
    // through-hole
    translate([x, y, -1]) cylinder(d = keyhole_big, h = back_t + 2);
    translate([x, y, -1]) linear_extrude(back_t + 2) translate([0, keyhole_len / 2]) square([keyhole_small, keyhole_len], center = true);
    // pocket for the screw head to slide into
    translate([x, y, back_t - 0.01]) linear_extrude(2.5) hull() { circle(d = keyhole_big); translate([0, keyhole_len]) circle(d = keyhole_big); }
}

// Joint wall features, x0 = outer face of the joint wall
module joint_window(x0) {
    translate([x0 - 1, wall + joint_frame, back_t + 4])
        cube([joint_t + 2, H - 2 * (wall + joint_frame), cavity - 8]);
}
joint_zs = [back_t + 10, tube_top - 10];
// insert pads on the inside of a seam's left wall (x0 = 0)
module joint_pads() {
    for (yy = [wall, H - wall - joint_frame], zz = joint_zs)
        translate([joint_t - 0.01, yy, zz - joint_pad / 2]) cube([m4_insert_len, joint_frame, joint_pad]);
}
module joint_holes(x0, inserts) {
    for (yy = [wall + joint_frame / 2, H - wall - joint_frame / 2]) {
        for (zz = joint_zs)
            if (inserts) translate([x0 - 1, yy, zz]) rotate([0, 90, 0]) cylinder(d = m4_insert_d, h = joint_t + m4_insert_len + 1);
            else         translate([x0 - 1, yy, zz]) rotate([0, 90, 0]) cylinder(d = m4_clear, h = joint_t + 2);
        translate([x0 - 1, yy, back_t + cavity / 2]) rotate([0, 90, 0]) cylinder(d = pin_d + pin_clr * 2, h = joint_t + 2);
    }
}

module vents_xz(x0, x1, y0, ty) {
    // slots through a top/bottom wall, running along Z, behind the panel only
    n = floor((x1 - x0) / vent_pitch);
    off = x0 + ((x1 - x0) - (n - 1) * vent_pitch) / 2;
    for (i = [0 : n - 1])
        translate([off + i * vent_pitch, y0 - 1, back_t + 6])
            translate([-vent_w / 2, 0, 0]) cube([vent_w, ty + 2, cavity - 12]);
}
module vents_back(cx, cy, w, h) {
    n = floor(h / vent_pitch);
    for (i = [0 : n - 1])
        translate([cx, cy - h / 2 + vent_pitch / 2 + i * vent_pitch, -1])
            linear_extrude(back_t + 2) slot2d(w, vent_w);
}

/* ---------- Section ---------- */
module section(t) {
    w = sec_w(t);
    xl = has_left_end(t) ? wall : joint_t;          // inner cavity bounds
    xr = has_right_end(t) ? w - wall : w - joint_t;
    pl = has_left_end(t) ? wall : -1;               // panel pocket bounds
    pr = has_right_end(t) ? w - wall : w + 1;
    pcx = panel_cx(t);
    pcy = H / 2;

    difference() {
        union() {
            difference() {
                cube([w, H, depth]);
                // cavity behind the panel
                translate([xl, wall, back_t]) cube([xr - xl, H - 2 * wall, depth]);
                // panel + inner frame pocket (removes joint walls in this zone)
                translate([pl, wall, module_z]) cube([pr - pl, H - 2 * wall, module_t + 1]);
            }
            // inner-frame screw tubes
            for (p = frame_mounts) screw_tube_solid(pcx + p[0], pcy + p[1]);
            // zip-tie anchor next to the power pass-through
            if (t == "right") translate([w - wall - 22, pcy - 6, back_t - 0.01]) cube([6, 12, 6]);
            // M4 insert pads for the feet (end sections)
            if (t != "middle") for (z = foot_hole_z)
                translate([foot_cx(t) - foot_pad[0] / 2, wall - 0.01, z - foot_pad[2] / 2]) cube([foot_pad[0], foot_pad[1], foot_pad[2]]);
            // M4 insert pads on the left seam wall
            if (!has_left_end(t)) joint_pads();
            // Pi standoffs
            if (t == "middle")
                for (h = pi_holes)
                    translate([pcx - pi_w / 2 + h[0], pcy - pi_h / 2 + h[1], 0])
                        cylinder(d = pi_standoff_od, h = back_t + pi_standoff_h);
            // keyhole bosses
            if (t != "middle") keyhole_boss(pcx, H - 14);
        }

        for (p = frame_mounts) screw_tube_hole(pcx + p[0], pcy + p[1]);

        if (t == "middle")
            for (h = pi_holes)
                translate([pcx - pi_w / 2 + h[0], pcy - pi_h / 2 + h[1], 1.2])
                    cylinder(d = pi_screw_hole, h = back_t + pi_standoff_h);

        // joints
        if (!has_left_end(t))  { joint_window(0);           joint_holes(0, true); }
        if (!has_right_end(t)) { joint_window(w - joint_t); joint_holes(w - joint_t, false); }

        // vents: bottom and top walls (convection), and back wall
        vents_xz(xl + 22, xr - 22, 0, wall);
        vents_xz(xl + 22, xr - 22, H - wall, wall);
        if (t == "middle") vents_back(pcx, pcy, 62, 34);
        else               vents_back(pcx, pcy + 1, 70, 30);

        // foot insert holes, from underneath
        if (t != "middle") for (z = foot_hole_z)
            translate([foot_cx(t), -1, z]) rotate([-90, 0, 0]) cylinder(d = m4_insert_d, h = 1 + wall + foot_pad[1] - 1.5);

        // wall-mount keyholes (left and right sections)
        if (t != "middle") keyhole_cut(pcx, H - 14);

        // power cable pass-through in the right end wall, zip-tie tunnel, cable slot on the back
        if (t == "right") {
            translate([w - wall - 1, pcy, back_t + 4 + power_pass[1] / 2]) rotate([90, 0, 90])
                linear_extrude(wall + 2) slot2d(power_pass[0], power_pass[1]);
            translate([w - wall - 23, pcy - 2, back_t + 1.5]) cube([8, 4, 2.5]);
            translate([pcx, wall + 9, -1]) linear_extrude(back_t + 2) slot2d(cable_slot[0], cable_slot[1]);
        }
    }
}

// Zero adapter, in the Pi 4 board's coordinates (origin = Pi 4 board corner)
zero_x = 0;                          // Zero holes share the Pi 4 hole columns, 13 mm in from the Pi 4 screws
zero_y = (pi_h - zero_h) / 2;
module zero_adapter() {
    difference() {
        union() {
            hull() for (h = pi_holes) translate([h[0], h[1], 0]) cylinder(d = 7, h = adapter_t);
            for (h = zero_holes) translate([zero_x + h[0], zero_y + h[1], 0])
                cylinder(d = pi_standoff_od, h = adapter_t + adapter_standoff_h);
        }
        // screws down into the case's Pi 4 standoffs
        for (h = pi_holes) {
            translate([h[0], h[1], -1]) cylinder(d = m25_clear, h = adapter_t + 2);
            translate([h[0], h[1], adapter_t - 1.2]) cylinder(d = m25_head + 0.6, h = 2);
        }
        // Zero screw holes
        for (h = zero_holes) translate([zero_x + h[0], zero_y + h[1], 0.6])
            cylinder(d = pi_screw_hole, h = adapter_t + adapter_standoff_h);
        // weight / airflow cut-out
        translate([pi_holes[0][0] + 8, pi_holes[0][1] + 8, -1])
            cube([pi_holes[1][0] - pi_holes[0][0] - 16, pi_holes[2][1] - pi_holes[0][1] - 16, adapter_t + 2]);
    }
}

/* ---------- Inner frame ---------- */
// Modelled in the section's panel coordinates: centred on the panel, Z = 0 at the
// frame's back face, the panel sits on top at Z = frame_t. Print it panel side down.
module frame() {
    fw = panel_w - 2 * frame_inset;
    fh = panel_h - 2 * frame_inset;
    difference() {
        union() {
            // rim
            difference() {
                translate([-fw / 2, -fh / 2, 0]) cube([fw, fh, frame_t]);
                translate([-fw / 2 + frame_rim, -fh / 2 + frame_rim, -1]) cube([fw - 2 * frame_rim, fh - 2 * frame_rim, frame_t + 2]);
            }
            // vertical bars through the panel holes, plus a centre rail for stiffness
            for (x = panel_hole_x) translate([x - panel_w / 2 - frame_bar / 2, -fh / 2, 0]) cube([frame_bar, fh, frame_t]);
            translate([-fw / 2, -frame_rim / 2, 0]) cube([fw, frame_rim, frame_t]);
            // solid end plates out to the bars (no thin slots next to the rim)
            translate([-fw / 2, -fh / 2, 0]) cube([panel_hole_x[0] - panel_w / 2 + fw / 2, fh, frame_t]);
            translate([panel_hole_x[1] - panel_w / 2, -fh / 2, 0]) cube([fw / 2 - (panel_hole_x[1] - panel_w / 2), fh, frame_t]);
            // mount bosses behind the frame
            for (m = frame_mounts) translate([m[0], m[1], -frame_boss_h]) cylinder(d = frame_boss_d, h = frame_boss_h + frame_t);
        }
        // panel screws: M3 clearance + counterbore from the back
        for (h = panel_holes) {
            translate([h[0], h[1], -1]) cylinder(d = m3_clear, h = frame_t + 2);
            translate([h[0], h[1], -1]) cylinder(d = frame_cbore, h = frame_cbore_d + 1);
        }
        // heat-set inserts for the screws from the case
        for (m = frame_mounts) translate([m[0], m[1], -frame_boss_h - 1]) cylinder(d = insert_d, h = insert_depth + 1);
        // cable gap in the centre rail for HUB75 / power leads on the panel back
        translate([-25, -frame_rim, -1]) cube([50, 2 * frame_rim, frame_t + 2]);
    }
}

/* ---------- Foot ---------- */
// Modelled lying flat as printed: X = foot width, Y = along the case depth
// (Y = 0 at the back of the case), Z up. The case sits on the top face.
module foot() {
    len = foot_back + depth + foot_front;
    difference() {
        hull() {
            for (yy = [-foot_back + foot_w / 2, depth + foot_front - foot_w / 2])
                translate([0, yy, 0]) cylinder(d = foot_w, h = foot_h);
        }
        for (z = foot_hole_z) {
            translate([0, z, -1]) cylinder(d = m4_clear, h = foot_h + 2);
            translate([0, z, -1]) cylinder(d = foot_bolt_head, h = foot_bolt_head_depth + 1);
        }
    }
}

module pin() {
    cylinder(d = pin_d, h = pin_len - 0.6);
    translate([0, 0, pin_len - 0.6]) cylinder(d1 = pin_d, d2 = pin_d - 1.2, h = 0.6);
}

/* ---------- Preview helpers ---------- */
module panel_dummy() {
    color([0.08, 0.08, 0.08]) cube([panel_w, panel_h, panel_t]);
    // a few lit "pixels" so the face reads as a display
    color([1, 0.55, 0.1]) for (i = [0 : 63], j = [0 : 31])
        if ((i + j * 3) % 11 == 0) translate([1.25 + i * 2.5, 1.25 + j * 2.5, panel_t]) cylinder(d = 1.4, h = 0.3, $fn = 6);
}
module pi_dummy() {
    color([0.1, 0.5, 0.2]) cube([pi_w, pi_h, 1.6]);
    color([0.6, 0.6, 0.6]) translate([pi_w - 21, 2, 1.6]) cube([21, 52, 16]);
    color([0.1, 0.1, 0.5]) translate([0, 0, 13]) cube([65, 56, 1.6]);
}

module zero_dummy() {
    color([0.1, 0.5, 0.2]) cube([zero_w, zero_h, 1.2]);
    color([0.1, 0.1, 0.5]) translate([0, 0, 12]) cube([zero_w, zero_h, 1.6]);
}

module frame_at(t, explode = 0) {
    translate([panel_cx(t), H / 2, module_z + frame_boss_h * 0 + explode * 0.6]) color([0.95, 0.55, 0.15]) frame();
}

module assembly(explode = 0) {
    xs = [0, sec_w("left") + explode, sec_w("left") + sec_w("middle") + 2 * explode];
    types = ["left", "middle", "right"];
    for (i = [0 : 2]) translate([xs[i], 0, 0]) {
        color([0.85, 0.85, 0.88]) section(types[i]);
        frame_at(types[i], explode);
        translate([panel_cx(types[i]) - panel_w / 2, H / 2 - panel_h / 2, panel_z + explode * 1.2]) panel_dummy();
        if (show_feet && types[i] != "middle")
            // foot() is modelled flat; map its Y (depth) onto the case Z and hang it under the bottom wall
            color([0.25, 0.25, 0.28]) translate([foot_cx(types[i]), -explode * 0.5, 0]) multmatrix([[1,0,0,0],[0,0,1,-foot_h],[0,1,0,0]]) foot();
        if (types[i] == "middle")
            translate([panel_cx("middle") - pi_w / 2, H / 2 - pi_h / 2, back_t + pi_standoff_h]) {
                if (board == "pi4") pi_dummy();
                else {
                    color([0.9, 0.5, 0.1]) zero_adapter();
                    translate([zero_x, zero_y, adapter_t + adapter_standoff_h + explode * 0.4]) zero_dummy();
                }
            }
    }
}

// assembly views stand the scoreboard upright, panels facing -Y
if (part == "assembly" || part == "back_view") rotate([90, 0, 0]) assembly(0);
if (part == "exploded")  rotate([90, 0, 0]) assembly(40);
if (part == "left")      section("left");
if (part == "middle")    section("middle");
if (part == "right")     section("right");
if (part == "pin")       pin();
if (part == "frame")     frame();
if (part == "foot")      foot();
if (part == "frame_mockup") {   // panel + inner frame module, seen from behind
    rotate([0, 180, 0]) {
        color([0.95, 0.55, 0.15]) frame();
        translate([-panel_w / 2, -panel_h / 2, frame_t]) panel_dummy();
    }
}
if (part == "zero_adapter") zero_adapter();
if (part == "middle_with_board") {    // preview: middle section with the chosen board, no panel
    color([0.85, 0.85, 0.88]) section("middle");
    translate([panel_cx("middle") - pi_w / 2, H / 2 - pi_h / 2, back_t + pi_standoff_h]) {
        if (board == "pi4") pi_dummy();
        else { color([0.9, 0.5, 0.1]) zero_adapter(); translate([zero_x, zero_y, adapter_t + adapter_standoff_h]) zero_dummy(); }
    }
}
