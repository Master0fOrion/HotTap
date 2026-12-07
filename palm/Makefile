# HotTap for Palm OS 5. Needs prc-tools (m68k-palmos-gcc), pilrc and the Palm OS SDK 5r4.
# Linux / WSL:  make            (SDK path: make SDK=/path/to/sdk-5r4/include)
SDK    ?= /opt/palmdev/palm-os-sdk/sdk-5r4/include
INCS   = -I$(SDK) -I$(SDK)/Core -I$(SDK)/Core/System -I$(SDK)/Core/UI -I$(SDK)/Core/Hardware \
         -I$(SDK)/Dynamic -I$(SDK)/Libraries -I$(SDK)/Libraries/PalmOSGlue -I$(SDK)/Extensions \
         -I$(SDK)/Extensions/ExpansionMgr -I$(SDK)/Extensions/Bluetooth
CC     = m68k-palmos-gcc
CFLAGS = -O2 -Wall $(INCS)

hottap.prc: hottap res.stamp
	build-prc -n HotTap -c PCht -o $@ hottap res/*.bin

hottap: main.c render.c hottap.c assets.h hot_assets.h
	$(CC) $(CFLAGS) -o $@ main.c

res.stamp: hottap.rcp slider_armlet.dat font_F14.dat font_F22.dat font_B17.dat font_I30.dat font_L84.dat font_M84.dat hot_icon1.bmp hot_icon8.bmp hot_icon8hd.bmp
	rm -rf res && mkdir res
	pilrc -q -I . hottap.rcp res
	touch $@

clean:
	rm -rf hottap hottap.prc res res.stamp
