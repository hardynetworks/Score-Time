package main

import (
	"context"
	"fmt"
	"io"
	"math"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestFlightMatchesTourAverages(t *testing.T) {
	for _, c := range []struct {
		club                    string
		speed, vla, spin, carry float64
	}{{"DR", 167, 10.9, 2686, 275}, {"W3", 158, 9.2, 3655, 243}, {"I5", 132, 12.1, 5361, 194},
		{"I7", 120, 16.3, 7097, 172}, {"I9", 109, 20.4, 8647, 148}, {"PW", 102, 24.2, 9304, 136}} {
		carry, total, off := flight(Launch{Speed: c.speed, VLA: c.vla, Spin: c.spin})
		if math.Abs(carry-c.carry) > c.carry*0.04 || total <= carry || total > carry+30 || math.Abs(off) > 0.01 {
			t.Errorf("%s: carry %.0f total %.0f off %.1f, want carry about %.0f", c.club, carry, total, off, c.carry)
		}
	}
	if _, _, off := flight(Launch{Speed: 160, VLA: 11, Spin: 3000, Axis: 10}); off < 5 {
		t.Errorf("a positive spin axis should curve right, got %.1f", off)
	}
	if _, _, off := flight(Launch{Speed: 160, VLA: 11, Spin: 3000, HLA: -4}); off > -5 {
		t.Errorf("a negative launch direction should finish left, got %.1f", off)
	}
	if ft := puttYards(6) * 3; ft < 15 || ft > 30 {
		t.Errorf("6 mph putt rolled %.0f ft", ft)
	}
}

func TestFramer(t *testing.T) {
	var f Framer
	var got []string
	for _, p := range []string{`{"a":1}{"b":"}{\"`, `"} `, "\n{\"c\":{", `"d":2}}`} {
		for _, m := range f.Push([]byte(p)) {
			got = append(got, string(m))
		}
	}
	if strings.Join(got, "|") != `{"a":1}|{"b":"}{\""}|{"c":{"d":2}}` {
		t.Fatal(got)
	}
}

func shotJSON(n int, speed, vla, spin float64) []byte {
	return []byte(fmt.Sprintf(`{"DeviceID":"Square","Units":"Yards","ShotNumber":%d,"APIversion":"1","BallData":{"Speed":%g,"SpinAxis":0,"TotalSpin":%g,"HLA":0,"VLA":%g},"ShotDataOptions":{"ContainsBallData":true,"ContainsClubData":false}}`, n, speed, spin, vla))
}

func player(club string, d float64) []byte {
	return []byte(fmt.Sprintf(`{"Code":201,"Message":"IT Player Information","Player":{"Handed":"RH","Club":"%s","DistanceToTarget":%g}}`, club, d))
}

func TestHole(t *testing.T) {
	tr := NewTracker(nil)
	now := time.Unix(1e9, 0)
	tr.now = func() time.Time { return now }
	want := func(step string, pin float64, wait bool, stroke int) {
		t.Helper()
		if s := tr.State(); s.ToPin != pin || s.PinWait != wait || s.Stroke != stroke {
			t.Fatalf("%s: pin %v wait %v stroke %d", step, s.ToPin, s.PinWait, s.Stroke)
		}
	}
	tr.FromSim(player("DR", 412))
	want("tee", 412, false, 1)
	if s := tr.FromMonitor(shotJSON(1, 167, 10.9, 2686)); s == nil || s.Club != "DR" || s.From != 412 || s.Total < 270 {
		t.Fatalf("drive %+v", s)
	}
	if tr.FromMonitor(shotJSON(1, 167, 10.9, 2686)) != nil {
		t.Fatal("the same shot counted twice")
	}
	want("drive in the air", 412, true, 2)
	tr.FromSim(player("GW", 412)) // club change before the ball stops
	want("club change", 412, true, 2)
	now = now.Add(9 * time.Second)
	tr.FromSim(player("GW", 125))
	want("fairway", 125, false, 2)
	tr.FromMonitor(shotJSON(2, 102, 24, 9300))
	now = now.Add(9 * time.Second)
	tr.FromSim(player("PT", 4.7))
	want("green", 4.7, false, 3)
	if s := tr.FromMonitor(shotJSON(3, 5, 0, 0)); !s.Putt || s.Total*3 < 8 {
		t.Fatalf("putt %+v", s)
	}
	now = now.Add(9 * time.Second)
	tr.FromSim(player("I7", 165))
	want("next tee", 165, false, 1)
	// a 201 with no distance (the published format) only sets the club
	tr.FromSim([]byte(`{"Code":201,"Message":"GSPro Player Information","Player":{"Handed":"RH","Club":"I8"}}`))
	want("no distance", 165, false, 1)
	if tr.State().Club != "I8" {
		t.Fatal("club")
	}
	if tr.FromMonitor([]byte(`{"ShotDataOptions":{"ContainsBallData":false,"IsHeartBeat":true}}`)) != nil {
		t.Fatal("heartbeat counted as a shot")
	}
}

func TestCarryFromMonitorWins(t *testing.T) {
	tr := NewTracker(nil)
	s := tr.FromMonitor([]byte(`{"Units":"Meters","ShotNumber":1,"BallData":{"Speed":120,"TotalSpin":7000,"VLA":16,"CarryDistance":150},"ShotDataOptions":{"ContainsBallData":true}}`))
	if math.Abs(s.Carry-164) > 0.1 || s.Total <= s.Carry {
		t.Fatalf("%+v", s)
	}
}

func TestSimTarget(t *testing.T) {
	ini := filepath.Join(t.TempDir(), "g.ini")
	for _, c := range []struct {
		sim, file string
		port      int
		addr      string
		problem   bool
	}{{SimInfinite, "", 0, "127.0.0.1:999", false}, {SimInfinite, "[x]\nViewPort=5\nPort=1234\n", 0, "127.0.0.1:1234", false},
		{SimInfinite, "Port=9921", 0, "", true}, {SimInfinite, "Port=9921", 999, "127.0.0.1:999", false},
		{SimMuni, "", 0, "127.0.0.1:9210", false}, {"", "", 0, "", true}} {
		os.WriteFile(ini, []byte(c.file), 0o600)
		if _, addr, p := simTarget(c.sim, c.port, "127.0.0.1:9921", ini); addr != c.addr || (p != "") != c.problem {
			t.Errorf("%+v got %q %q", c, addr, p)
		}
	}
}

func until(t *testing.T, what string, f func() bool) {
	t.Helper()
	for i := 0; i < 300; i++ {
		if f() {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	t.Fatal("timed out:", what)
}

func TestRelayPassesEverythingThrough(t *testing.T) {
	free := func() string { l, _ := net.Listen("tcp", "127.0.0.1:0"); defer l.Close(); return l.Addr().String() }
	simAddr, listen := free(), free()
	tr := NewTracker(nil)
	r := &Relay{Listen: listen, Track: tr, Log: t.Logf, retry: 20 * time.Millisecond,
		Target: func() (string, string, string) { return "Sim", simAddr, "" }}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	defer func() { cancel(); <-done; time.Sleep(50 * time.Millisecond) }() // no logging after the test
	go func() { r.Run(ctx); close(done) }()
	var mon net.Conn
	until(t, "listen", func() bool { c, err := net.Dial("tcp", listen); mon = c; return err == nil })
	read := func(c net.Conn, n int) string {
		b := make([]byte, n)
		c.SetReadDeadline(time.Now().Add(3 * time.Second))
		if _, err := io.ReadFull(c, b); err != nil {
			t.Fatal(err)
		}
		return string(b)
	}
	// no simulator yet: the shot is refused and not counted
	until(t, "monitor", func() bool { return tr.State().Monitor })
	mon.Write(shotJSON(1, 150, 12, 3000))
	refusal := `{"Code":501,"Message":"The simulator is not connected"}`
	if got := read(mon, len(refusal)); got != refusal || tr.State().LastShot != nil {
		t.Fatal(got)
	}
	for round := 0; round < 2; round++ { // the simulator can come and go
		ln, err := net.Listen("tcp", simAddr)
		if err != nil {
			t.Fatal(err)
		}
		sim, _ := ln.Accept()
		until(t, "sim", func() bool { return tr.State().Sim })
		two := string(player("LW", 10.2)) + string(player("GW", 111.1))
		sim.Write([]byte(two))
		if got := read(mon, len(two)); got != two {
			t.Fatal(got)
		}
		until(t, "club", func() bool { s := tr.State(); return s.Club == "GW" && s.ToPin > 0 }) // read just after it's passed on
		shot := shotJSON(10+round, 100, 24, 9000)
		mon.Write(shot)
		if got := read(sim, len(shot)); got != string(shot) {
			t.Fatal(got)
		}
		until(t, "shot", func() bool { s := tr.State(); return s.LastShot != nil && s.LastShot.N == round+1 && s.PinWait })
		sim.Close()
		ln.Close()
		until(t, "sim gone", func() bool { return !tr.State().Sim })
	}
	mon.Close()
	until(t, "monitor gone", func() bool { return !tr.State().Monitor })
}
