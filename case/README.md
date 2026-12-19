# Score Time case (3D printable)

Parametric OpenSCAD case for three chained 64x32 P2.5 HUB75 panels, a Raspberry Pi 4 **or** Pi Zero 2 W with the RGB matrix HAT, and the wiring. Edit `scoretime_case.scad`, everything is driven by variables at the top.

![front](previews/front_assembly.png)
![exploded](previews/exploded.png)
![back](previews/back.png)

| Pi 4 | Pi Zero 2 W (with adapter) |
|---|---|
| ![](previews/middle_pi4.png) | ![](previews/middle_zero2.png) |

## Parts (print 1 of each, plus 4 pins)

| File | Size (W x H x D, mm) | What's in it |
|---|---|---|
| `stl/scoretime_case_left.stl` | 163.0 x 85.6 x 57.5 | Panel 1, wall-mount keyhole |
| `stl/scoretime_case_middle.stl` | 160.2 x 85.6 x 57.5 | Panel 2, Raspberry Pi 4 + HAT standoffs |
| `stl/scoretime_case_right.stl` | 163.0 x 85.6 x 57.5 | Panel 3, DC jack + button on the end wall, back cable slot, keyhole |
| `stl/scoretime_case_pin.stl` | 4 x 10 | Alignment pins (or use 4 mm dowel) |
| `stl/scoretime_case_zero_adapter.stl` | 65 x 56 x 6.5 | **Only for a Pi Zero 2 W**: plate that screws onto the Pi 4 standoffs |

Assembled: about 486 x 86 x 58 mm. Every part fits a 350 x 350 mm bed with lots of room.

**Print settings:** lay each section on its back (the flat side down, open side up). No supports needed. PETG or ASA is better than PLA if it will sit in sun or near the panels' heat. 3 walls / 20% infill is plenty.

## How it goes together

1. Join the sections: put a pin in the middle hole of each seam (top and bottom), then 4 x M3 x 10 bolts + nuts per seam through the joint walls. Do this before mounting panels; the bolts are reached from the open front.
2. Wiring passes between sections through the big windows in the joint walls (HUB75 ribbons and the 5V power leads).
3. Mount the Pi on the middle section's standoffs (M2.5 self-tapping screws or heat-set inserts), HAT on top.
   - **Pi 4:** screws straight onto the 4 standoffs.
   - **Pi Zero 2 W:** screw the `zero_adapter` plate onto the same 4 standoffs (M2.5 x 6, heads sit in the counterbores), then screw the Zero onto the plate's 4 smaller standoffs. Swap back to a Pi 4 any time by removing the plate; the case itself doesn't change.
4. Fit the DC jack and the Wi-Fi reset button in the right end wall.
5. Lay each panel in from the front. From the back, put an M3 x 8 screw down each of the 4 tubes and tighten it into the panel's brass inserts. Panels butt edge to edge, so the case seams hide behind the panel seams.
6. Hang it on two screws using the keyholes, or stand it on a shelf.

## Assumptions (please measure and update)

These are best guesses from the product drawing and photo. Change the variable and re-export.

| Variable | Guess | Why it matters |
|---|---|---|
| `panel_w`, `panel_h`, `panel_t` | 160 x 80 x 14.5 | From the drawing. Check the real thickness including the back bosses |
| `panel_holes` | 4 holes at +/-60, +/-30 mm from panel centre | **Most important to measure.** Positions of the M3 brass inserts on the back |
| `cavity` | 40 mm | Space behind the panels; Pi + HAT stack is about 32 mm |
| `dc_jack_d` | 11 mm | Panel-mount 5.5 x 2.1 jack. Measure the jack's thread |
| `button_d` | 12 mm | 12 mm momentary push button (used for Wi-Fi reset) |
| `pi_holes` | Pi 4 standard 58 x 49 | Matches the official Pi 4 drawing |
| `zero_holes` | Pi Zero standard 58 x 23 | Matches the official Pi Zero 2 W drawing |

**Power:** the case assumes an **external 5V 8-10A power brick** with a barrel plug into the DC jack, so mains voltage never sits inside a printed plastic box. From the jack, run thick (18 AWG or heavier) leads to the HAT's 5V terminal and to each panel's power connector.

## Re-exporting

```sh
openscad -D 'part="left"'   -o stl/scoretime_case_left.stl   scoretime_case.scad
openscad -D 'part="middle"' -o stl/scoretime_case_middle.stl scoretime_case.scad
openscad -D 'part="right"'  -o stl/scoretime_case_right.stl  scoretime_case.scad
openscad -D 'part="pin"'    -o stl/scoretime_case_pin.stl    scoretime_case.scad
openscad -D 'part="zero_adapter"' -o stl/scoretime_case_zero_adapter.stl scoretime_case.scad
```

Other `part` values for previews: `assembly`, `exploded`, `back_view`, `middle_with_board`. Set `board` to `pi4` or `zero2` to choose which board the previews show.
