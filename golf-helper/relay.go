package main

import (
	"context"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"sync"
	"time"
)

// Relay sits between the launch monitor's software and the simulator. Everything is passed on
// exactly as it came, both ways; the tracker only reads a copy.
type Relay struct {
	Listen  string
	Target  func() (name, addr, problem string)
	Track   *Tracker
	Log     func(string, ...any)
	retry   time.Duration
	mu      sync.Mutex
	current net.Conn // the launch monitor software; a new connection replaces the old one
}

func (r *Relay) Run(ctx context.Context) error {
	var lc net.ListenConfig
	ln, err := lc.Listen(ctx, "tcp", r.Listen)
	if err != nil {
		return err
	}
	go func() { <-ctx.Done(); ln.Close() }()
	for {
		c, err := ln.Accept()
		if err != nil {
			if ctx.Err() != nil {
				return nil
			}
			time.Sleep(200 * time.Millisecond)
			continue
		}
		r.mu.Lock()
		if r.current != nil {
			r.current.Close()
		}
		r.current = c
		r.mu.Unlock()
		go r.serve(ctx, c)
	}
}

func (r *Relay) isCurrent(c net.Conn) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.current == c
}

func (r *Relay) links(c net.Conn, monitor, sim bool, problem string) {
	if r.isCurrent(c) {
		r.Track.SetLinks(monitor, sim, problem)
	}
}

func (r *Relay) serve(parent context.Context, mon net.Conn) {
	ctx, cancel := context.WithCancel(parent)
	defer cancel()
	defer mon.Close()
	r.Log("Launch monitor software connected.")
	r.links(mon, true, false, "")

	var mu sync.Mutex // guards sim and writes to mon
	var sim net.Conn
	reply := func(b []byte) { mu.Lock(); mon.Write(b); mu.Unlock() }

	// keep a connection to the simulator while the launch monitor is here
	go func() {
		said := ""
		for ctx.Err() == nil {
			name, addr, problem := r.Target()
			var c net.Conn
			var err error
			if problem == "" {
				c, err = net.DialTimeout("tcp", addr, 3*time.Second)
				if err != nil {
					problem = "Waiting for " + name + ". Start a round or open the practice range."
				}
			}
			if problem != "" {
				if problem != said {
					r.Log("%s", problem)
					said = problem
				}
				r.links(mon, true, false, problem)
				select {
				case <-ctx.Done():
				case <-time.After(r.retryWait()):
				}
				continue
			}
			said = ""
			mu.Lock()
			sim = c
			mu.Unlock()
			if ctx.Err() != nil { // the launch monitor left while we were connecting
				c.Close()
				return
			}
			r.Log("Connected to %s. Ready to play.", name)
			r.links(mon, true, true, "")
			stop := make(chan struct{})
			go func() { // leaving, or a different simulator picked in the app
				for {
					select {
					case <-stop:
						return
					case <-ctx.Done():
						c.Close()
						return
					case <-time.After(r.retryWait()):
						if _, now, _ := r.Target(); now != addr {
							c.Close()
							return
						}
					}
				}
			}()
			var fr Framer
			buf := make([]byte, 16384)
			for {
				n, err := c.Read(buf)
				if n > 0 {
					reply(buf[:n])
					for _, m := range fr.Push(buf[:n]) {
						r.Track.FromSim(m)
					}
				}
				if err != nil {
					break
				}
			}
			close(stop)
			c.Close()
			mu.Lock()
			sim = nil
			mu.Unlock()
			if ctx.Err() == nil {
				r.Log("%s disconnected.", name)
				r.links(mon, true, false, "Waiting for "+name+".")
			}
		}
	}()

	var fr Framer
	buf := make([]byte, 16384)
	for {
		n, err := mon.Read(buf)
		if n > 0 {
			mu.Lock()
			s := sim
			mu.Unlock()
			sent := false
			if s != nil {
				s.SetWriteDeadline(time.Now().Add(3 * time.Second))
				_, werr := s.Write(buf[:n])
				sent = werr == nil
			}
			for _, m := range fr.Push(buf[:n]) {
				if !sent {
					reply(notReady(m))
					continue
				}
				if sh := r.Track.FromMonitor(m); sh != nil {
					r.Log("%s", describe(sh))
				}
			}
		}
		if err != nil {
			break
		}
	}
	if r.isCurrent(mon) {
		r.Log("Launch monitor software disconnected.")
		r.Track.SetLinks(false, false, "")
	}
}

func (r *Relay) retryWait() time.Duration {
	if r.retry > 0 {
		return r.retry
	}
	return 2 * time.Second
}

// notReady answers the launch monitor while no simulator is connected: heartbeats are fine,
// a shot is refused so its software can say so.
func notReady(raw []byte) []byte {
	var m ShotMsg
	json.Unmarshal(raw, &m)
	if m.ShotDataOptions.ContainsBallData && !m.ShotDataOptions.IsHeartBeat {
		return []byte(`{"Code":501,"Message":"The simulator is not connected"}`)
	}
	return []byte(`{"Code":200,"Message":"Waiting for the simulator"}`)
}

func describe(s *Shot) string {
	club := s.Club
	if club == "" {
		club = "Shot"
	}
	if s.Putt {
		return fmt.Sprintf("%s: putt, about %.0f ft", club, s.Total*3)
	}
	return fmt.Sprintf("%s: %.0f yd carry, %.0f yd total, %.0f mph ball speed", club, s.Carry, s.Total, s.Speed)
}

const (
	SimInfinite = "infinite_tees"
	SimMuni     = "muni"
)

var iniPort = regexp.MustCompile(`(?m)^\s*Port\s*=\s*(\d+)`)

func infiniteTeesIni() string {
	return filepath.Join(os.Getenv("LOCALAPPDATA"), "InfiniteTees", "Saved", "Config", "Windows", "GameUserSettings.ini")
}

// simTarget works out where the chosen simulator listens. port is the override from the app (0 = automatic).
func simTarget(sim string, port int, listen, ini string) (name, addr, problem string) {
	_, lp, _ := net.SplitHostPort(listen)
	switch sim {
	case SimInfinite:
		name = "Infinite Tees"
		if port == 0 {
			port = 999
			if b, err := os.ReadFile(ini); err == nil {
				if m := iniPort.FindSubmatch(b); m != nil {
					if p, _ := strconv.Atoi(string(m[1])); p > 0 && p < 65536 {
						port = p
					}
				}
			}
		}
	case SimMuni:
		name = "Muni Golf"
		if port == 0 {
			port = 9210
		}
	default:
		return "", "", "Pick your simulator in the Score Time app: Settings, Golf simulator."
	}
	if strconv.Itoa(port) == lp {
		return name, "", fmt.Sprintf("%s is set to port %d, which this helper needs. Change %s to another port (Infinite Tees normally uses 999, Muni Golf 9210).", name, port, name)
	}
	return name, net.JoinHostPort("127.0.0.1", strconv.Itoa(port)), ""
}
