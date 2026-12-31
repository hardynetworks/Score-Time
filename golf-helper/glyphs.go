package main

import (
	"image"
	"math"
	"regexp"
	"slices"
	"strings"
)

// Windows' text recognition skips very short text: a lone "2", "-1" or 7' 3". So for those the
// characters are cut apart here, the signs and foot marks are told by their shape, and only
// the digits go to the recognition, set close together and repeated so they look like a word.

type glyph struct {
	image.Rectangle
	kind byte // 'd' digit or letter, '\'' high mark, '-', '+', '.' point, 'u' unit letter
}

// glyphs finds the characters in one value, left to right, and their full height.
func glyphs(img *image.Gray, c Cell) ([]glyph, int) {
	a := image.Rect(int(c.X0), int(c.Y0), int(c.X1), int(c.Y1)).Intersect(img.Rect)
	if a.Empty() {
		return nil, 0
	}
	lo, hi := inkRange(img, a)
	if int(hi)-int(lo) < 60 {
		return nil, 0
	}
	level := uint8((int(lo) + int(hi)) / 2)
	w, h := a.Dx(), a.Dy()
	seen := make([]bool, w*h)
	var out []glyph
	tall := 0
	for i := range seen {
		if seen[i] || img.GrayAt(a.Min.X+i%w, a.Min.Y+i/w).Y <= level {
			continue
		}
		var box image.Rectangle
		n := 0
		seen[i] = true
		for todo := []int{i}; len(todo) > 0; n++ {
			p := todo[len(todo)-1]
			todo = todo[:len(todo)-1]
			x, y := p%w, p/w
			box = box.Union(image.Rect(x, y, x+1, y+1))
			for dy := -1; dy <= 1; dy++ {
				for dx := -1; dx <= 1; dx++ {
					nx, ny := x+dx, y+dy
					if nx < 0 || ny < 0 || nx >= w || ny >= h || seen[ny*w+nx] || img.GrayAt(a.Min.X+nx, a.Min.Y+ny).Y <= level {
						continue
					}
					seen[ny*w+nx] = true
					todo = append(todo, ny*w+nx)
				}
			}
		}
		// cut off at the side: it belongs to the value next door
		if n < 4 || box.Min.X == 0 || box.Max.X == w {
			continue
		}
		out = append(out, glyph{Rectangle: box.Add(a.Min)})
		tall = max(tall, box.Dy())
	}
	if tall < 8 {
		return nil, 0
	}
	top, base := math.MaxInt, 0
	for _, g := range out {
		if g.Dy() > tall*4/5 {
			top, base = min(top, g.Min.Y), max(base, g.Max.Y)
		}
	}
	for i := range out {
		g := &out[i]
		mid := float64(g.Min.Y+g.Max.Y)/2 - float64(top)
		full := float64(base - top)
		switch {
		case g.Dy() > tall*4/5:
			g.kind = 'd'
		case mid < 0.35*full && g.Max.Y < top+int(0.6*full):
			g.kind = '\''
		case g.Max.Y >= base-int(0.12*full) && float64(g.Dy()) < 0.35*full:
			g.kind = '.'
		case g.Max.Y >= base-int(0.12*full):
			g.kind = 'u'
		case g.Dx() > 2*g.Dy():
			g.kind = '-'
		default:
			g.kind = '+'
		}
	}
	slices.SortFunc(out, func(a, b glyph) int { return a.Min.X - b.Min.X })
	return out, tall
}

func inkRange(img *image.Gray, a image.Rectangle) (lo, hi uint8) {
	lo = 255
	for y := a.Min.Y; y < a.Max.Y; y++ {
		for x := a.Min.X; x < a.Max.X; x++ {
			v := img.GrayAt(x, y).Y
			lo, hi = min(lo, v), max(hi, v)
		}
	}
	return lo, hi
}

// digits reads characters as one number, or "" when the repeats don't agree.
func digits(r Reader, img *image.Gray, gs []glyph, tall int, height float64) string {
	if len(gs) == 0 || len(gs) > 5 {
		return ""
	}
	// a row of ones looks like bars to the recognition, but no other digit is that narrow
	if !slices.ContainsFunc(gs, func(g glyph) bool { return float64(g.Dx()) > 0.45*float64(tall) }) {
		return strings.Repeat("1", len(gs))
	}
	times := max(2, (5+len(gs))/len(gs))
	gap := max(2, tall/6)
	pad := tall
	width := 2 * pad
	area := gs[0].Rectangle
	for _, g := range gs {
		width += times * (g.Dx() + gap)
		area = area.Union(g.Rectangle)
	}
	lo, hi := inkRange(img, area)
	out := image.NewGray(image.Rect(0, 0, width, area.Dy()+2*pad))
	for i := range out.Pix {
		out.Pix[i] = 255
	}
	x := pad
	for range times {
		for _, g := range gs {
			for yy := 0; yy < g.Dy(); yy++ {
				for xx := -1; xx <= g.Dx(); xx++ {
					v := float64(img.GrayAt(g.Min.X+xx, g.Min.Y+yy).Y)
					ink := (v - float64(lo) - 0.3*float64(hi-lo)) / (0.5 * float64(hi-lo))
					out.Pix[(pad+g.Min.Y-area.Min.Y+yy)*out.Stride+x+xx] = uint8(255 * (1 - math.Min(1, math.Max(0, ink))))
				}
			}
			x += g.Dx() + gap
		}
	}
	ws, err := r.Read(enlarge(out, height/float64(tall)))
	if err != nil {
		return ""
	}
	s := digitOf.Replace(strings.ReplaceAll(strings.Join(rows(ws), ""), " ", ""))
	if len(s) != times*len(gs) || strings.Trim(s, "0123456789") != "" {
		return ""
	}
	one := s[:len(gs)]
	same := 0
	for i := 0; i < len(s); i += len(gs) {
		if s[i:i+len(gs)] == one {
			same++
		}
	}
	if same*3 < times*2 {
		return ""
	}
	return one
}

var reDecimal = regexp.MustCompile(`^(d{1,3})\.du+$`)

// spell reads a short value: a stroke number, a score to par, a distance or a speed.
func spell(r Reader, img *image.Gray, c Cell, height float64) string {
	gs, tall := glyphs(img, c)
	var full []glyph
	var kinds []byte
	for _, g := range gs {
		kinds = append(kinds, g.kind)
		if g.kind == 'd' {
			full = append(full, g)
		}
	}
	k := string(kinds)
	switch c.Name {
	case "shot":
		if k == "d" || k == "dd" {
			return digits(r, img, full, tall, height)
		}
	case "par":
		switch {
		case k == "d": // only "E" comes without a sign
			return "E"
		case k == "+d" || k == "+dd" || k == "-d" || k == "-dd":
			if d := digits(r, img, full, tall, height); d != "" {
				return k[:1] + d
			}
		}
	case "pin", "speed", "carry", "total":
		if m := reDecimal.FindStringSubmatch(k); m != nil { // 351.2 YDS
			if d := digits(r, img, full, tall, height); d != "" {
				return d[:len(m[1])] + "." + d[len(m[1]):] + "YDS"
			}
			return ""
		}
		feet := strings.IndexByte(k, '\'')
		if feet < 1 || strings.Trim(k[:feet], "d") != "" {
			return ""
		}
		inches := strings.TrimRight(strings.TrimLeft(k[feet:], "'"), "'")
		if strings.Trim(inches, "d") != "" || len(inches) > 2 {
			return ""
		}
		if d := digits(r, img, full, tall, height); d != "" {
			return d[:feet] + "'" + d[feet:]
		}
	}
	return ""
}
