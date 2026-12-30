package main

import (
	"math"
	"regexp"
	"sort"
	"strconv"
	"strings"
)

// Word is one piece of text on the screen and where it is.
type Word struct {
	Text       string
	X, Y, W, H float64
}

func (w Word) cx() float64 { return w.X + w.W/2 }
func (w Word) cy() float64 { return w.Y + w.H/2 }

// HUD is what Muni Golf shows on screen. Zero (or not OK) means it couldn't be read.
type HUD struct {
	Found               bool // the "TO PIN" panel is there
	ToPar               int
	ToParOK             bool
	Stroke              int
	ToPin               float64 // yards
	Hole, Par           int
	HoleYds             float64
	Club                string
	Panel               bool // the launch numbers panel is there
	Speed, Carry, Total float64
}

var (
	reFeet  = regexp.MustCompile(`^(\d{1,3})['’‘′´` + "`" + `](\d{1,2})?`)
	reYards = regexp.MustCompile(`^([\dOIL]{1,4}(?:[.,·]\d)?)([A-Z]+)$`)
	reNum   = regexp.MustCompile(`^(\d{1,4})[.,·]?(\d)?`)
	rePar   = regexp.MustCompile(`^([+\-–—−])(\d{1,2})$`)
	reHole  = regexp.MustCompile(`(?i)H[o0][l1t]e\s*(\d{1,2})\b.*?P[ao]r\s*(\d)\b(?:\D*(\d{2,3})\s*[YV])?`)
	reClub  = regexp.MustCompile(`(?i)^(\d{1,2})\s*(wood|hybrid|iron)`)
	reShot  = regexp.MustCompile(`^\d{1,2}$`)
	digitOf = strings.NewReplacer("O", "0", "o", "0", "Q", "0", "l", "1", "I", "1", "|", "1", "S", "5", "B", "8", "Z", "2")
)

// ParseTop reads the panel in the top left corner: values with their labels underneath.
func ParseTop(ws []Word, h *HUD) {
	type col struct {
		name string
		x, y float64
		h    float64
	}
	var cols []col
	for i, w := range ws {
		t := strings.ToUpper(w.Text)
		after := func(s string) *Word {
			for j := range ws {
				o := ws[j]
				if j != i && (strings.ToUpper(o.Text) == s || s == "PIN" && strings.EqualFold(o.Text, "PIM")) && math.Abs(o.cy()-w.cy()) < w.H && o.X > w.X && o.X-(w.X+w.W) < 2.5*w.H {
					return &ws[j]
				}
			}
			return nil
		}
		switch {
		case t == "TO" && after("PIN") != nil:
			p := after("PIN")
			cols = append(cols, col{"pin", (w.X + p.X + p.W) / 2, w.Y, w.H})
		case t == "TO" && after("PAR") != nil:
			p := after("PAR")
			cols = append(cols, col{"par", (w.X + p.X + p.W) / 2, w.Y, w.H})
		case t == "TOPIN":
			cols = append(cols, col{"pin", w.cx(), w.Y, w.H})
		case t == "TOPAR":
			cols = append(cols, col{"par", w.cx(), w.Y, w.H})
		case t == "SHOT":
			cols = append(cols, col{"shot", w.cx(), w.Y, w.H})
		case strings.HasPrefix(t, "ELEV"):
			cols = append(cols, col{"elev", w.cx(), w.Y, w.H})
		}
	}
	pin := -1
	for i, c := range cols {
		if c.name == "pin" {
			pin = i
		}
	}
	if pin < 0 {
		return
	}
	h.Found = true
	vals := map[string]string{}
	sorted := append([]Word(nil), ws...)
	sort.Slice(sorted, func(a, b int) bool { return sorted[a].X < sorted[b].X })
	for _, w := range sorted {
		best, dist := -1, 0.0
		for i, c := range cols {
			if up := c.y - w.cy(); up < 0.2*c.h || up > 4*c.h {
				continue
			}
			if d := math.Abs(w.cx() - c.x); best < 0 || d < dist {
				best, dist = i, d
			}
		}
		if best >= 0 && dist < 9*cols[best].h {
			vals[cols[best].name] += w.Text
		}
	}
	if v, ok := yards(vals["pin"]); ok && v < 1000 {
		h.ToPin = v
	}
	if v := vals["shot"]; v != "" {
		if v = digitOf.Replace(v); reShot.MatchString(v) {
			h.Stroke, _ = strconv.Atoi(v)
		}
	}
	switch v := vals["par"]; {
	case strings.HasSuffix(v, "E") && len(v) <= 2:
		h.ToParOK = true
	default:
		if m := rePar.FindStringSubmatch(v); m != nil {
			h.ToPar, _ = strconv.Atoi(m[2])
			if m[1] != "+" {
				h.ToPar = -h.ToPar
			}
			h.ToParOK = true
		}
	}
}

// yards reads "433.0YDS", or 29'8" on the green. Muni always writes one decimal, so a
// missing point ("4330YDS") is put back.
func yards(s string) (float64, bool) {
	s = strings.ReplaceAll(s, " ", "")
	if m := reFeet.FindStringSubmatch(s); m != nil {
		ft, _ := strconv.ParseFloat(m[1], 64)
		in, _ := strconv.ParseFloat(m[2], 64)
		return round1((ft + in/12) / 3), in < 12
	}
	up := strings.ToUpper(s)
	// The unit is tiny and gets misread ("vos"), so any letters count as one. A number with
	// inch marks or nothing after it could be feet with a lost foot mark: leave it out.
	m := reYards.FindStringSubmatch(up)
	if m == nil {
		return 0, false
	}
	v, ok := decimal(m[1])
	if m[2] == "M" {
		v = round1(v / metersPerYard)
	}
	return v, ok
}

func decimal(s string) (float64, bool) {
	s = strings.ReplaceAll(digitOf.Replace(strings.ReplaceAll(s, " ", "")), ",", ".")
	m := reNum.FindString(s)
	if m == "" {
		return 0, false
	}
	if !strings.ContainsAny(m, ".·") {
		n, _ := strconv.ParseFloat(m, 64)
		return n / 10, len(m) > 1
	}
	v, err := strconv.ParseFloat(strings.ReplaceAll(m, "·", "."), 64)
	return v, err == nil
}

// ParseRight reads the launch numbers (labels with values underneath) and the line with the
// hole, par and length above the map.
func ParseRight(ws []Word, h *HUD) {
	next := func(w Word, s string, dir float64) bool {
		for _, o := range ws {
			gap := o.X - (w.X + w.W)
			if dir < 0 {
				gap = w.X - (o.X + o.W)
			}
			if strings.EqualFold(o.Text, s) && math.Abs(o.cy()-w.cy()) < w.H && gap > -w.H && gap < 2.5*w.H {
				return true
			}
		}
		return false
	}
	below := func(l Word) (float64, bool) {
		var vals []Word
		for _, w := range ws {
			if d := w.cy() - l.cy(); d > 0.6*l.H && d < 3.2*l.H && w.X > l.X-2.5*l.H && w.X < l.X+7*l.H {
				vals = append(vals, w)
			}
		}
		sort.Slice(vals, func(a, b int) bool { return vals[a].X < vals[b].X })
		for _, w := range vals {
			if v, ok := decimal(w.Text); ok {
				return v, true
			}
		}
		return 0, false
	}
	for _, w := range ws {
		switch strings.ToUpper(w.Text) {
		case "TOTAL":
			if !next(w, "SPIN", 1) {
				h.Panel = true
				h.Total, _ = below(w)
			}
		case "CARRY":
			if !next(w, "RAW", -1) {
				h.Panel = true
				h.Carry, _ = below(w)
			}
		case "BALL":
			if next(w, "SPEED", 1) {
				h.Panel = true
				h.Speed, _ = below(w)
			}
		}
	}
	for _, row := range rows(ws) {
		if m := reHole.FindStringSubmatch(row); m != nil {
			hole, _ := strconv.Atoi(m[1])
			par, _ := strconv.Atoi(m[2])
			if hole >= 1 && hole <= 36 && par >= 3 && par <= 6 {
				h.Hole, h.Par = hole, par
				h.HoleYds, _ = strconv.ParseFloat("0"+m[3], 64)
			}
		}
	}
}

// ParseClub reads the club panel in the bottom left corner.
func ParseClub(ws []Word, h *HUD) {
	for _, l := range ws {
		if !strings.EqualFold(l.Text, "CLUB") {
			continue
		}
		var under []Word
		for _, w := range ws {
			if d := w.cy() - l.cy(); d > 0.6*l.H && d < 3.4*l.H && w.X < l.X+12*l.H {
				under = append(under, w)
			}
		}
		if t := rows(under); len(t) > 0 {
			h.Club = clubCode(t[0])
		}
		return
	}
}

func clubCode(s string) string {
	s = strings.TrimSpace(s)
	low := strings.ToLower(s)
	if m := reClub.FindStringSubmatch(s); m != nil {
		return strings.ToUpper(m[2][:1]) + m[1]
	}
	for _, c := range [][2]string{{"driver", "DR"}, {"putter", "PT"}, {"pitch", "PW"}, {"gap", "GW"}, {"approach", "AW"}, {"sand", "SW"}, {"lob", "LW"}} {
		if strings.HasPrefix(low, c[0]) {
			return c[1]
		}
	}
	var b strings.Builder
	for _, r := range strings.ToUpper(s) {
		if r >= '0' && r <= '9' || r >= 'A' && r <= 'Z' || r == ' ' {
			b.WriteRune(r)
		}
	}
	out := strings.TrimSpace(b.String())
	if len(out) > 12 {
		out = out[:12]
	}
	return out
}

// rows joins words that sit on one line, left to right, top line first.
func rows(ws []Word) []string {
	s := append([]Word(nil), ws...)
	sort.Slice(s, func(a, b int) bool { return s[a].cy() < s[b].cy() })
	var out []string
	for i := 0; i < len(s); {
		j := i + 1
		for j < len(s) && s[j].cy()-s[j-1].cy() < 0.5*math.Max(s[j].H, s[j-1].H) {
			j++
		}
		line := s[i:j]
		sort.Slice(line, func(a, b int) bool { return line[a].X < line[b].X })
		var t []string
		for _, w := range line {
			t = append(t, w.Text)
		}
		out = append(out, strings.Join(t, " "))
		i = j
	}
	return out
}
