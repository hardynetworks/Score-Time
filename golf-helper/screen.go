package main

import (
	"context"
	"fmt"
	"image"
	"math"
	"slices"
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

// enlarge brings small screens up to the text size the recognition likes.
func enlarge(g *image.Gray, screenH int) *image.Gray {
	f := math.Min(3, 2160/float64(screenH))
	if f < 1.2 {
		return g
	}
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

func readArea(r Reader, a image.Rectangle, screenH int) ([]Word, error) {
	img, err := r.Capture(a)
	if err != nil {
		return nil, err
	}
	return r.Read(enlarge(img, screenH))
}

// readHUD reads one screen. It stops after the top panel when that isn't Muni Golf's.
func readHUD(r Reader, s image.Rectangle) (HUD, error) {
	var h HUD
	top, right, club := hudAreas(s)
	ws, err := readArea(r, top, s.Dy())
	if err != nil {
		return h, err
	}
	if ParseTop(ws, &h); !h.Found {
		return h, nil
	}
	if ws, err = readArea(r, right, s.Dy()); err != nil {
		return h, err
	}
	ParseRight(ws, &h)
	if ws, err = readArea(r, club, s.Dy()); err != nil {
		return h, err
	}
	ParseClub(ws, &h)
	return h, nil
}

// watchScreen reads Muni Golf's numbers off the screen while on() says Muni is the simulator.
func watchScreen(ctx context.Context, on func() bool, t *Watcher, logf func(string, ...any)) {
	var r Reader
	var where image.Rectangle // the monitor Muni is on
	said := ""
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
					h, err = readHUD(r, where)
				}
				if err == nil && !h.Found {
					for _, s := range r.Screens() {
						if s != where && s.Dy() >= 480 {
							if h, err = readHUD(r, s); err == nil && h.Found {
								where = s
								break
							}
						}
					}
				}
				if h.Found {
					wait = 600 * time.Millisecond
				}
				t.Saw(h)
			}
			if err != nil {
				t.Fail("Can't read the screen: " + err.Error() + ".")
				say("Can't read the screen: " + err.Error() + ".")
			} else if t.Playing() {
				say("Reading Muni Golf from the screen. Ready to play.")
			} else {
				say("Looking for Muni Golf on the screen. Start a round, and keep it in view.")
			}
		}
		select {
		case <-ctx.Done():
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
		if cur := [3]float64{h.Speed, h.Carry, h.Total}; h.Panel && p.Panel && cur == [3]float64{p.Speed, p.Carry, p.Total} {
			differs := 0
			for i := range cur {
				if cur[i] != w.panel[i] {
					differs++
				}
			}
			if !w.hasPanel {
				w.panel, w.hasPanel = cur, true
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
