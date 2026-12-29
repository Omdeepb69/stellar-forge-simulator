[app]
title = Stellar Forge
package.name = stellarforge
package.domain = com.stellarforge
source.dir = .
source.include_exts = py,png,json,txt,md
source.include_patterns = assets/**
source.exclude_dirs = tests,docs,.git,.github,stella,saves,__pycache__,.mypy_cache,.pytest_cache,.buildozer,bin,p4a_recipes
source.exclude_patterns = *.pyc,*.pyo

version = 0.1.27

requirements = python3,pygame==2.5.2,numpy,pyjnius,android

orientation = landscape, landscape-reverse
fullscreen = 1
# (the notch / cutout area is claimed at runtime: stellar_forge/core/android.py edge_to_edge();
#  python-for-android v2024.01.21 has no --display-cutout option)

# Android permissions (INTERNET for multiplayer)
android.permissions = INTERNET,VIBRATE,ACCESS_NETWORK_STATE,ACCESS_WIFI_STATE,CHANGE_WIFI_MULTICAST_STATE

# Target / min API levels
android.api = 33
android.minapi = 24
android.ndk = 25b

# Pin python-for-android to v2024.01.21 (Python 3.11.5 + compatible numpy/pygame)
p4a.bootstrap = sdl2
p4a.branch = v2024.01.21
p4a.local_recipes = ./p4a_recipes

# App icon & unstretched landscape presplash
presplash.filename = assets/generated/ui/presplash.png
android.presplash_color = #03040c
icon.filename = assets/generated/ui/icon_android.png
# adaptive launcher icon (Android 8+): space background + the Forge ring kept inside the safe zone
icon.adaptive_foreground.filename = assets/generated/ui/icon_android_fg.png
icon.adaptive_background.filename = assets/generated/ui/icon_android_bg.png

# Entry point
entrypoint = main.py

# Build configuration
android.accept_sdk_license = True
# the CI workflow pre-installs a pinned SDK (build-tools 34.0.0, API 33); don't let buildozer
# chase the newest build-tools (a preview that fails to install and leaves aidl missing)
android.skip_update = True
android.archs = arm64-v8a

# Optimise for size
android.release_artifact = apk

[buildozer]
log_level = 2
warn_on_root = 1

