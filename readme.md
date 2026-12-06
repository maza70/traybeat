<img src="docs/images/traybeat.png" width="96" alt="TrayBeat">

# TrayBeat

TrayBeat is a small application that appears in the system tray as a small icon.

This small application lets you play web radio stations and M3U playlists without having a media player window getting in the way. It was primarily developed to let you listen to your favorite music uninterrupted in the background while still keeping control of the player.

## What can TrayBeat do?

- Runs in the background as a tray icon.
- Can be controlled via the tray icon.
- Supports the D-Bus StatusNotifierItem interface.
- Supports MPRIS (Media Player Remote Interfacing Specification), allowing TrayBeat to integrate with the system. Desktops such as KDE can therefore also support the keyboard's media keys.
- Recognizes common ICY metadata tags from web radio stations.
- Supports computer suspend and resume, and automatically reconnects afterwards.
- Supports dark and light themes.
- Provides an extensive station configuration interface.
- Includes an integrated media player interface that can be opened when needed.
- Provides a D-Bus interface that can be used to control TrayBeat remotely.
- Stations can be configured with a gain value to keep all stations at the same volume level.
- Automatically mute/unmute traybeat when matching applications play audio.
- The tray icon supports the following actions:
    - Left mouse button: next web radio station or next track in the playlist.
    - Middle mouse button: stop/play.
    - Right mouse button: opens the context menu with all configured stations and TrayBeat actions.
    - Mouse scroll: Volume up/down (only if the desktop environment support it like KDE with X11)

## Requirements

- GStreamer installed.
- A browser installed.
- Optional: A GNOME extension to support the StatusNotifierItem interface, e.g. the `gnome-shell-extension-appindicator` extension.

- Optional: An extension that implements MPRIS (Media Player Remote Interfacing Specification).

## Installing the AppImage

TrayBeat is also provided as an AppImage, but without GStreamer integration. GStreamer must be installed manually beforehand if it is not already installed. (Common desktop environments already include all the required libraries.)

### Debian

```bash
sudo apt update
sudo apt install gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-plugins-ugly gstreamer1.0-libav glib-networking
```

### Fedora

```bash
sudo dnf install gstreamer1 gstreamer1-plugins-base gstreamer1-plugins-good gstreamer1-plugins-ugly-free gstreamer1-libav glib-networking
```

Once the dependencies are installed, you can copy the `traybeat<Version>-x86_64.AppImage` file to any location and make it executable with `chmod +x traybeat<Version>-x86_64.AppImage`. TrayBeat can then be started normally.

### Install desktop file 
You can install or uninstall the desktop entry for your current user with the following commands:
```
# install desktop file
traybeat<Version>-x86_64.AppImage --install_appimage

# uninstall desktop file
traybeat<Version>-x86_64.AppImage --uninstall_appimage
```
**Please note that the desktop entry points to the current AppImage file. It will no longer work if the AppImage is renamed or moved.**



## Installation as a Flatpak

If you want to install TrayBeat as a Flatpak.

```
# first install
flatpak install --user de.maza.traybeat_<Version>.flatpak

# update install
flatpak install --user de.maza.traybeat_<Version>.flatpak`.
```

Flatpak has the advantage that it requires no dependencies from the host system.

## Installing as a DEB or RPM package

You can also easily install TrayBeat on your system using a DEB or RPM package. This will automatically install all additional packages required. Download the release from GitHub and save it in any directory.

### Debian based

```
sudo apt update

# first install
sudo apt install ./traybeat_<version>_amd64.deb

# Update
sudo apt install --reinstall ./traybeat_<version>_amd64.deb
```

### Fedora based

```
# first install
sudo dnf install ./traybeat_<version>_amd64.rpm

# Update
sudo dnf reinstall ./traybeat_<version>_amd64.rpm

```

## Uninstalling the configuration,cache and state

### If it was installed as a deb, rpm, or AppImage
```bash
rm -rf ~/.config/de.maza.traybeat
rm -rf ~/.cache/de.maza.traybeat
rm -rf ~/.local/state/de.maza.traybeat
```
### If it was installed as a Flatpak
```bash
rm -rf ~/.var/app/de.maza.traybeat
```

## Supported desktops

TrayBeat has been tested in the following environments:

- Debian 13 with KDE Plasma 6.3.6
- Ubuntu 26.04.1 LTS with GNOME 50
- Fedora 44 with KDE Plasma 6.8.2

Other Linux systems and desktop environments are also supported, provided they implement the D-Bus [StatusNotifierItem](https://specifications.freedesktop.org/status-notifier-item/latest-single/) interface, or a plugin implements this interface.

### gnome install appindicator
For Traybeat on GNOME, you need the AppIndicator extension. Please install it as shown.
```
sudo dnf install gnome-shell-extension-appindicator
# reboot the system
gnome-extensions enable appindicatorsupport@rgcjonas.gmail.com
```

## Controlling TrayBeat from the command line

### Show available methods

```bash
busctl --user introspect de.maza.traybeat.player /de/maza/traybeat
```

### Examples

```bash
busctl --user call de.maza.traybeat.player /de/maza/traybeat de.maza.traybeat.player Next

busctl --user call de.maza.traybeat.player /de/maza/traybeat de.maza.traybeat.player Previous

busctl --user call de.maza.traybeat.player /de/maza/traybeat de.maza.traybeat.player PauseToogle

busctl --user call de.maza.traybeat.player /de/maza/traybeat de.maza.traybeat.player Stop

busctl --user call de.maza.traybeat.player /de/maza/traybeat de.maza.traybeat.player Play
```

## TrayBeat command-line options

TrayBeat can be started with various options. For a list of options and their descriptions, run:
```
# if installed
traybeat --help

# if appImage
traybeat<Version>-x86_64.AppImage --help

# if flatpack
flatpak run de.maza.traybeat --help

``` 

## Auto mute/resume
Traybeat includes a unique feature that automatically pauses playback when another application plays audio and resumes automatically once that application pauses or stops its audio output. To enable this feature, simply configure the application name, traybeat will then monitor in the background whether those applications are playing audio and react accordingly.

Find the application name (the application must be actively playing audio):
```
pactl list sink-inputs | sed -n 's/^[[:space:]]*application\.name = "\(.*\)"/\1/p'
```
Auto mute/resume in action (please enable audio):
<video src="https://github.com/user-attachments/assets/4b61125c-79d0-4120-aeab-78639ae5f3ee"
       controls
       playsinline
       width="100%">
</video>





## MPRIS Interface 

TrayBeat supports the [MPRIS D-Bus Interface Specification](https://specifications.freedesktop.org/mpris/latest/).
This interface allows other plugins and applications to control TrayBeat and display information about it, for example through the KDE Plasma Media Player widget.
<img src="docs/images/media.jpg" alt="TrayBeat">


## Screenshots

<img src="docs/images/traybeat_desktop.jpg"  alt="TrayBeat">

# Support & Feedback
If you enjoy this project, I would really appreciate it if you could leave a ⭐ on GitHub. 
It helps the project gain visibility and motivates me to keep improving it.
    
If you have any feedback, suggestions for improvements, or encounter a bug, please feel free to open an issue on GitHub.

Thanks for your support! 



