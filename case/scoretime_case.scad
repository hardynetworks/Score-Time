// Score Time LED scoreboard case
// Parametric OpenSCAD model for 3 chained 64x32 P2.5 HUB75 panels + Raspberry Pi 4.
//
// Coordinates (one section): X = along the scoreboard width, Y = height,
// Z = depth. Z = 0 is the outside of the back wall, the panel face is at Z = depth.
// Print every section lying on its back (Z up): no supports needed.
//
// The case is split into 3 sections, one per panel, so each part is about
// 165 x 85 x 58 mm and fits a 350 x 350 mm bed easily. Panels butt directly
// against each other, so the section seams sit exactly behind the panel seams.
//
// Choose what to render with `part` (also settable from the command line:
//   openscad -D 'part="left"' -o left.stl scoretime_case.scad )

part = "assembly"; // assembly | exploded | left | middle | right | pin | zero_adapter | middle_with_board | back_view
board = "pi4";      // board shown in previews: pi4 | zero2

/* ---------- Panel (MEASURE AND UPDATE) ---------- */
panel_w = 160;          // panel width, from the drawing
panel_h = 80;           // panel height, from the drawing
panel_t = 14.5;         // panel thickness incl. back frame, from the drawing
panel_gap = 0.2;        // extra pitch per panel so panels can butt without binding
panel_clr = 0.4;        // clearance between panel and top/bottom/end walls

// Panel mounting holes (brass M3 inserts on the back), measured from panel centre.
// BEST GUESS from the photo: please measure your panel.
panel_holes = [[-60, -30], [60, -30], [-60, 30], [60, 30]];

/* ---------- Shell ---------- */
wall = 2.4;             // top / bottom / end walls
back_t = 3;             // back wall
joint_t = 3;            // internal wall at each section seam
cavity = 40;            // room behind the panel for the Pi, HAT and wiring

/* ---------- Panel screw tubes ---------- */
// The panel is screwed from the back: a screwdriver goes through the tube,
// and an M3 x 8 screw goes through the tube's end cap into the panel insert.
tube_od = 10;
tube_bore = 6.6;        // fits an M3 screw head and a screwdriver
tube_cap = 2.5;         // end cap the screw head bears on
m3_clear = 3.4;

/* ---------- Section joints ---------- */
joint_frame = 12;       // solid band at top and bottom of each joint wall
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

/* ---------- Power and buttons (right section end wall) ---------- */
dc_jack_d = 11;         // panel-mount 5.5 x 2.1 mm DC jack (common hole size 11-12 mm)
button_d = 12;          // 12 mm momentary push button (Wi-Fi reset)
cable_slot = [22, 9];   // back-wall cable slot in the right section

/* ---------- Vents and wall mount ---------- */
vent_w = 2.5;
vent_pitch = 6;
keyhole_big = 9;
keyhole_small = 4.5;
keyhole_len = 10;

$fn = 40;

/* ---------- Derived ---------- */
pitch = panel_w + panel_gap;
depth = back_t + cavity + panel_t;
H = panel_h + 2 * panel_clr + 2 * wall;
end_extra = wall + panel_clr;
panel_z = depth - panel_t;      // panel back plane

function sec_w(t) = (t == "middle") ? pitch : pitch + end_extra;
function has_left_end(t) = t == "left";
function has_right_end(t) = t == "right";
function panel_cx(t) = (t == "left") ? end_extra + pitch / 2 : pitch / 2;

/* ---------- Helpers ---------- */
module slot2d(len, w) {
    hull() { translate([-len / 2 + w / 2, 0]) circle(d = w); translate([len / 2 - w / 2, 0]) circle(d = w); }
}

module screw_tube_solid(x, y) {
    translate([x, y, 0]) cylinder(d = tube_od, h = panel_z);
}
module screw_tube_hole(x, y) {
    translate([x, y, -1]) cylinder(d = tube_bore, h = panel_z - tube_cap + 1);
    translate([x, y, -1]) cylinder(d = m3_clear, h = panel_z + 2);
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
module joint_holes(x0) {
    for (yy = [wall + joint_frame / 2, H - wall - joint_frame / 2]) {
        for (zz = [back_t + 8, panel_z - 8])
            translate([x0 - 1, yy, zz]) rotate([0, 90, 0]) cylinder(d = m3_clear, h = joint_t + 2);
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
                // panel pocket (removes joint walls in the panel zone)
                translate([pl, wall, panel_z]) cube([pr - pl, H - 2 * wall, panel_t + 1]);
            }
            // panel screw tubes
            for (p = panel_holes) screw_tube_solid(pcx + p[0], pcy + p[1]);
            // Pi standoffs
            if (t == "middle")
                for (h = pi_holes)
                    translate([pcx - pi_w / 2 + h[0], pcy - pi_h / 2 + h[1], 0])
                        cylinder(d = pi_standoff_od, h = back_t + pi_standoff_h);
            // keyhole bosses
            if (t != "middle") keyhole_boss(pcx, H - 14);
        }

        for (p = panel_holes) screw_tube_hole(pcx + p[0], pcy + p[1]);

        if (t == "middle")
            for (h = pi_holes)
                translate([pcx - pi_w / 2 + h[0], pcy - pi_h / 2 + h[1], 1.2])
                    cylinder(d = pi_screw_hole, h = back_t + pi_standoff_h);

        // joints
        if (!has_left_end(t))  { joint_window(0);           joint_holes(0); }
        if (!has_right_end(t)) { joint_window(w - joint_t); joint_holes(w - joint_t); }

        // vents: bottom and top walls (convection), and back wall
        vents_xz(xl + 22, xr - 22, 0, wall);
        vents_xz(xl + 22, xr - 22, H - wall, wall);
        if (t == "middle") vents_back(pcx, pcy, 62, 34);
        else               vents_back(pcx, pcy + 1, 70, 30);

        // wall-mount keyholes (left and right sections)
        if (t != "middle") keyhole_cut(pcx, H - 14);

        // power inlet + button on the right end wall, cable slot on the back
        if (t == "right") {
            translate([w - wall - 1, pcy - 14, back_t + cavity / 2]) rotate([0, 90, 0]) cylinder(d = dc_jack_d, h = wall + 2);
            translate([w - wall - 1, pcy + 14, back_t + cavity / 2]) rotate([0, 90, 0]) cylinder(d = button_d, h = wall + 2);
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

module assembly(explode = 0) {
    xs = [0, sec_w("left") + explode, sec_w("left") + sec_w("middle") + 2 * explode];
    types = ["left", "middle", "right"];
    for (i = [0 : 2]) translate([xs[i], 0, 0]) {
        color([0.85, 0.85, 0.88]) section(types[i]);
        translate([panel_cx(types[i]) - panel_w / 2, H / 2 - panel_h / 2, panel_z + explode * 0.8]) panel_dummy();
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
if (part == "zero_adapter") zero_adapter();
if (part == "middle_with_board") {    // preview: middle section with the chosen board, no panel
    color([0.85, 0.85, 0.88]) section("middle");
    translate([panel_cx("middle") - pi_w / 2, H / 2 - pi_h / 2, back_t + pi_standoff_h]) {
        if (board == "pi4") pi_dummy();
        else { color([0.9, 0.5, 0.1]) zero_adapter(); translate([zero_x, zero_y, adapter_t + adapter_standoff_h]) zero_dummy(); }
    }
}
