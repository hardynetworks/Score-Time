package main

import (
	"testing"
	"time"
)

func TestYards(t *testing.T) {
	for in, want := range map[string]float64{"433.0YDS": 433, "433.0 vos": 433, "4330YDS": 433, "225,9yds": 225.9, `29' 8"`: 9.9, "29’8”": 9.9,
		"7'": 2.3, `0' 9"`: 0.3, "100.0M": 109.4, "9.5YDS": 9.5, "225.9": 225.9, `41 11"`: 14, `16° 5"`: 5.5} {
		if got, ok := yards(in); !ok || got != want {
			t.Errorf("%q: %v %v, want %v", in, got, ok, want)
		}
	}
	for _, in := range []string{"", "--", "433", "29.8", `298"`, `73"`, "2 2", "YDS"} {
		if got, ok := yards(in); ok {
			t.Errorf("%q should be unreadable, got %v", in, got)
		}
	}
	for in, want := range map[string]string{"3 Wood": "W3", "Driver": "DR", "7 Iron": "I7", "4 Hybrid": "H4", "Sand Wedge": "SW", "56° Wedge": "56 WEDGE"} {
		if got := clubCode(in); got != want {
			t.Errorf("%q: %q", in, got)
		}
	}
}

// A hole as the screen shows it: each step is on screen for two readings.
func TestWatcherPlaysAHole(t *testing.T) {
	now := time.Unix(1e9, 0)
	tr := NewTracker(nil)
	tr.now = func() time.Time { return now }
	w := NewWatcher(tr, t.Logf)
	see := func(h HUD) State {
		for i := 0; i < 2; i++ {
			now = now.Add(700 * time.Millisecond)
			w.Saw(h)
		}
		return w.State()
	}
	h := HUD{Found: true, ToParOK: true, Stroke: 1, ToPin: 433, Hole: 1, Par: 4, HoleYds: 440, Club: "DR", Panel: true}
	s := see(h)
	if !s.Sim || s.ToPin != 433 || s.Stroke != 1 || s.Hole != 1 || s.Par != 4 || s.HoleYds != 440 || s.LastShot != nil {
		t.Fatalf("tee %+v", s)
	}
	// one bad reading changes nothing
	bad := h
	bad.ToPin, bad.Stroke = 483, 7
	w.Saw(bad)
	if s = w.State(); s.ToPin != 433 || s.Stroke != 1 {
		t.Fatalf("misread %+v", s)
	}
	// numbers counting up while the ball flies are not shots
	for i := 1; i < 6; i++ {
		c := h
		c.Speed, c.Carry, c.Total = 114.6, float64(30*i), float64(30*i)
		w.Saw(c)
	}
	h.Speed, h.Carry, h.Total = 114.6, 180.9, 208.2
	s = see(h)
	if s.LastShot == nil || s.LastShot.N != 1 || s.LastShot.Club != "DR" || s.LastShot.From != 433 || s.LastShot.Total != 208.2 || !s.PinWait {
		t.Fatalf("drive %+v %+v", s, s.LastShot)
	}
	// it was still rolling: the same shot gets its final numbers, not a second shot
	h.Total = 210.4
	see(h)
	if s = see(h); s.LastShot.N != 1 || s.LastShot.Total != 210.4 || s.LastShot.Speed != 114.6 {
		t.Fatalf("roll out %+v", s.LastShot)
	}
	h.Stroke, h.ToPin, h.Club = 2, 225.9, "W3"
	if s = see(h); s.PinWait || s.ToPin != 225.9 || s.Stroke != 2 || s.LastShot.N != 1 {
		t.Fatalf("fairway %+v", s)
	}
	// one misread launch number is not a new shot
	bad = h
	bad.Total = 203.2
	if s = see(bad); s.LastShot.N != 1 {
		t.Fatal("misread counted as a shot")
	}
	see(h)
	// the next shot's panel is up before the launch numbers were read
	h.Stroke, h.ToPin, h.Club = 3, 9.9, "PT"
	see(h)
	h.Speed, h.Carry, h.Total = 140, 200.1, 221
	if s = see(h); s.LastShot.N != 2 || s.LastShot.Club != "W3" || s.LastShot.From != 225.9 || s.LastShot.Putt || s.PinWait {
		t.Fatalf("approach %+v", s.LastShot)
	}
	now = now.Add(20 * time.Second)
	h.Speed, h.Carry, h.Total = 6.1, 0, 9.9
	if s = see(h); s.LastShot.N != 3 || !s.LastShot.Putt {
		t.Fatalf("putt %+v", s.LastShot)
	}
	// panels hide for a moment, then the next tee: birdie
	w.Saw(HUD{})
	now = now.Add(10 * time.Second)
	w.Saw(HUD{})
	if s = w.State(); !s.Sim {
		t.Fatal("a short gap ended the round")
	}
	h.Hole, h.Par, h.HoleYds, h.Stroke, h.ToPin, h.Club = 2, 3, 165, 1, 160.2, "I7"
	see(h) // "to par" is still the old one
	h.ToPar = -1
	see(h)
	now = now.Add(2 * time.Second)
	s = see(h)
	if s.Hole != 2 || s.HoleResult == nil || s.HoleResult.Diff != -1 {
		t.Fatalf("birdie %+v %+v", s, s.HoleResult)
	}
	id := s.HoleResult.ID
	h.Hole = 3
	see(h)
	now = now.Add(3 * time.Second)
	if s = see(h); s.HoleResult.ID != id {
		t.Fatal("a par is not news")
	}
	now = now.Add(2 * time.Minute)
	w.Saw(HUD{})
	if s = w.State(); s.Sim || s.ToPin != 0 {
		t.Fatalf("round over %+v", s)
	}
	// started in the middle of a round: the shot already on screen isn't new
	if s = see(h); s.LastShot.N != 3 {
		t.Fatalf("old shot replayed %+v", s.LastShot)
	}
}

// Muni's square letters get misread; the panel still has to be found.
func TestFindsPanelWithMisreadLabels(t *testing.T) {
	row := func(labels ...string) []Word {
		ws := []Word{{"E", 195, 0, 40, 50}, {"2", 470, 0, 40, 50}, {"351.2", 640, 0, 250, 50}, {"YDS", 905, 20, 110, 30}, {"1.1", 1200, 0, 100, 50}}
		x := []float64{90, 180, 395, 740, 830, 1115}
		wd := []float64{70, 115, 150, 70, 100, 315}
		for i, l := range labels {
			if l != "" {
				ws = append(ws, Word{l, x[i], 60, wd[i], 45})
			}
		}
		return ws
	}
	for _, ls := range [][]string{
		{"TO", "PAR", "SHOT", "TO", "PIN", "ELEVATION"}, {"TD", "PAR", "SH0T", "T0", "PIN", "ELEVATIDN"}, {"TOPAR", "", "GHOT", "10", "PlN", "ELEVATION"},
		{"", "", "SHOT", "", "", "ELEVATION"}, {"T0", "PAR", "", "TO", "PIN", ""}, {"", "", "SHDT", "TO", "PIN", "ELEVAT10N"},
	} {
		var h HUD
		ParseTop(row(ls...), &h)
		if h != (HUD{Found: true, ToParOK: true, Stroke: 2, ToPin: 351.2}) {
			t.Errorf("%q: %+v", ls, h)
		}
	}
	for _, ls := range [][]string{{"", "", "SHOT", "", "", ""}, {"", "PAR", "", "", "", ""}, {"Golf", "helper", "find", "it", "on", "screen"}} {
		var h HUD
		if ParseTop(row(ls...), &h); h.Found {
			t.Errorf("%q isn't Muni's panel", ls)
		}
	}
}
