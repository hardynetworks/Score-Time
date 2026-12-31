package main

// Screen capture (GDI) and Windows' built-in text recognition (Windows.Media.Ocr), called
// directly so the helper stays one small file with nothing to install. Everything is read on
// this PC; pictures are never saved or sent.

import (
	"errors"
	"fmt"
	"image"
	"runtime"
	"syscall"
	"time"
	"unsafe"
)

var (
	user32  = syscall.NewLazyDLL("user32.dll")
	gdi32   = syscall.NewLazyDLL("gdi32.dll")
	combase = syscall.NewLazyDLL("combase.dll")

	pSetDPIAware   = user32.NewProc("SetProcessDPIAware")
	pSetDPIContext = user32.NewProc("SetProcessDpiAwarenessContext")
	pEnumMonitors  = user32.NewProc("EnumDisplayMonitors")
	pGetDC         = user32.NewProc("GetDC")
	pReleaseDC     = user32.NewProc("ReleaseDC")
	pCreateDC      = gdi32.NewProc("CreateCompatibleDC")
	pDeleteDC      = gdi32.NewProc("DeleteDC")
	pCreateDIB     = gdi32.NewProc("CreateDIBSection")
	pSelect        = gdi32.NewProc("SelectObject")
	pDeleteObject  = gdi32.NewProc("DeleteObject")
	pBitBlt        = gdi32.NewProc("BitBlt")
	pGdiFlush      = gdi32.NewProc("GdiFlush")

	pRoInit    = combase.NewProc("RoInitialize")
	pRoFactory = combase.NewProc("RoGetActivationFactory")
	pStrNew    = combase.NewProc("WindowsCreateString")
	pStrDel    = combase.NewProc("WindowsDeleteString")
	pStrRaw    = combase.NewProc("WindowsGetStringRawBuffer")
)

type rect32 struct{ Left, Top, Right, Bottom int32 }

var (
	foundMonitors []image.Rectangle
	monitorProc   = syscall.NewCallback(func(_, _ uintptr, r *rect32, _ uintptr) uintptr {
		foundMonitors = append(foundMonitors, image.Rect(int(r.Left), int(r.Top), int(r.Right), int(r.Bottom)))
		return 1
	})
)

// comPtr is a COM interface pointer; call runs the method at a vtable slot.
type comPtr struct{ vtbl *[64]uintptr }

// The pointers handed over as uintptr must stay put while Windows writes to them.
//
//go:uintptrescapes
func (p *comPtr) call(slot int, args ...uintptr) error {
	r, _, _ := syscall.SyscallN(p.vtbl[slot], append([]uintptr{uintptr(unsafe.Pointer(p))}, args...)...)
	if int32(r) < 0 {
		return fmt.Errorf("Windows error 0x%08X", uint32(r))
	}
	return nil
}

func (p *comPtr) release() {
	if p != nil {
		p.call(2)
	}
}

func (p *comPtr) get(slot int) (*comPtr, error) {
	var out *comPtr
	err := p.call(slot, uintptr(unsafe.Pointer(&out)))
	if err == nil && out == nil {
		err = errors.New("Windows returned nothing")
	}
	return out, err
}

// Method slots start at 6, after IUnknown and IInspectable. Order and ids are from the
// Windows SDK (Windows.Media.Ocr, Windows.Graphics.Imaging, Windows.Security.Cryptography).
var (
	iidOcrStatics    = syscall.GUID{Data1: 0x5BFFA85A, Data2: 0x3384, Data3: 0x3540, Data4: [8]byte{0x99, 0x40, 0x69, 0x91, 0x20, 0xD4, 0x28, 0xA8}}
	iidBitmapStatics = syscall.GUID{Data1: 0xDF0385DB, Data2: 0x672F, Data3: 0x4A9D, Data4: [8]byte{0x80, 0x6E, 0xC2, 0x44, 0x2F, 0x34, 0x3E, 0x86}}
	iidCryptoStatics = syscall.GUID{Data1: 0x320B7E22, Data2: 0x3CB0, Data3: 0x4CDF, Data4: [8]byte{0x86, 0x63, 0x1D, 0x28, 0x91, 0x00, 0x65, 0xEB}}
	iidAsyncInfo     = syscall.GUID{Data1: 0x36, Data4: [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
)

type winReader struct {
	engine, bitmaps, buffers *comPtr
}

func factory(class string, iid *syscall.GUID) (*comPtr, error) {
	u, err := syscall.UTF16FromString(class)
	if err != nil {
		return nil, err
	}
	var h uintptr
	if r, _, _ := pStrNew.Call(uintptr(unsafe.Pointer(&u[0])), uintptr(len(u)-1), uintptr(unsafe.Pointer(&h))); int32(r) < 0 {
		return nil, fmt.Errorf("Windows error 0x%08X", uint32(r))
	}
	defer pStrDel.Call(h)
	var out *comPtr
	if r, _, _ := pRoFactory.Call(h, uintptr(unsafe.Pointer(iid)), uintptr(unsafe.Pointer(&out))); int32(r) < 0 {
		return nil, fmt.Errorf("%s: Windows error 0x%08X", class, uint32(r))
	}
	return out, nil
}

// newReader must be used from the goroutine that made it.
func newReader() (Reader, error) {
	runtime.LockOSThread()
	// Real pixels on every monitor, also when they have different scaling (a laptop and a projector).
	if pSetDPIContext.Find() != nil {
		pSetDPIAware.Call()
	} else if ok, _, _ := pSetDPIContext.Call(^uintptr(3)); ok == 0 { // -4: per monitor, version 2
		pSetDPIAware.Call()
	}
	if err := combase.Load(); err != nil {
		return nil, errors.New("this needs Windows 10 or 11")
	}
	pRoInit.Call(1) // multithreaded, so waiting below needs no message loop
	r := &winReader{}
	st, err := factory("Windows.Media.Ocr.OcrEngine", &iidOcrStatics)
	if err != nil {
		return nil, err
	}
	defer st.release()
	if r.engine, err = st.get(10); err != nil { // TryCreateFromUserProfileLanguages
		return nil, errors.New("Windows' text recognition isn't installed. Open Windows Settings, Time & language, Language & region, and add English (United States) with its optional features")
	}
	if r.bitmaps, err = factory("Windows.Graphics.Imaging.SoftwareBitmap", &iidBitmapStatics); err != nil {
		return nil, err
	}
	r.buffers, err = factory("Windows.Security.Cryptography.CryptographicBuffer", &iidCryptoStatics)
	return r, err
}

func (r *winReader) Screens() []image.Rectangle {
	foundMonitors = nil
	pEnumMonitors.Call(0, 0, monitorProc, 0)
	return foundMonitors
}

func (r *winReader) Capture(a image.Rectangle) (*image.Gray, error) {
	w, h := a.Dx(), a.Dy()
	screen, _, _ := pGetDC.Call(0)
	if screen == 0 {
		return nil, errors.New("can't read the screen")
	}
	defer pReleaseDC.Call(0, screen)
	dc, _, _ := pCreateDC.Call(screen)
	defer pDeleteDC.Call(dc)
	info := struct {
		Size                   uint32
		W, H                   int32
		Planes, Bits           uint16
		Compression, SizeImage uint32
		XPpm, YPpm             int32
		Used, Important        uint32
	}{Size: 40, W: int32(w), H: int32(-h), Planes: 1, Bits: 32}
	var bits unsafe.Pointer
	bmp, _, _ := pCreateDIB.Call(screen, uintptr(unsafe.Pointer(&info)), 0, uintptr(unsafe.Pointer(&bits)), 0, 0)
	if bmp == 0 || bits == nil {
		return nil, errors.New("can't read the screen")
	}
	defer pDeleteObject.Call(bmp)
	old, _, _ := pSelect.Call(dc, bmp)
	const srcCopy = 0x00CC0020
	ok, _, _ := pBitBlt.Call(dc, 0, 0, uintptr(w), uintptr(h), screen, uintptr(a.Min.X), uintptr(a.Min.Y), srcCopy)
	pGdiFlush.Call()
	var out *image.Gray
	if ok != 0 {
		out = image.NewGray(image.Rect(0, 0, w, h))
		for i, p := range unsafe.Slice((*[4]byte)(bits), w*h) {
			out.Pix[i] = uint8((int(p[2])*299 + int(p[1])*587 + int(p[0])*114) / 1000)
		}
	}
	pSelect.Call(dc, old)
	if out == nil {
		return nil, errors.New("can't read the screen")
	}
	return out, nil
}

func (r *winReader) Read(img *image.Gray) ([]Word, error) {
	b := img.Bounds()
	var buf, bmp, op, info, res, lines *comPtr
	defer func() {
		for _, p := range []*comPtr{lines, res, info, op, bmp, buf} {
			p.release()
		}
	}()
	if err := r.buffers.call(9, uintptr(len(img.Pix)), uintptr(unsafe.Pointer(&img.Pix[0])), uintptr(unsafe.Pointer(&buf))); err != nil {
		return nil, err
	}
	const gray8 = 62
	if err := r.bitmaps.call(9, uintptr(unsafe.Pointer(buf)), gray8, uintptr(b.Dx()), uintptr(b.Dy()), uintptr(unsafe.Pointer(&bmp))); err != nil {
		return nil, err
	}
	if err := r.engine.call(6, uintptr(unsafe.Pointer(bmp)), uintptr(unsafe.Pointer(&op))); err != nil {
		return nil, err
	}
	if err := op.call(0, uintptr(unsafe.Pointer(&iidAsyncInfo)), uintptr(unsafe.Pointer(&info))); err != nil {
		return nil, err
	}
	for start := time.Now(); ; time.Sleep(5 * time.Millisecond) {
		var status int32
		if err := info.call(7, uintptr(unsafe.Pointer(&status))); err != nil {
			return nil, err
		}
		if status == 1 {
			break
		}
		if status != 0 || time.Since(start) > 10*time.Second {
			return nil, errors.New("text recognition failed")
		}
	}
	var err error
	if res, err = op.get(8); err != nil {
		return nil, err
	}
	if lines, err = res.get(6); err != nil {
		return nil, err
	}
	var out []Word
	err = each(lines, func(line *comPtr) error {
		words, err := line.get(6)
		if err != nil {
			return err
		}
		defer words.release()
		return each(words, func(w *comPtr) error {
			var box [4]float32
			var s uintptr
			if err := w.call(6, uintptr(unsafe.Pointer(&box))); err != nil {
				return err
			}
			if err := w.call(7, uintptr(unsafe.Pointer(&s))); err != nil {
				return err
			}
			defer pStrDel.Call(s)
			var n uint32
			raw, _, _ := pStrRaw.Call(s, uintptr(unsafe.Pointer(&n)))
			if n > 0 {
				text := syscall.UTF16ToString(unsafe.Slice(*(**uint16)(unsafe.Pointer(&raw)), n))
				out = append(out, Word{text, float64(box[0]), float64(box[1]), float64(box[2]), float64(box[3])})
			}
			return nil
		})
	})
	return out, err
}

func each(list *comPtr, f func(*comPtr) error) error {
	var n uint32
	if err := list.call(7, uintptr(unsafe.Pointer(&n))); err != nil {
		return err
	}
	for i := uint32(0); i < n; i++ {
		var p *comPtr
		if err := list.call(6, uintptr(i), uintptr(unsafe.Pointer(&p))); err != nil {
			return err
		}
		err := f(p)
		p.release()
		if err != nil {
			return err
		}
	}
	return nil
}
