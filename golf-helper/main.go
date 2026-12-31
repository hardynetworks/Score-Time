// Score Time golf helper: runs on the simulator PC and sends each shot and the yards to the pin to your Score Time board.
//
//	Infinite Tees: launch monitor software --:9921--> this helper --:999--> Infinite Tees
//	Muni Golf:     reads the numbers Muni shows on the screen (hud.go, screen.go)
package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

var (
	version       = "1.2"
	defaultServer = "https://score.hardynetworks.net" // set by server/Dockerfile
)

type Config struct {
	Server string `json:"server"`
	Token  string `json:"token"`
}

type reply struct {
	Sim   string `json:"sim"`
	Port  int    `json:"port"`
	Token string `json:"token"`
}

var errUnlinked = errors.New("not linked")

// Updates go out every 5 seconds, which is also when many servers hang up an idle connection.
// Letting go of it first avoids sending into a connection that is just closing.
var client = &http.Client{Timeout: 10 * time.Second,
	Transport: &http.Transport{Proxy: http.ProxyFromEnvironment, IdleConnTimeout: 3 * time.Second}}

func call(server, path, token string, body any) (reply, error) {
	var out reply
	b, _ := json.Marshal(body)
	req, err := http.NewRequest("POST", server+path, bytes.NewReader(b))
	if err != nil {
		return out, err
	}
	req.Header.Set("Content-Type", "application/json")
	if token != "" {
		req.Header.Set("X-Golf-Token", token)
	}
	res, err := client.Do(req)
	if err != nil {
		return out, err
	}
	defer res.Body.Close()
	data, _ := io.ReadAll(io.LimitReader(res.Body, 1<<16))
	if res.StatusCode == 401 {
		return out, errUnlinked
	}
	if res.StatusCode != 200 {
		var e struct{ Detail string }
		json.Unmarshal(data, &e)
		if e.Detail == "" {
			e.Detail = res.Status
		}
		return out, errors.New(e.Detail)
	}
	return out, json.Unmarshal(data, &out)
}

func link(cfg *Config, in *bufio.Reader) error {
	fmt.Println("Link this PC to your Score Time account.")
	fmt.Println("In the Score Time app open Settings, Golf simulator, and tap \"Get a code\".")
	for {
		fmt.Print("\nType the code here and press Enter: ")
		line, err := in.ReadString('\n')
		code := strings.ToUpper(strings.TrimSpace(line))
		if code != "" {
			r, cerr := call(cfg.Server, "/api/golf/link", "", map[string]string{"code": code})
			if cerr == nil && r.Token != "" {
				cfg.Token = r.Token
				fmt.Println("Linked.")
				return nil
			}
			if errors.Is(cerr, errUnlinked) || cerr == nil {
				cerr = errors.New("that code didn't work")
			}
			fmt.Println("Couldn't link:", cerr)
		}
		if err != nil {
			return err
		}
	}
}

func main() {
	dir, _ := os.UserConfigDir()
	path := flag.String("config", filepath.Join(dir, "ScoreTime", "golf.json"), "where the link to your account is kept")
	server := flag.String("server", "", "Score Time server address")
	listen := flag.String("listen", "127.0.0.1:9921", "where the launch monitor's software connects")
	relink := flag.Bool("relink", false, "link to a different account")
	flag.Parse()

	in := bufio.NewReader(os.Stdin)
	var listening, closing atomic.Bool // the Enter key is watched below; it now means close
	fail := func(format string, a ...any) {
		fmt.Printf("\n"+format+"\n\nPress Enter to close.", a...)
		if closing.Store(true); listening.Load() {
			select {}
		}
		in.ReadString('\n')
		os.Exit(1)
	}
	fmt.Printf("Score Time golf helper %s\n\n", version)

	var cfg Config
	if b, err := os.ReadFile(*path); err == nil {
		json.Unmarshal(b, &cfg)
	}
	if *server != "" && strings.TrimRight(*server, "/") != cfg.Server {
		cfg = Config{Server: strings.TrimRight(*server, "/")} // a token only belongs to the server that made it
	}
	if cfg.Server == "" {
		cfg.Server = defaultServer
	}
	save := func() {
		os.MkdirAll(filepath.Dir(*path), 0o700)
		b, _ := json.Marshal(cfg)
		if err := os.WriteFile(*path, b, 0o600); err != nil {
			fmt.Println("Couldn't save the link, so you'll need a new code next time:", err)
		}
	}
	if cfg.Token == "" || *relink {
		if err := link(&cfg, in); err != nil {
			os.Exit(1)
		}
		save()
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	logf := func(format string, a ...any) {
		fmt.Printf("[%s] %s\n", time.Now().Format("3:04:05 PM"), fmt.Sprintf(format, a...))
	}

	var mu sync.Mutex
	var sim string
	var port int
	target := func() (string, string, string) {
		mu.Lock()
		defer mu.Unlock()
		return simTarget(sim, port, *listen, infiniteTeesIni())
	}
	isMuni := func() bool {
		mu.Lock()
		defer mu.Unlock()
		return sim == SimMuni
	}
	wake := make(chan struct{}, 1)
	changed := func() {
		select {
		case wake <- struct{}{}:
		default:
		}
	}
	track := NewTracker(changed) // shots passing through to Infinite Tees
	screen := NewWatcher(NewTracker(changed), logf)
	state := func() State {
		if isMuni() {
			return screen.State()
		}
		return track.State()
	}

	first := make(chan struct{})
	unlinked := make(chan struct{})
	go func() { // send the state when it changes, and every 5 seconds so the server knows we're here
		var once sync.Once
		down := false
		for {
			r, err := call(cfg.Server, "/api/golf/state", cfg.Token, state())
			switch {
			case errors.Is(err, errUnlinked):
				close(unlinked)
				return
			case err != nil:
				if !down {
					logf("Can't reach the Score Time server (%v). Your shots still reach the simulator.", err)
				}
				down = true
			default:
				if down {
					logf("Back in touch with the Score Time server.")
				}
				down = false
				mu.Lock()
				sim, port = r.Sim, r.Port
				mu.Unlock()
			}
			once.Do(func() { close(first) })
			select {
			case <-ctx.Done():
				return
			case <-wake:
			case <-time.After(5 * time.Second):
			}
		}
	}()
	select {
	case <-first:
	case <-unlinked:
	case <-ctx.Done():
		return
	}

	relay := &Relay{Listen: *listen, Target: target, Track: track, Log: logf}
	errc := make(chan error, 1)
	go func() { errc <- relay.Run(ctx) }()
	pictures := make(chan struct{})
	listening.Store(true)
	go func() {
		for {
			_, err := in.ReadString('\n')
			if closing.Load() {
				os.Exit(1)
			}
			if err != nil {
				listening.Store(false)
				return
			}
			select {
			case pictures <- struct{}{}:
			case <-time.After(3 * time.Second):
			}
		}
	}()
	go watchScreen(ctx, isMuni, screen, pictures, logf)
	name, _, problem := target()
	if isMuni() {
		logf("Set up for Muni Golf. Keep Muni in view: the numbers are read off the screen, on this PC only.")
	} else if problem != "" {
		logf("%s", problem)
	} else {
		logf("Set up for %s.", name)
	}
	if !isMuni() {
		logf("Waiting for your launch monitor's software to connect to %s.", *listen)
	}
	logf("Keep this window open while you play.")
	select {
	case <-ctx.Done():
	case <-unlinked:
		cfg.Token = ""
		save()
		stop()
		fail("This PC is no longer linked to your account. Start the helper again and enter a new code.")
	case err := <-errc:
		if err != nil {
			track.SetLinks(false, false, "Another program is using port "+(*listen)[strings.LastIndex(*listen, ":")+1:]+" on the sim PC.")
			time.Sleep(time.Second)
			fail("Couldn't listen on %s: %v\n\nAnother program is using that port. If this helper is already open in another window, use that one.", *listen, err)
		}
	}
}
