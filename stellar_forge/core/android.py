"""Small bridges to Android services (screen density, vibration, Wi-Fi multicast).

Every function is safe to call anywhere: off Android (or if pyjnius is missing)
it quietly does nothing or returns a sensible default, so desktop builds and
tests never need a phone.
"""
from __future__ import annotations

from .. import config

PHONE_SHORT_SIDE_MM = 68.0          # typical phone held landscape: the short side is ~65-72 mm
_density: tuple[float, float] | None = None
_vibrator = None
_mlock = None


def _activity():
    from jnius import autoclass  # type: ignore[import]
    return autoclass("org.kivy.android.PythonActivity").mActivity


def screen_mm(display_px: tuple[int, int]) -> float:
    """Physical height (short side, landscape) of the screen in millimetres."""
    global _density
    if config.IS_ANDROID and _density is None:
        try:
            dm = _activity().getResources().getDisplayMetrics()
            _density = (float(dm.xdpi), float(dm.ydpi))
        except Exception:
            _density = (0.0, 0.0)
    if _density and _density[1] > 60:
        h_px = min(display_px) if display_px and min(display_px) > 0 else 0
        if h_px:
            mm = h_px / _density[1] * 25.4
            if 40 < mm < 400:                       # ignore nonsense from odd drivers
                return mm
    return PHONE_SHORT_SIDE_MM


def edge_to_edge() -> None:
    """Use the whole screen: draw into the camera notch / cutout (Android 9+) and hide the status
    and navigation bars in sticky immersive mode. Runs on Android's UI thread; the game re-fits
    its canvas when the window grows (Game._sync_display)."""
    if not config.IS_ANDROID:
        return
    try:
        from android.runnable import run_on_ui_thread  # type: ignore[import]
        from jnius import autoclass  # type: ignore[import]
    except Exception:
        return

    @run_on_ui_thread
    def apply():
        try:
            window = _activity().getWindow()
            Build = autoclass("android.os.Build$VERSION")
            if Build.SDK_INT >= 28:
                params = window.getAttributes()
                params.layoutInDisplayCutoutMode = 1          # LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
                window.setAttributes(params)
            View = autoclass("android.view.View")
            flags = (View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                     | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                     | View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY)
            window.getDecorView().setSystemUiVisibility(flags)
        except Exception as exc:                          # never let this stop the game
            print(f"[android] edge_to_edge: {exc}")

    try:
        apply()
    except Exception:
        pass


def vibrate(ms: int) -> None:
    """A short haptic tick (needs the VIBRATE permission)."""
    global _vibrator
    if not config.IS_ANDROID or ms <= 0:
        return
    try:
        if _vibrator is None:
            from jnius import autoclass  # type: ignore[import]
            Context = autoclass("android.content.Context")
            _vibrator = _activity().getSystemService(Context.VIBRATOR_SERVICE)
        _vibrator.vibrate(int(ms))
    except Exception:
        _vibrator = False


def multicast(on: bool) -> None:
    """Android drops LAN broadcast packets unless the app holds a Wi-Fi multicast lock."""
    global _mlock
    if not config.IS_ANDROID:
        return
    try:
        if _mlock is None:
            from jnius import autoclass  # type: ignore[import]
            Context = autoclass("android.content.Context")
            wifi = _activity().getApplicationContext().getSystemService(Context.WIFI_SERVICE)
            _mlock = wifi.createMulticastLock("stellarforge-lan")
            _mlock.setReferenceCounted(False)
        if on and not _mlock.isHeld():
            _mlock.acquire()
        elif not on and _mlock.isHeld():
            _mlock.release()
    except Exception:
        _mlock = False
