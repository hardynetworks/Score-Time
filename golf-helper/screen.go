package main

import (
	"context"
	"fmt"
	"image"
	"image/png"
	"math"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"
)

// Reader captures parts of the screen and finds the text in them.
type Reader interface {
	Screens() []image.Rectangle
	Capture(image.Rectangle) (*image.Gray, error)
	Read(*image.Gray) ([]Word, error)
}

const (
	hudLost   = 60 * time.Second // panels hide for replays and menus; after this the round is over
	pinSettle = 25 * time.Second
)

// Where Muni Golf's panels sit, as shares of the screen height from the nearest edge.
func hudAreas(s image.Rectangle) (top, right, club image.Rectangle) {
	h := float64(s.Dy())
	at := func(v float64) int { return int(v * h) }
	top = image.Rect(s.Min.X, s.Min.Y, s.Min.X+at(0.62), s.Min.Y+at(0.11))
	right = image.Rect(s.Max.X-at(0.38), s.Min.Y+at(0.05), s.Max.X, s.Min.Y+at(0.56))
	club = image.Rect(s.Min.X, s.Min.Y+at(0.70), s.Min.X+at(0.36), s.Max.Y)
	return top.Intersect(s), right.Intersect(s), club.Intersect(s)
}

// enlarge resizes by f, smoothly.
func enlarge(g *image.Gray, f float64) *image.Gray {
	sw, sh := g.Rect.Dx(), g.Rect.Dy()
	w, h := int(float64(sw)*f), int(float64(sh)*f)
	out := image.NewGray(image.Rect(0, 0, w, h))
	for y := 0; y < h; y++ {
		fy := math.Max(0, (float64(y)+0.5)/f-0.5)
		y0 := min(int(fy), sh-1)
		y1, ty := min(y0+1, sh-1), fy-float64(y0)
		for x := 0; x < w; x++ {
			fx := math.Max(0, (float64(x)+0.5)/f-0.5)
			x0 := min(int(fx), sw-1)
			x1, tx := min(x0+1, sw-1), fx-float64(x0)
			p := func(x, y int) float64 { return float64(g.Pix[y*g.Stride+x]) }
			v := (p(x0, y0)*(1-tx)+p(x1, y0)*tx)*(1-ty) + (p(x0, y1)*(1-tx)+p(x1, y1)*tx)*ty
			out.Pix[y*out.Stride+x] = uint8(v + 0.5)
		}
	}
	return out
}

// textScale brings small screens up to the text size the recognition likes.
func textScale(screenH int) float64 {
	if f := math.Min(3, 2160/float64(screenH)); f >= 1.2 {
		return f
	}
	return 1
}

// views are ways to show a whole panel to the recognition. The panels are see-through, so
// which one works best depends on the scenery behind them.
var views = []struct {
	size     float64
	contrast bool
}{{1, false}, {1, true}, {0.7, true}, {1.4, false}}

// readArea reads part of the screen. The picture it returns is the one the words' places are in.
func readArea(r Reader, a image.Rectangle, screenH, view int) (*image.Gray, []Word, error) {
	img, err := r.Capture(a)
	if err != nil {
		return nil, nil, err
	}
	if f := textScale(screenH) * views[view].size; f != 1 {
		img = enlarge(img, f)
	}
	show := img
	if views[view].contrast {
		show = blackOnWhite(img, 0.45, 0.85)
	}
	ws, err := r.Read(show)
	return img, ws, err
}

// blackOnWhite turns bright text dark and everything else white.
func blackOnWhite(img *image.Gray, from, to float64) *image.Gray {
	lo, hi := inkRange(img, img.Rect)
	a, b := float64(lo)+from*float64(hi-lo), float64(lo)+to*float64(hi-lo)+1
	out := image.NewGray(img.Rect)
	for i, v := range img.Pix {
		out.Pix[i] = uint8(255 * (1 - math.Min(1, math.Max(0, (float64(v)-a)/(b-a)))))
	}
	return out
}

// looks are ways to show one value to the text recognition again when it skipped it. Windows
// tends to skip very short text, so the value is repeated on a line.
var looks = []struct {
	name     string
	size     float64
	repeat   int
	contrast bool // black on white, with the background flattened
}{
	{"4x contrast small", 0.6, 4, true}, {"4x plain", 1, 4, false}, {"contrast", 1, 1, true},
}

// spellHeights are the character heights, in pixels, to try short values at.
var spellHeights = []float64{32, 24, 48}

// look cuts one value out of the picture, gives it some room, and reads it. It returns what was
// read at each repeat, the most common first.
func look(r Reader, img *image.Gray, c Cell, way int) []string {
	a := image.Rect(int(c.X0), int(c.Y0), int(c.X1), int(c.Y1)).Intersect(img.Rect)
	if a.Dx() < 8 || a.Dy() < 8 {
		return nil
	}
	l := looks[way]
	lo, hi := inkRange(img, a)
	// trim the empty sides
	ink := image.Rectangle{}
	for y := a.Min.Y; y < a.Max.Y; y++ {
		for x := a.Min.X; x < a.Max.X; x++ {
			if int(img.GrayAt(x, y).Y) > (int(lo)+int(hi))/2 {
				ink = ink.Union(image.Rect(x, y, x+1, y+1))
			}
		}
	}
	if ink.Dx() < 2 || ink.Dy() < 6 {
		return nil
	}
	a = ink.Inset(-2).Intersect(img.Rect)
	pad := 3 * a.Dy() / 2
	step := a.Dx() + pad
	out := image.NewGray(image.Rect(0, 0, pad+l.repeat*step, a.Dy()+2*pad))
	for i := range out.Pix {
		out.Pix[i] = lo
	}
	for n := 0; n < l.repeat; n++ {
		for y := 0; y < a.Dy(); y++ {
			copy(out.Pix[(y+pad)*out.Stride+pad+n*step:], img.Pix[(y+a.Min.Y)*img.Stride+a.Min.X:][:a.Dx()])
		}
	}
	if l.contrast {
		out = blackOnWhite(out, 0.35, 0.85)
	}
	if l.size != 1 {
		out = enlarge(out, l.size)
	}
	ws, err := r.Read(out)
	if err != nil {
		return nil
	}
	parts := make([][]Word, l.repeat)
	for _, w := range ws {
		if w.W > (float64(a.Dx())+0.6*float64(pad))*l.size { // two repeats run together
			continue
		}
		n := int((w.cx()/l.size - float64(pad)/2) / float64(step))
		n = min(max(n, 0), l.repeat-1)
		parts[n] = append(parts[n], w)
	}
	count := map[string]int{}
	var texts []string
	for _, p := range parts {
		if t := strings.Join(rows(p), " "); t != "" {
			if count[t]++; count[t] == 1 {
				texts = append(texts, t)
			}
		}
	}
	if l.repeat > 1 { // seen once can be a fluke
		texts = slices.DeleteFunc(texts, func(t string) bool { return count[t] < 2 })
	}
	slices.SortStableFunc(texts, func(a, b string) int { return count[b] - count[a] })
	return texts
}

// readHUD reads one screen. It stops after the top panel when that isn't Muni Golf's.
// last, when there is one, is the reading before: the club panel then only gets read when the
// stroke or distance changed or it's time to (fresh).
func readHUD(r Reader, s image.Rectangle, view int, last *HUD, fresh bool) (HUD, error) {
	var h HUD
	again := func(img *image.Gray, missed []Cell) {
	cells:
		for _, c := range missed {
			for _, height := range spellHeights {
				if h.set(c.Name, spell(r, img, c, height)) {
					continue cells
				}
			}
			for way := range looks {
				if slices.ContainsFunc(look(r, img, c, way), func(t string) bool { return h.set(c.Name, t) }) {
					break
				}
			}
		}
	}
	top, right, club := hudAreas(s)
	img, ws, err := readArea(r, top, s.Dy(), view)
	if err != nil {
		return h, err
	}
	missed := ParseTop(ws, &h)
	if !h.Found {
		return h, nil
	}
	again(img, missed)
	if img, ws, err = readArea(r, right, s.Dy(), view); err != nil {
		return h, err
	}
	again(img, ParseRight(ws, &h))
	if last != nil && !fresh && last.Club != "" && last.Stroke == h.Stroke && last.ToPin == h.ToPin {
		h.Club = last.Club
		return h, nil
	}
	if _, ws, err = readArea(r, club, s.Dy(), view); err != nil {
		return h, err
	}
	ParseClub(ws, &h)
	return h, nil
}

// findHUD looks for Muni Golf's panel on each screen, in each view. A view that reads the
// distance and stroke is best.
func findHUD(r Reader) (best HUD, on image.Rectangle, with int, err error) {
	for _, s := range r.Screens() {
		if s.Dy() < 480 {
			continue
		}
		for view := range views {
			h, e := readHUD(r, s, view, nil, true)
			if e != nil {
				err = e
				continue
			}
			if h.Found && h.ToPin > 0 && h.Stroke > 0 {
				return h, s, view, nil
			}
			if h.Found && !best.Found {
				best, on, with = h, s, view
			}
		}
	}
	if best.Found {
		err = nil
	}
	return best, on, with, err
}

// describeScreens says what the helper sees where Muni's panel should be.
func describeScreens(r Reader) []string {
	var out []string
	for i, s := range r.Screens() {
		line := fmt.Sprintf("Screen %d (%dx%d)", i+1, s.Dx(), s.Dy())
		top, _, _ := hudAreas(s)
		img, ws, err := readArea(r, top, max(s.Dy(), 480), 0)
		switch {
		case err != nil:
			line += " can't be read: " + err.Error()
		case blank(img):
			line += " looks blank to this program. If Muni is on it, set Muni to windowed or borderless instead of full screen."
		case len(ws) == 0:
			line += ", top left corner: no text found."
		default:
			t := []rune(strings.Join(rows(ws), " / "))
			line += ", top left corner reads: " + string(t[:min(len(t), 160)])
		}
		out = append(out, line)
	}
	return out
}

func blank(img *image.Gray) bool {
	lo, hi := inkRange(img, img.Rect)
	return hi-lo < 8
}

// savePictures keeps a picture of each screen next to the helper, when the user asks for it.
func savePictures(r Reader, dir string) ([]string, error) {
	var out []string
	for i, s := range r.Screens() {
		img, err := r.Capture(s)
		if err != nil {
			return out, err
		}
		name := filepath.Join(dir, fmt.Sprintf("ScoreTimeScreen%d.png", i+1))
		f, err := os.Create(name)
		if err != nil {
			return out, err
		}
		err = png.Encode(f, img)
		if cerr := f.Close(); err == nil {
			err = cerr
		}
		if err != nil {
			return out, err
		}
		out = append(out, name)
	}
	return out, nil
}

// watchScreen reads Muni Golf's numbers off the screen while on() says Muni is the simulator.
// Each value on save asks for a picture of the screens.
func watchScreen(ctx context.Context, on func() bool, t *Watcher, save <-chan struct{}, logf func(string, ...any)) {
	var r Reader
	var where image.Rectangle // the monitor Muni is on
	view, poor := 0, 0
	var last HUD
	var clubAt time.Time
	said, told := "", false
	var searching time.Time
	say := func(s string) {
		if s != said && s != "" {
			logf("%s", s)
		}
		said = s
	}
	for ctx.Err() == nil {
		wait := 2 * time.Second
		if on() {
			var err error
			if r == nil {
				if r, err = newReader(); err != nil {
					r, wait = nil, 30*time.Second
				}
			}
			if err == nil {
				var h HUD
				if !slices.Contains(r.Screens(), where) { // unplugged, or the game changed the resolution
					where = image.Rectangle{}
				}
				if !where.Empty() {
					fresh := time.Since(clubAt) > 1500*time.Millisecond
					if h, err = readHUD(r, where, view, &last, fresh); fresh {
						clubAt = time.Now()
					}
				}
				if h.Found && h.ToPin == 0 {
					poor++
				} else {
					poor = 0
				}
				if !h.Found || poor == 10 { // the scenery behind the panel changes: try the other views
					var s image.Rectangle
					var v int
					if h, s, v, err = findHUD(r); h.Found {
						where, view = s, v
					}
				}
				if h.Found {
					wait = 200 * time.Millisecond
					if h != last { // something is new: read again right away to be sure of it
						wait = 60 * time.Millisecond
					}
				}
				last = h
				t.Saw(h)
			}
			switch {
			case err != nil:
				t.Fail("Can't read the screen: " + err.Error() + ".")
				say("Can't read the screen: " + err.Error() + ".")
			case t.Playing():
				say("Reading Muni Golf from the screen. Ready to play.")
				searching = time.Time{}
			default:
				say("Looking for Muni Golf on the screen. Start a round, and keep it in view.")
				if searching.IsZero() {
					searching = time.Now()
				} else if !told && time.Since(searching) > 20*time.Second {
					told = true
					logf("Still looking. This is what I can see:")
					for _, l := range describeScreens(r) {
						logf("  %s", l)
					}
					logf("If you're in a round, press Enter here to save a picture of the screen that can be used to fix this.")
				}
			}
		}
		select {
		case <-ctx.Done():
		case <-save:
			if r == nil || !on() {
				continue
			}
			logf("Saving a picture in 5 seconds. Click on Muni so nothing covers it.")
			select {
			case <-ctx.Done():
				return
			case <-time.After(5 * time.Second):
			}
			dir := "."
			if exe, err := os.Executable(); err == nil {
				dir = filepath.Dir(exe)
			}
			names, err := savePictures(r, dir)
			if err != nil {
				logf("Couldn't save the picture: %v", err)
			}
			for _, n := range names {
				logf("Saved %s (only on this PC).", n)
			}
		case <-time.After(wait):
		}
	}
}

// Watcher turns screen readings into State. A number only counts when two readings in a row
// agree, which skips misreads and numbers that are still counting up.
type Watcher struct {
	*Tracker
	log func(string, ...any)

	prev     HUD
	seen     time.Time
	panel    [3]float64 // speed, carry, total of the last shot
	hasPanel bool       // panel holds a baseline
	same     int        // readings in a row with these launch numbers
	shots    int

	strokeAt time.Time // when the stroke number last changed, and what it was like before
	oldPin   float64
	oldClub  string

	par, parStart     int
	parOK, startKnown bool
	holeAt            time.Time // a new hole just came up; its result is due
	results           int
}

func NewWatcher(t *Tracker, logf func(string, ...any)) *Watcher {
	w := &Watcher{Tracker: t, log: logf}
	t.st.Problem = "Looking for Muni Golf on the screen. Start a round."
	return w
}

func (w *Watcher) Playing() bool { return w.State().Sim }

func (w *Watcher) Fail(problem string) { w.SetLinks(false, false, problem) }

func (w *Watcher) Saw(h HUD) {
	now := w.now()
	if !h.Found {
		w.prev = HUD{}
		if w.seen.IsZero() || now.Sub(w.seen) > hudLost {
			w.hasPanel, w.startKnown, w.parOK, w.holeAt = false, false, false, time.Time{}
			w.SetLinks(false, false, "Looking for Muni Golf on the screen. Start a round.")
		}
		return
	}
	w.seen = now
	w.SetLinks(true, true, "")
	p := w.prev
	w.prev = h
	if !p.Found {
		return
	}
	var line string
	w.update(func(s *State) bool {
		changed := false
		set := func(did bool) { changed = changed || did }
		if h.ToParOK && p.ToParOK && h.ToPar == p.ToPar {
			w.par, w.parOK = h.ToPar, true
		}
		if h.Hole > 0 && h.Hole == p.Hole && h.Par == p.Par && (h.Hole != s.Hole || h.Par != s.Par) {
			if s.Hole > 0 && h.Hole != s.Hole {
				w.holeAt = now
			}
			s.Hole, s.Par = h.Hole, h.Par
			s.HoleYds = h.HoleYds
			set(true)
		}
		if h.HoleYds > 0 && h.HoleYds == p.HoleYds && h.Hole == s.Hole && s.HoleYds != h.HoleYds {
			s.HoleYds = h.HoleYds
			set(true)
		}
		// the score for the last hole: give "to par" a moment to catch up with the new hole
		if w.parOK && (w.holeAt.IsZero() && !w.startKnown || !w.holeAt.IsZero() && now.Sub(w.holeAt) > 2*time.Second) {
			if diff := w.par - w.parStart; w.startKnown && !w.holeAt.IsZero() && diff <= -1 && diff >= -4 {
				w.results++
				s.HoleResult = &HoleResult{ID: fmt.Sprintf("%d-%d", now.UnixMilli(), w.results), Diff: diff}
				set(true)
			}
			w.parStart, w.startKnown, w.holeAt = w.par, true, time.Time{}
		}
		if h.Stroke > 0 && h.Stroke == p.Stroke && h.Stroke != s.Stroke {
			if s.Stroke > 0 {
				w.oldPin, w.oldClub, w.strokeAt = s.ToPin, s.Club, now
			}
			s.Stroke, s.PinWait = h.Stroke, false
			set(true)
		}
		if h.ToPin > 0 && h.ToPin == p.ToPin {
			if h.ToPin != s.ToPin {
				s.ToPin, s.PinWait = h.ToPin, false
				set(true)
			}
		}
		if s.PinWait && now.Sub(w.shotAt) > pinSettle {
			s.PinWait = false
			set(true)
		}
		if h.Club != "" && h.Club == p.Club && h.Club != s.Club {
			s.Club = h.Club
			set(true)
		}
		// Launch numbers: a new shot changes nearly all of them at once, a misread only one.
		if cur := [3]float64{h.Speed, h.Carry, h.Total}; h.Panel && p.Panel && (h.Speed == 0 || h.Total > 0) && cur == [3]float64{p.Speed, p.Carry, p.Total} {
			w.same++
			differs := 0
			for i := range cur {
				if cur[i] != w.panel[i] {
					differs++
				}
			}
			if !w.hasPanel {
				w.panel, w.hasPanel = cur, true
			} else if last := s.LastShot; differs > 0 && last != nil && h.Speed > 0 && h.Speed == last.Speed && now.Sub(w.shotAt) < 20*time.Second {
				// same ball speed: the numbers of that shot were still counting up
				if w.same >= 3 {
					sh := *last
					sh.Carry, sh.Total = math.Min(h.Carry, h.Total), h.Total
					s.LastShot, w.panel = &sh, cur
					set(true)
				}
			} else if differs >= 2 {
				w.panel = cur
				if h.Total > 0 && h.Speed > 0 {
					w.shots++
					sh := &Shot{N: w.shots, At: now.UnixMilli(), Club: s.Club, From: s.ToPin,
						Speed: h.Speed, Carry: math.Min(h.Carry, h.Total), Total: h.Total}
					if !w.strokeAt.IsZero() && now.Sub(w.strokeAt) < 4*time.Second { // the next shot is already up
						sh.Club, sh.From = w.oldClub, w.oldPin
					} else {
						s.PinWait = s.ToPin > 0
					}
					sh.Putt = sh.Club == "PT"
					s.LastShot, w.shotAt = sh, now
					line = describe(sh)
					set(true)
				}
			}
		} else {
			w.same = 0
		}
		if changed {
			s.Activity = now.UnixMilli()
		}
		return changed
	})
	if line != "" {
		w.log("%s", line)
	}
}
