package main

import "math"

// Launch is what a launch monitor measures: mph, degrees and rpm.
type Launch struct {
	Speed, VLA, HLA, Spin, Axis float64
}

const (
	metersPerYard = 0.9144
	mpsPerMph     = 0.44704
)

// flight estimates carry, total and offline in yards (offline + is right of the target line).
// The drag and lift numbers are fitted to published tour averages from driver to pitching wedge;
// carry lands within about 3% of those. The simulator runs its own physics (wind, slopes,
// lies), so its number can differ by a few yards.
func flight(l Launch) (carry, total, offline float64) {
	const (
		cd0, cd1, cdFast = 0.1996, 0.2415, 0.1205
		clMax, clHalf    = 0.4005, 0.2407
		spinDecay        = 9.76
		radius, mass     = 0.02135, 0.04593
		air              = 1.2
		dt               = 0.005
	)
	if l.Speed <= 0 {
		return 0, 0, 0
	}
	k := 0.5 * air * math.Pi * radius * radius / mass
	v := l.Speed * mpsPerMph
	la, ha, tilt := rad(l.VLA), rad(l.HLA), rad(l.Axis)
	w := l.Spin * 2 * math.Pi / 60
	vx, vy, vz := v*math.Cos(la)*math.Cos(ha), v*math.Sin(la), v*math.Cos(la)*math.Sin(ha)
	var x, y, z float64
	for t := 0.0; t < 15; t += dt {
		s := math.Sqrt(vx*vx + vy*vy + vz*vz)
		sp := radius * w * math.Exp(-t/spinDecay) / s
		cd := math.Max(0.12, cd0+cd1*sp-cdFast*(s-45)/45)
		cl := clMax * sp / (clHalf + sp)
		// lift points straight up from the flight path for pure backspin, leaning right with a positive axis
		h := math.Hypot(vx, vz)
		if h < 1e-6 {
			h = 1e-6
		}
		ux, uy, uz := -vy*vx/(h*s), h/s, -vy*vz/(h*s) // "up" across the path
		rx, rz := -vz/h, vx/h                         // right
		lx := ux*math.Cos(tilt) + rx*math.Sin(tilt)
		ly := uy * math.Cos(tilt)
		lz := uz*math.Cos(tilt) + rz*math.Sin(tilt)
		vx += (-k*s*cd*vx + k*s*s*cl*lx) * dt
		vy += (-9.81 - k*s*cd*vy + k*s*s*cl*ly) * dt
		vz += (-k*s*cd*vz + k*s*s*cl*lz) * dt
		x, y, z = x+vx*dt, y+vy*dt, z+vz*dt
		if y <= 0 {
			break
		}
	}
	carry = math.Hypot(x, z) / metersPerYard
	offline = z / metersPerYard
	return carry, carry + roll(carry, math.Atan2(-vy, math.Hypot(vx, vz))*180/math.Pi), offline
}

// roll is a rule of thumb for a normal fairway: shallow landings run out, steep ones stop.
func roll(carry, descent float64) float64 {
	return math.Min(math.Max(50-descent, 1), carry*0.6+1)
}

// puttYards is how far a putt rolls on a medium-fast green (stimp 10).
func puttYards(mph float64) float64 {
	fps := mph * 5280 / 3600
	return fps * fps / 3.6 / 3
}

func rad(d float64) float64 { return d * math.Pi / 180 }
