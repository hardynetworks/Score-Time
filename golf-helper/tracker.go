package main

import (
	"encoding/json"
	"math"
	"strings"
	"sync"
	"time"
)

// Framer cuts a stream into JSON objects. Launch monitor software and simulators don't agree on
// newlines, and Infinite Tees can put two objects in one write with nothing between them.
type Framer struct {
	buf            []byte
	depth          int
	inStr, escaped bool
}

const maxObject = 1 << 20

func (f *Framer) Push(p []byte) [][]byte {
	var out [][]byte
	for _, c := range p {
		if f.depth == 0 && c != '{' {
			continue
		}
		f.buf = append(f.buf, c)
		switch {
		case f.escaped:
			f.escaped = false
		case f.inStr:
			if c == '\\' {
				f.escaped = true
			} else if c == '"' {
				f.inStr = false
			}
		case c == '"':
			f.inStr = true
		case c == '{':
			f.depth++
		case c == '}':
			f.depth--
			if f.depth == 0 {
				out = append(out, append([]byte(nil), f.buf...))
				f.buf = f.buf[:0]
			}
		}
		if len(f.buf) > maxObject {
			*f = Framer{}
		}
	}
	return out
}

// ShotMsg is a GSPro Open Connect v1 message (https://gsprogolf.com/GSProConnectV1.html).
type ShotMsg struct {
	DeviceID   string
	Units      string
	ShotNumber int
	BallData   *struct {
		Speed, SpinAxis, TotalSpin, BackSpin, SideSpin, HLA, VLA, CarryDistance float64
	}
	ShotDataOptions struct {
		ContainsBallData, IsHeartBeat bool
	}
}

// SimMsg is a simulator's reply. Code 201 carries the player's club, and Infinite Tees also
// puts the distance to the pin in it.
type SimMsg struct {
	Code   int
	Player *struct {
		Handed, Club     string
		DistanceToTarget *float64
	}
}

type Shot struct {
	N       int      `json:"n"`
	Club    string   `json:"club"`
	Carry   float64  `json:"carry"`
	Total   float64  `json:"total"`
	Speed   float64  `json:"speed"`
	Offline *float64 `json:"offline"` // yards right (+) or left of the target line, null if unknown
	Putt    bool     `json:"putt"`
	From    float64  `json:"from"` // yards to the pin when it was hit, 0 if unknown
	At      int64    `json:"at"`   // unix ms
}

// HoleResult is a hole finished under par: -1 birdie, -2 eagle.
type HoleResult struct {
	ID   string `json:"id"`
	Diff int    `json:"diff"`
}

// State is what the board needs. It goes to the Score Time server as is.
type State struct {
	Version    string      `json:"version"`
	Monitor    bool        `json:"monitor"` // launch monitor software is connected to us
	Sim        bool        `json:"sim"`     // we are connected to the simulator
	Problem    string      `json:"problem"`
	Club       string      `json:"club"`
	ToPin      float64     `json:"to_pin"`   // yards, 0 = the simulator hasn't said
	PinWait    bool        `json:"pin_wait"` // a shot was hit and the new distance isn't in yet
	HoleYds    float64     `json:"hole_yds"` // yards to the pin on the tee
	Stroke     int         `json:"stroke"`   // the shot you're about to hit on this hole, 0 if unknown
	Hole       int         `json:"hole"`     // hole number and par, 0 if unknown
	Par        int         `json:"par"`
	LastShot   *Shot       `json:"last_shot"`
	HoleResult *HoleResult `json:"hole_result"`
	Activity   int64       `json:"activity"` // unix ms of the last shot, club or distance change
}

// Tracker follows both directions of the conversation and keeps State.
type Tracker struct {
	mu       sync.Mutex
	st       State
	lastNum  int
	lastSpd  float64
	shotAt   time.Time
	now      func() time.Time
	onChange func()
}

func NewTracker(onChange func()) *Tracker {
	return &Tracker{now: time.Now, onChange: onChange, st: State{Version: version}}
}

func (t *Tracker) State() State {
	t.mu.Lock()
	defer t.mu.Unlock()
	s := t.st
	if s.LastShot != nil {
		c := *s.LastShot
		s.LastShot = &c
	}
	return s
}

func (t *Tracker) update(f func(*State) bool) {
	t.mu.Lock()
	changed := f(&t.st)
	t.mu.Unlock()
	if changed && t.onChange != nil {
		t.onChange()
	}
}

func (t *Tracker) SetLinks(monitor, sim bool, problem string) {
	t.update(func(s *State) bool {
		if s.Monitor == monitor && s.Sim == sim && s.Problem == problem {
			return false
		}
		if sim && !s.Sim {
			s.Activity = t.now().UnixMilli()
		}
		if !sim { // a new round starts clean
			s.ToPin, s.PinWait, s.HoleYds, s.Stroke, s.Hole, s.Par = 0, false, 0, 0, 0, 0
		}
		s.Monitor, s.Sim, s.Problem = monitor, sim, problem
		return true
	})
}

// FromMonitor reads a message on its way to the simulator. Returns the shot, if it is one.
func (t *Tracker) FromMonitor(raw []byte) *Shot {
	var m ShotMsg
	if json.Unmarshal(raw, &m) != nil || m.BallData == nil || m.ShotDataOptions.IsHeartBeat ||
		!m.ShotDataOptions.ContainsBallData || m.BallData.Speed <= 0 {
		return nil
	}
	b := m.BallData
	var out *Shot
	t.update(func(s *State) bool {
		now := t.now()
		// the same shot sent again (ball data first, then ball and club data together)
		if m.ShotNumber == t.lastNum && b.Speed == t.lastSpd && now.Sub(t.shotAt) < 10*time.Second {
			return false
		}
		t.lastNum, t.lastSpd, t.shotAt = m.ShotNumber, b.Speed, now
		spin, axis := b.TotalSpin, b.SpinAxis
		if spin == 0 {
			spin = math.Hypot(b.BackSpin, b.SideSpin)
			if b.BackSpin != 0 {
				axis = math.Atan2(b.SideSpin, b.BackSpin) * 180 / math.Pi
			}
		}
		if axis > 180 { // some software sends 350 for -10
			axis -= 360
		}
		n := 1
		if s.LastShot != nil {
			n = s.LastShot.N + 1
		}
		sh := &Shot{N: n, Club: s.Club, Speed: round1(b.Speed), At: now.UnixMilli(), From: s.ToPin}
		sh.Putt = s.Club == "PT" || (s.Club == "" && b.VLA < 2 && b.Speed < 30)
		if sh.Putt {
			d := puttYards(b.Speed)
			sh.Carry, sh.Total = round1(d), round1(d)
		} else {
			carry, total, off := flight(Launch{b.Speed, b.VLA, b.HLA, spin, axis})
			if c := b.CarryDistance; c > 0 { // the launch monitor's own number wins
				if strings.HasPrefix(strings.ToLower(m.Units), "m") {
					c /= metersPerYard
				}
				total, off, carry = c+(total-carry), off*c/math.Max(carry, 1), c
			}
			off = round1(off)
			sh.Carry, sh.Total, sh.Offline = round1(carry), round1(total), &off
		}
		s.LastShot, s.Activity = sh, now.UnixMilli()
		if s.ToPin > 0 {
			s.PinWait = true
		}
		if s.Stroke > 0 {
			s.Stroke++
		}
		out = sh
		return true
	})
	return out
}

// FromSim reads a simulator reply on its way back.
func (t *Tracker) FromSim(raw []byte) {
	var m SimMsg
	if json.Unmarshal(raw, &m) != nil || m.Player == nil {
		return
	}
	p := m.Player
	t.update(func(s *State) bool {
		changed := false
		if p.Club != "" && p.Club != s.Club {
			s.Club, changed = p.Club, true
		}
		if p.DistanceToTarget != nil && *p.DistanceToTarget > 0 && *p.DistanceToTarget < 2000 {
			d := round1(*p.DistanceToTarget)
			switch {
			case d == s.ToPin && s.PinWait && t.now().Sub(t.shotAt) < 25*time.Second:
				// a club change while the ball is still moving repeats the old distance
			case newHole(s, d):
				s.ToPin, s.HoleYds, s.Stroke, s.PinWait, changed = d, d, 1, false, true
			case d != s.ToPin || s.PinWait:
				s.ToPin, s.PinWait, changed = d, false, true
			}
		}
		if changed {
			s.Activity = t.now().UnixMilli()
		}
		return changed
	})
}

// newHole: the simulator never says "next hole", but the distance jumps. That is the first
// distance we see, one that grew without a shot, or one that grew a lot from close range.
func newHole(s *State, d float64) bool {
	if s.ToPin == 0 {
		return true
	}
	grew := d > s.ToPin+30
	return grew && (!s.PinWait || s.ToPin <= 60)
}

func round1(v float64) float64 { return math.Round(v*10) / 10 }
