package main

import (
	"bytes"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"testing"
	"time"
)

// pictureReader pretends an image file is the monitor. The text recognition is Windows' own on
// Windows and tesseract elsewhere.
type pictureReader struct {
	img *image.Gray
	ocr func(*image.Gray) ([]Word, error)
}

func (p pictureReader) Screens() []image.Rectangle { return []image.Rectangle{p.img.Rect} }
func (p pictureReader) Capture(a image.Rectangle) (*image.Gray, error) {
	out := image.NewGray(image.Rect(0, 0, a.Dx(), a.Dy()))
	for y := 0; y < a.Dy(); y++ {
		copy(out.Pix[y*out.Stride:(y+1)*out.Stride], p.img.Pix[(y+a.Min.Y)*p.img.Stride+a.Min.X:])
	}
	return out, nil
}
func (p pictureReader) Read(g *image.Gray) ([]Word, error) { return p.ocr(g) }

func tesseract(g *image.Gray) ([]Word, error) {
	var in bytes.Buffer
	inv := image.NewGray(g.Rect)
	for i, v := range g.Pix {
		inv.Pix[i] = 255 - v
	}
	png.Encode(&in, inv)
	cmd := exec.Command("tesseract", "-", "-", "--psm", "11", "tsv")
	cmd.Stdin = &in
	out, err := cmd.Output()
	var ws []Word
	for _, l := range strings.Split(string(out), "\n") {
		f := strings.Split(strings.TrimSpace(l), "\t")
		if len(f) < 12 || f[0] != "5" || strings.TrimSpace(f[11]) == "" {
			continue
		}
		n := func(i int) float64 { v, _ := strconv.ParseFloat(f[i], 64); return v }
		ws = append(ws, Word{f[11], n(6), n(7), n(8), n(9)})
	}
	return ws, err
}

func load(t *testing.T, path string) *image.Gray {
	f, err := os.Open(path)
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	src, err := png.Decode(f)
	if err != nil {
		t.Fatal(err)
	}
	b := src.Bounds()
	g := image.NewGray(image.Rect(0, 0, b.Dx(), b.Dy()))
	for y := 0; y < b.Dy(); y++ {
		for x := 0; x < b.Dx(); x++ {
			g.Set(x, y, color.GrayModel.Convert(src.At(b.Min.X+x, b.Min.Y+y)))
		}
	}
	return g
}

func ocrForTest(t *testing.T) func(*image.Gray) ([]Word, error) {
	if runtime.GOOS == "windows" {
		r, err := newReader()
		if err != nil {
			t.Fatal(err)
		}
		if len(r.Screens()) == 0 {
			t.Error("no monitors found")
		} else if g, err := r.Capture(r.Screens()[0]); err != nil || g.Rect.Dx() == 0 {
			t.Error("capture:", err)
		}
		return r.Read
	}
	if _, err := exec.LookPath("tesseract"); err != nil {
		t.Skip("needs Windows or tesseract")
	}
	return tesseract
}

// gridCells is where the launch numbers are: all but the speed's labels stay, every value goes.
func gridCells(ws []Word) []Cell {
	var h HUD
	labels := slices.DeleteFunc(slices.Clone(ws), func(w Word) bool { return strings.ContainsAny(w.Text, "0123456789") })
	for _, l := range labels {
		if strings.EqualFold(l.Text, "BALL") {
			labels = append(labels, Word{"1.0", l.X, l.Y + 2*l.H, l.W, l.H})
		}
	}
	return ParseRight(labels, &h)
}

func TestReadPictures(t *testing.T) {
	ocr := ocrForTest(t)
	want := map[string]HUD{
		"tee":     {Found: true, ToParOK: true, Stroke: 1, ToPin: 433, Hole: 1, Par: 4, HoleYds: 440, Club: "DR", Panel: true},
		"fairway": {Found: true, ToPar: -2, ToParOK: true, Stroke: 2, ToPin: 225.9, Hole: 1, Par: 4, HoleYds: 440, Club: "W3", Panel: true, Speed: 114.6, Carry: 180.9, Total: 208.2},
		"green":   {Found: true, ToPar: 3, ToParOK: true, Stroke: 5, ToPin: 9.9, Hole: 14, Par: 5, HoleYds: 561, Club: "PT", Panel: true, Speed: 23.1, Carry: 9.8, Total: 19.6},
		"putt1":   {Found: true, ToParOK: true, Stroke: 3, ToPin: 2.4, Hole: 2, Par: 3, HoleYds: 165, Club: "PT", Panel: true, Speed: 6.1, Total: 14.2},
		"putt2":   {Found: true, ToPar: -1, ToParOK: true, Stroke: 4, ToPin: 14, Hole: 18, Par: 5, HoleYds: 530, Club: "PT", Panel: true, Speed: 6.1, Total: 14.2},
		"putt3":   {Found: true, ToPar: 12, ToParOK: true, Stroke: 2, ToPin: 5.5, Hole: 11, Par: 4, HoleYds: 402, Club: "PT", Panel: true, Speed: 6.1, Total: 14.2},
	}
	for name, w := range want {
		img := load(t, filepath.Join("testdata", name+".png"))
		start := time.Now()
		h, err := readHUD(pictureReader{img, ocr}, img.Rect, 0, nil, true)
		t.Logf("%s in %v: %+v", name, time.Since(start), h)
		if err != nil || h != w {
			t.Errorf("%s\n got %+v\nwant %+v (%v)", name, h, w, err)
			top, right, club := hudAreas(img.Rect)
			for _, a := range []image.Rectangle{top, right, club} {
				_, ws, _ := readArea(pictureReader{img, ocr}, a, img.Rect.Dy(), 0)
				t.Logf("%q", rows(ws))
			}
		}
	}
	for name, w := range map[string]HUD{
		"bar1": {Stroke: 2, ToPin: 351.2}, "bar2": {Stroke: 2, ToPin: 351.2}, "bar3": {ToPar: -1, Stroke: 3, ToPin: 128.7},
	} {
		img := load(t, filepath.Join("testdata", name+".png"))
		r := pictureReader{img, ocr}
		w.Found, w.ToParOK = true, true
		if h, _, view, err := findHUD(r); err != nil || h != w {
			t.Errorf("%s (view %d)\n got %+v\nwant %+v (%v)", name, view, h, w, err)
		}
		for view := range views {
			top, _, _ := hudAreas(img.Rect)
			_, ws, _ := readArea(r, top, img.Rect.Dy(), view)
			var h HUD
			missed := ParseTop(ws, &h)
			t.Logf("%s view %d found=%v missed=%d %q", name, view, h.Found, len(missed), rows(ws))
		}
	}
	t.Run("SecondLooks", func(t *testing.T) { // each way must read most values by itself
		for way, l := range looks {
			for name, w := range want {
				img := load(t, filepath.Join("testdata", name+".png"))
				r := pictureReader{img, ocr}
				top, right, _ := hudAreas(img.Rect)
				for i, a := range []image.Rectangle{top, right} {
					pic, ws, _ := readArea(r, a, img.Rect.Dy(), 0)
					var got HUD
					var cells []Cell
					if i == 0 { // drop the values, so all of them count as missed
						cells = ParseTop(slices.DeleteFunc(ws, func(w Word) bool { return w.cy() < float64(pic.Rect.Dy())*0.36 }), &got)
					} else if w.Total > 0 {
						cells = gridCells(ws)
					}
					for _, c := range cells {
						if c.Name == "shot" || c.Name == "par" || c.Name == "pin" {
							if way == 0 {
								gs, _ := glyphs(pic, c)
								k := ""
								for _, g := range gs {
									k += string(g.kind)
								}
								for _, height := range spellHeights {
									s := spell(r, pic, c, height)
									v := map[string]string{"shot": fmt.Sprint(w.Stroke), "par": "E"}[c.Name]
									if c.Name == "par" && w.ToPar != 0 {
										v = fmt.Sprintf("%+d", w.ToPar)
									}
									if s != "" && v != "" && s != v {
										t.Errorf("%s %s read as %q, not %q", name, c.Name, s, v)
									}
									t.Logf("spell %.0f %-8s %-5s %-8s %q", height, name, c.Name, k, s)
								}
							}
						}
						s := look(r, pic, c, way)
						t.Logf("%-18s %-8s %-6s %-14q %v", l.name, name, c.Name, s, slices.ContainsFunc(s, func(t string) bool { return got.set(c.Name, t) }))
					}
				}
			}
		}
	})
	// extra pictures to look at by hand
	files, _ := filepath.Glob(filepath.Join(os.Getenv("HUD_PICTURES"), "*.png"))
	if os.Getenv("HUD_PICTURES") != "" {
		for _, f := range files {
			img := load(t, f)
			h, err := readHUD(pictureReader{img, ocr}, img.Rect, 0, nil, true)
			t.Logf("%s: %+v %v", f, h, err)
			top, right, club := hudAreas(img.Rect)
			for _, a := range []image.Rectangle{top, right, club} {
				_, ws, _ := readArea(pictureReader{img, ocr}, a, img.Rect.Dy(), 0)
				t.Logf("   %q", rows(ws))
			}
		}
	}
}
