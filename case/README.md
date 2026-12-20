# Score Time case (3D printable)

Parametric OpenSCAD case for three chained 64x32 P2.5 HUB75 panels, a Raspberry Pi 4 **or** Pi Zero 2 W with the RGB matrix HAT, and the wiring. Edit `scoretime_case.scad`; everything is driven by variables at the top.

![front](previews/front_assembly.png)
![exploded](previews/exploded.png)
![back](previews/back.png)
![feet](previews/feet_side.png)

## How the panels mount: inner frame + outer frame

Each panel gets its own printed **inner frame** (orange in the previews). On the bench, bolt the frame to the back of the panel with 4 x M3 screws into the panel's brass inserts. The panel and frame then drop into the case (the **outer frame**) as one module, and 4 x M3 screws from the back of the case go up through the tubes into heat-set inserts in the frame.

| Inner frame (back side) | Panel + frame module |
|---|---|
| ![](previews/inner_frame.png) | ![](previews/frame_mockup.png) |

Why it's done this way: you line up and bolt each panel to its frame at the bench, where it's easy. The case only has to locate the frame, and you can pull a panel out without touching its screws.

## Parts

| File | Qty | Size (W x H x D, mm) | What it is |
|---|---|---|---|
| `stl/scoretime_case_left.stl` | 1 | 162.8 x 85.4 x 81.1 | Left section, wall-mount keyhole |
| `stl/scoretime_case_middle.stl` | 1 | 160.0 x 85.4 x 81.1 | Middle section, Pi standoffs |
| `stl/scoretime_case_right.stl` | 1 | 162.8 x 85.4 x 81.1 | Right section, power cable pass-through + zip-tie anchor, back cable slot, keyhole |
| `stl/scoretime_case_frame.stl` | 3 | 158 x 78.8 x 10 | Inner frame, one per panel |
| `stl/scoretime_case_foot.stl` | 2 | 18 x 117 x 8 | Optional bolt-on feet for shelf use (stick out 30 mm behind the case) |
| `stl/scoretime_case_pin.stl` | 4 | 4 x 10 | Seam alignment pins (or 4 mm dowel) |
| `stl/scoretime_case_zero_adapter.stl` | 0-1 | 65 x 56 x 6.5 | **Only for a Pi Zero 2 W**: plate that screws onto the Pi 4 standoffs |

Assembled: about 486 x 85 x 81 mm. Every part fits a 350 x 350 mm bed.

**Print settings:** case sections on their back (open side up); inner frames panel-side down (bosses up). No supports. PETG or ASA is better than PLA near warm panels. 3 walls / 20% infill.

## Hardware

- 12 x M3 screws, about 6 mm long, frame to panel (panel inserts are M3)
- 12 x M3 heat-set inserts (short, about 5.7 mm) + 12 x M3 x 10 screws, case to frame
- 8 x M4 heat-set inserts + 8 x M4 x 8 bolts, section to section (4 per seam)
- Feet (optional): 4 x M4 heat-set inserts + 4 x M4 x 12 bolts
- 4 x M2.5 screws for the Pi (+ 4 more with the Zero adapter)

## Assembly

1. **Inserts:** melt the M4 inserts into the pads on the LEFT seam wall of the middle and right sections. Melt the M3 inserts into the 4 bosses of each inner frame.
2. **Join the sections:** pins in the middle holes of each seam, then M4 bolts from inside the left-hand section through its clearance holes into the inserts. Do this before the panels go in.
3. **Pi:** Pi 4 goes straight on the middle section's standoffs. For a Pi Zero 2 W, screw the `zero_adapter` plate onto those standoffs first, then the Zero onto the plate.
4. **Power:** run the 5V brick's cable in through the pass-through on the right end wall, zip-tie it to the anchor for strain relief, then to the HAT and the panels' power leads. Wiring between sections goes through the big windows in the seam walls.
5. **Panels:** bolt each panel to its inner frame (M3 into the brass inserts), lay the module into its section, then from the back drive an M3 x 10 down each tube into the frame's inserts.
6. **Wall:** hang it on two screws using the keyholes. **Shelf:** melt M4 inserts into the 4 holes under the left and right sections and bolt on the two feet (bolt heads sit in the counterbores under each foot). The inserts don't get in the way of wall mounting, so you can switch any time.

## Measurements

| Variable | Value | Source |
|---|---|---|
| `panel_w` x `panel_h` x `panel_t` | 159 x 79.8 x 15.12 | Measured |
| `panel_hole_x` | 16.1 from the side edge, 124.65 c-c | Measured |
| `panel_hole_y` | 64.7 c-c top to bottom, centred (7.55 from each edge) | Measured |
| `panel_pitch` | 160 | 64 px x 2.5 mm, so the pixel spacing stays even across panel seams (about 1 mm gap between panels) |
| `cavity` | 58 | Pi + HAT + cables measured at 50 mm, plus 5 mm standoffs |
| `pi_holes`, `zero_holes` | 58 x 49, 58 x 23 | Official Pi 4 / Zero 2 W drawings |

**Power:** the case assumes an external 5V 8-10A brick, so mains voltage never sits inside printed plastic.

## Re-exporting

```sh
for p in left middle right frame pin zero_adapter; do
  openscad -D "part=\"$p\"" -o stl/scoretime_case_$p.stl scoretime_case.scad
done
```

Preview parts: `assembly`, `exploded`, `back_view`, `frame_mockup`, `middle_with_board` (set `board` to `pi4` or `zero2`).
