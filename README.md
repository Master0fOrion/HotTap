# HotTap

**A Stream Deck made from a Palm.** HotTap turns a Palm OS 5 handheld into a touch macro pad for Windows:
up to 8 pages of 12 keys with icons that press key combinations, control media and volume, launch programs,
lock the PC and drive **OBS** (record, stream, scenes, mute) - keys light up with OBS's state.

<table><tr><td align="center"><img src="docs/page_stream.jpg" width="140" alt="Stream page"><br><sub>Stream page</sub></td><td align="center"><img src="docs/page_media.jpg" width="140" alt="Media page"><br><sub>Media page</sub></td><td align="center"><img src="docs/page_work.jpg" width="140" alt="Work page"><br><sub>Work page</sub></td><td align="center"><img src="docs/connecting.jpg" width="140" alt="Connecting"><br><sub>Connecting</sub></td><td align="center"><img src="docs/loading.jpg" width="140" alt="Loading keys"><br><sub>Loading keys</sub></td><td align="center"><img src="docs/connected.jpg" width="140" alt="Connected"><br><sub>Connected</sub></td><td align="center"><img src="docs/landscape.jpg" width="140" alt="Landscape"><br><sub>Landscape</sub></td></tr></table>

* Pages switched with the 5-way, a tap on the arrows or the page list
* Status board: OBS recording time, FPS, CPU, current scene
* Palm OS 5.2-style HotSync-like connect animation; portrait and landscape

## Keys
Double-click the tray icon (or right-click -> **Configure keys...**) to open the key editor:
page tabs and the 4x3 key grid on the left, actions on the right. Drag an action onto a key,
drag keys to swap them, and set the title, icon, hotkey (press **Record** and type it), app or file,
OBS scene or input, and when the key lights up. Every change is saved at once; the Palm updates within a second.

<img src="docs/editor.png" width="640" alt="HotTap key editor">

Under the hood it is `%APPDATA%\HotTap\hottap.json`, which can also be edited by hand
(tray menu -> *Settings*):
```json
{"label": "Mic", "icon": "mute", "do": {"obs": {"req": "ToggleInputMute", "inputName": "Mic/Aux"}}, "lit": "mute:Mic/Aux"}
{"label": "Shot", "icon": "shot", "do": {"keys": "win+shift+s"}}
{"label": "Vol +", "icon": "vol+", "do": {"media": "vol+"}}
{"label": "Calc", "icon": "calc", "do": {"run": "calc.exe"}}
```
Actions: `keys`, `media` (`play next prev stop mute vol+ vol-`), `run` (program, file, folder or URL), `lock`,
`obs` (any obs-websocket v5 request). Lights (`lit`): `rec`, `live`, `vcam`, `mute:<input>`, `scene:<scene>`.
Icons: `mic mute rec web live chat scene play next vol shot lock term calc prev pause stop vol- vol+ star folder
desk power cam replay gear`.

**OBS**: OBS 28+, *Tools -> WebSocket Server Settings* -> enable; put the port and password into the `obs`
section of `hottap.json` (stored as plain text on your PC).

## What you need

* A **high-density Palm OS 5** handheld. Developed and tested on a **Tungsten T3**
  (portrait, landscape and the slider are supported); other 320x320 / 320x480 Palm OS 5 devices should work.
* The **USB cradle or HotSync cable**.
* **Windows 10 or 11** (64-bit).

## Install

### 1. The Palm app
Copy `HotTap.prc` to the Palm (SD card -> `PALM\Launcher`, then copy it to the handheld with the
Launcher's *Copy* menu, or install it with HotSync **before** step 2).

### 2. The USB driver (once per PC)
Palm OS 5 handhelds use the Palm USB protocol; HotTap.exe talks to it through **WinUSB**.
1. Start HotTap on the Palm and put it in the cradle, so Windows sees the device (USB ID `0830:xxxx`).
2. Run [Zadig](https://zadig.akeo.ie/), *Options -> List All Devices*, pick the Palm handheld,
   choose **WinUSB** and press *Replace Driver* / *Install Driver*.

Note: with WinUSB the Palm Desktop HotSync conduit no longer sees the handheld over USB.
To go back, uninstall the device in Device Manager (tick *delete the driver*) and reinstall Palm Desktop.

### 3. The Windows program
Run `HotTap.exe` (from the Releases page, or build it - see below). It sits in the tray:
right-click for the status, the log, the settings file and **Start with Windows**.
Start HotTap on the Palm and it connects within a couple of seconds.

`HotTap.exe --console` runs without the tray and prints the log.

## Files on the PC
* Settings: `%APPDATA%\HotTap\config.json` (tray menu -> *Settings*)
* Log: `%LOCALAPPDATA%\HotTap\hottap.log`

## Build from source

**Palm app** (Linux or WSL): needs [prc-tools-remix](https://github.com/jichu4n/prc-tools-remix),
`pilrc` and the Palm OS SDK 5r4 (`palm-os-sdk`).
```
cd palm
make SDK=/path/to/palm-os-sdk/sdk-5r4/include
```
The fonts and icons in `palm/` are pre-rendered 4-bit bitmaps (`font_*.dat`, `*_assets.h`).

**Windows program** (Python 3.9+):
```
cd pc
pip install -r requirements.txt
python hottap.py --console        # run from source
build_exe.bat                       # -> pc\dist\HotTap.exe
```

## How it works
The Palm app opens the cradle's USB port with the Serial Manager, using its creator code (`PCht`)
as the port's function, so the PC program finds its own app among the Palm's USB ports
(`GetExtConnectionInfo`) and claims it with libusb. Packets are `A5 5A <type> <body>`;
see the top of `pc/hottap.py` and `pc/palmlink.py`. The Palm draws everything itself into a 16-bit offscreen
window and copies it to the screen.

Sister projects: [**TungStat**](https://github.com/Master0fOrion/TungStat) (PC monitor), [**TungSign**](https://github.com/Master0fOrion/TungSign) (signature pad), [**HotTap**](https://github.com/Master0fOrion/HotTap) (macro pad).
Each runs on its own; they can be installed side by side.

## License
MIT - see `LICENSE`. Palm, Tungsten and HotSync are trademarks of their respective owners;
this project is not affiliated with them. `slider_armlet.dat` is built from palmOne's SDK sample code.
