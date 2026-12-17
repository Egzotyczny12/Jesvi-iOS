//go:build !linux

// SPDX-License-Identifier: MIT
package main

import (
	"errors"
	"os"
	"time"
)

type linuxDevice struct{ sibling bool }

// Device properties are unavailable on host platforms; this keeps the shared
// installer state machine compilable while every host backend remains read-only.
func prop(string) string { return "" }

func openRecovery(Config, *os.File, func(string)) (*linuxDevice, error) {
	return nil, errors.New("device installation requires Linux arm64 TWRP")
}
func (*linuxDevice) OpenWritable(string) (Target, error) {
	return nil, errors.New("no device backend on host")
}
func (*linuxDevice) CheckSafe() error { return errors.New("no device backend on host") }
func (*linuxDevice) CheckData() error { return errors.New("no device backend on host") }
func (*linuxDevice) dataState() (bool, bool, error) {
	return false, false, errors.New("no device backend on host")
}
func (*linuxDevice) Close() error { return nil }
func confirmKeys(string, func(string), bool) error {
	return errors.New("physical keys unavailable on host")
}
func warmPause(time.Duration) error { return nil }
func (*linuxDevice) plan() (releasePlan, error) {
	return releasePlan{}, errors.New("no device backend on host")
}
func (*linuxDevice) release(func(string)) error { return errors.New("no device backend on host") }
func (*linuxDevice) readHead(string, int) ([]byte, error) {
	return nil, errors.New("no device backend on host")
}
