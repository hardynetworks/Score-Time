//go:build !windows

package main

import "errors"

func newReader() (Reader, error) { return nil, errors.New("reading the screen only works on Windows") }
