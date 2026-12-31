package main

import (
	"math"
	"regexp"
	"slices"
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
	reFeet     = regexp.MustCompile(`^(\d{1,3})['’‘′´` + "`" + `](\d{1,2})?`)
	reYards    = regexp.MustCompile(`^([\dOIL]{1,4}(?:[.,·]\d)?)([A-Z]+)$`)
	reFeet2    = regexp.MustCompile(`^(\d{1,3})[°*.,]?\s+(\d{1,2})\s?["”“″]`) // the foot mark got lost: 41 11"
	reFar      = regexp.MustCompile(`^\d{3}[.,·]\d$`)
	reNum      = regexp.MustCompile(`^(\d{1,4})[.,·]?(\d)?`)
	rePar      = regexp.MustCompile(`^([+\-–—−])(\d{1,2})$`)
	reHole     = regexp.MustCompile(`(?i)H[o0D][l1tI|]e\s*(\d{1,2})\b.*?P[ao]r\s*(\d|a)\b(?:\D*(\d{2,3})\s*[YV])?`)
	reHoleWord = regexp.MustCompile(`(?i)^H[o0D][l1tI|]e$`)
	reClub     = regexp.MustCompile(`(?i)^(\d{1,2})\s*(wood|hybrid|iron)`)
	reShot     = regexp.MustCompile(`^\d{1,2}$`)
	digitOf    = strings.NewReplacer("O", "0", "o", "0", "Q", "0", "l", "1", "I", "1", "|", "1", "S", "5", "B", "8", "Z", "2")
)

// Muni's letters are square, so an O can look like a D or 0, and an I like a 1.
var plain = strings.NewReplacer("0", "O", "D", "O", "Q", "O", "1", "I", "L", "I", "|", "I", "!", "I", "5", "S", "$", "S", "8", "B", "4", "A", "7", "T", "•", "", ".", "", ":", "", "·", "")

// like says whether text is the label, give or take a misread letter.
func like(text, label string) bool {
	a, b := plain.Replace(strings.ToUpper(text)), plain.Replace(label)
	if a == b {
		return true
	}
	if len(label) < 4 { // short: only the one letter that gets confused
		return label == "PIN" && (a == "PIM" || a == "PIH" || a == "PLN") || label == "PAR" && (a == "POR" || a == "PAP" || a == "PAA")
	}
	return distance(a, b) <= len(label)/4
}

// distance counts the letters to change, add or drop to get from a to b.
func distance(a, b string) int {
	row := make([]int, len(b)+1)
	for j := range row {
		row[j] = j
	}
	for i := 1; i <= len(a); i++ {
		diag := row[0]
		row[0] = i
		for j := 1; j <= len(b); j++ {
			cost := diag
			if a[i-1] != b[j-1] {
				cost++
			}
			diag = row[j]
			row[j] = min(cost, row[j]+1, row[j-1]+1)
		}
	}
	return row[len(b)]
}

// Cell is where a value should be when it wasn't read, so that spot can be looked at again.
type Cell struct {
	Name           string
	X0, Y0, X1, Y1 float64
}

// ParseTop reads the panel in the top left corner: values with their labels underneath.
// It returns the values it couldn't read.
func ParseTop(ws []Word, h *HUD) []Cell {
	type col struct {
		name string
		x, y float64
		h    float64
		w    float64
	}
	cols := []col{}
	var at map[string]col
	for _, seed := range ws { // the row of labels: at least two of them side by side
		if !like(seed.Text, "SHOT") && !like(seed.Text, "PIN") && !like(seed.Text, "TOPIN") {
			continue
		}
		got := map[string]col{}
		sure := false
		for _, w := range ws {
			if math.Abs(w.cy()-seed.cy()) > 0.8*seed.H {
				continue
			}
			add := func(name string) {
				x0 := w.X
				for _, o := range ws { // the "TO" in front
					if gap := w.X - (o.X + o.W); len(o.Text) == 2 && math.Abs(o.cy()-w.cy()) < w.H && gap > -0.3*w.H && gap < 2*w.H {
						x0 = o.X
						sure = sure || name == "pin" && like(o.Text, "TO")
					}
				}
				got[name] = col{name, (x0 + w.X + w.W) / 2, w.Y, w.H, w.X + w.W - x0}
			}
			switch {
			case like(w.Text, "TOPIN"):
				sure = true
				add("pin")
			case like(w.Text, "TOPAR"), like(w.Text, "PAR"):
				add("par")
			case like(w.Text, "PIN"):
				add("pin")
			case like(w.Text, "SHOT"):
				add("shot")
			case like(w.Text, "ELEVATION"):
				add("elev")
			}
		}
		last, ordered := math.Inf(-1), true
		for _, n := range []string{"par", "shot", "pin", "elev"} {
			if c, ok := got[n]; ok {
				ordered = ordered && c.x > last
				last = c.x
			}
		}
		if ordered && len(got) > len(at) && (len(got) > 1 || sure) {
			at = got
		}
	}
	// a label that wasn't read is between, or next to, the ones that were
	between := func(name, left, right string) {
		l, okL := at[left]
		r, okR := at[right]
		if _, ok := at[name]; !ok && okL && okR {
			at[name] = col{name, (l.x + l.w/2 + r.x - r.w/2) / 2, (l.y + r.y) / 2, l.h, 3.5 * l.h}
		}
	}
	between("pin", "shot", "elev")
	between("shot", "par", "pin")
	if s, ok := at["shot"]; ok {
		if _, ok := at["par"]; !ok {
			at["par"] = col{"par", s.x - 5.7*s.h, s.y, s.h, 4.2 * s.h}
		}
	}
	if _, ok := at["pin"]; !ok {
		return nil
	}
	for _, n := range []string{"par", "shot", "pin", "elev"} {
		if c, ok := at[n]; ok {
			cols = append(cols, c)
		}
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
			vals[cols[best].name] += " " + w.Text
		}
	}
	var missed []Cell
	for _, c := range cols {
		if c.name == "elev" || h.set(c.name, vals[c.name]) {
			continue
		}
		x0, x1 := c.x-6*c.h, c.x+6*c.h // up to the labels next to it
		for _, o := range cols {
			if o.x < c.x {
				x0 = math.Max(x0, o.x+o.w/2)
			} else if o.x > c.x {
				x1 = math.Min(x1, o.x-o.w/2)
			}
		}
		if c.name != "pin" { // short, with the player's name or the distance close by
			x0, x1 = c.x-c.w/2, c.x+c.w/2
		}
		missed = append(missed, Cell{c.name, x0, c.y - 3.6*c.h, x1, c.y - 0.15*c.h})
	}
	return missed
}

// set fills in one value from its text, and says whether the text made sense.
func (h *HUD) set(name, v string) bool {
	if name != "pin" && name != "hole" {
		v = strings.ReplaceAll(v, " ", "")
	}
	switch name {
	case "pin":
		y, ok := yards(v)
		if ok && y < 1000 {
			h.ToPin = y
			return true
		}
	case "shot":
		if v = digitOf.Replace(v); reShot.MatchString(v) {
			h.Stroke, _ = strconv.Atoi(v)
			return true
		}
	case "par":
		if strings.HasSuffix(v, "E") && len(v) <= 2 {
			h.ToPar, h.ToParOK = 0, true
			return true
		}
		if m := rePar.FindStringSubmatch(v); m != nil && (len(m[2]) == 1 || m[2] < "50") {
			h.ToPar, _ = strconv.Atoi(m[2])
			if m[1] != "+" {
				h.ToPar = -h.ToPar
			}
			h.ToParOK = true
			return true
		}
	case "hole":
		if m := reHole.FindStringSubmatch(v); m != nil {
			hole, _ := strconv.Atoi(m[1])
			par, _ := strconv.Atoi(m[2])
			if m[2] == "a" { // "Par 3" read as "Para"
				par = 3
			}
			if hole >= 1 && hole <= 36 && par >= 3 && par <= 6 {
				h.Hole, h.Par = hole, par
				h.HoleYds, _ = strconv.ParseFloat("0"+m[3], 64)
				return true
			}
		}
	case "speed", "carry", "total":
		n, ok := decimal(v)
		if ok {
			*map[string]*float64{"speed": &h.Speed, "carry": &h.Carry, "total": &h.Total}[name] = n
		}
		return ok
	}
	return false
}

// yards reads "433.0YDS", or 29'8" on the green. Muni always writes one decimal, so a
// missing point ("4330YDS") is put back.
func yards(s string) (float64, bool) {
	lost := reFeet2.FindStringSubmatch(strings.TrimSpace(s))
	s = strings.ReplaceAll(s, " ", "")
	if m := reFeet.FindStringSubmatch(s); m != nil || lost != nil {
		if m == nil {
			m = lost
		}
		ft, _ := strconv.ParseFloat(m[1], 64)
		in, _ := strconv.ParseFloat(m[2], 64)
		return round1((ft + in/12) / 3), in < 12
	}
	up := strings.ToUpper(s)
	// The unit is tiny and gets misread ("vos"), so any letters count as one. A number with
	// inch marks or nothing after it could be feet with a lost foot mark: leave it out.
	// From 100 on it can't be a putt.
	m := reYards.FindStringSubmatch(up)
	if m == nil && reFar.MatchString(up) {
		m = []string{"", up, ""}
	}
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
// hole, par and length above the map. It returns the launch numbers it couldn't read.
func ParseRight(ws []Word, h *HUD) []Cell {
	next := func(w Word, s string, dir float64) bool {
		for _, o := range ws {
			gap := o.X - (w.X + w.W)
			if dir < 0 {
				gap = w.X - (o.X + o.W)
			}
			if like(o.Text, s) && math.Abs(o.cy()-w.cy()) < w.H && gap > -w.H && gap < 2.5*w.H {
				return true
			}
		}
		return false
	}
	// The three labels, and the rest of the grid to work out where one is that wasn't read:
	// BALL SPEED is right of APEX, CARRY right of FACE TO TARGET, TOTAL right of CLUB PATH.
	label, side := map[string]Word{}, map[string]Word{}
	var column *Word
	for i, w := range ws {
		name, right := "", true
		switch {
		case like(w.Text, "TOTAL"):
			if !next(w, "SPIN", 1) {
				name = "total"
			}
		case like(w.Text, "CARRY"):
			if right = !next(w, "RAW", -1); right {
				name = "carry"
			}
		case like(w.Text, "BALL"):
			if right = next(w, "SPEED", 1); right {
				name = "speed"
			}
		case like(w.Text, "APEX"):
			side["speed"], right = w, false
		case like(w.Text, "TARGET"):
			side["carry"], right = w, false
		case like(w.Text, "PATH"):
			side["total"], right = w, false
		default:
			right = false
		}
		if name != "" {
			label[name] = w
		}
		if right {
			column = &ws[i]
		}
	}
	var missed []Cell
	read := 0
	for _, name := range []string{"speed", "carry", "total"} {
		l, ok := label[name]
		if !ok {
			row, found := side[name]
			if !found || column == nil {
				continue
			}
			l = Word{X: column.X, Y: row.Y, W: column.W, H: row.H}
		}
		h.Panel = true
		var vals []Word
		for _, w := range ws {
			if d := w.cy() - l.cy(); d > 0.6*l.H && d < 3.2*l.H && w.X > l.X-2.5*l.H && w.X < l.X+7*l.H {
				vals = append(vals, w)
			}
		}
		sort.Slice(vals, func(a, b int) bool { return vals[a].X < vals[b].X })
		if slices.ContainsFunc(vals, func(w Word) bool { return h.set(name, w.Text) }) {
			read++
		} else {
			missed = append(missed, Cell{name, l.X - l.H, l.Y + 1.15*l.H, l.X + 8*l.H, l.Y + 4*l.H})
		}
	}
	if read == 0 { // no shot yet: they all show "--"
		missed = nil
	}
	for _, w := range ws { // its own line, above the map
		if !reHoleWord.MatchString(w.Text) {
			continue
		}
		line := slices.DeleteFunc(slices.Clone(ws), func(o Word) bool { return math.Abs(o.cy()-w.cy()) > 0.6*w.H || o.X < w.X })
		if !h.set("hole", strings.Join(rows(line), " ")) {
			missed = append(missed, Cell{"hole", w.X - w.H/2, w.Y - w.H/3, w.X + 20*w.H, w.Y + 1.3*w.H})
		}
	}
	return missed
}

// ParseClub reads the club panel in the bottom left corner.
func ParseClub(ws []Word, h *HUD) {
	for _, l := range ws {
		if !like(l.Text, "CLUB") {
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
