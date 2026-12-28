# EliteMining for Linux (experimental beta)

This is an early test version. Some features of the Windows app are missing, and your reports decide what gets fixed first.

## What you need

- A 64-bit PC with Ubuntu 22.04 or newer, or another distribution of similar age.
- A desktop session (X11, or Wayland with XWayland).
- Elite Dangerous installed through Steam (normal or Flatpak Steam), or any install where you can point EliteMining at the journal folder.

## Install

1. Extract the archive where you want to keep EliteMining, for example your home folder:

   ```bash
   tar -xzf EliteMining-*-linux.tar.gz -C ~
   ```

2. Start it:

   ```bash
   ~/EliteMining/Configurator/EliteMining
   ```

The first start takes a little longer while the hotspot database is set up.

EliteMining finds the journal folder of the Steam (Proton) version by itself. With Lutris, Heroic, plain Wine or Snap Steam, choose the journal folder in **Settings**.

**Share to Discord** can copy your mining card only if `wl-clipboard` (Wayland) or `xclip` is installed. Without them, EliteMining opens the card's folder so you can drag the card into Discord.

## Update

Close EliteMining, then extract the new archive to the same place. Your settings, hotspots, reports, bookmarks and ship presets are kept.

EliteMining tells you when a newer Linux version is out and opens its download page. It does not install anything itself.

## Not in this beta

- No VoiceAttack and no voice commands.
- No speech or sound announcements. The voice list is empty and the test buttons do nothing.
- No in-game overlay. The overlay settings can be changed and are saved, but nothing is shown.
- Some small icons show as empty boxes. Colour emoji are left out because they can crash the app on Linux.
- Opening a screenshot's location opens its folder without selecting the file.

## Report a problem

Tell us on [Discord](https://discord.gg/5dsF3UshRR). Please include:

- your distribution and desktop, for example "Fedora, KDE, Wayland"
- how you installed Elite Dangerous
- what you did and what happened
- the newest log file from `~/.elitemining/logs/`

## Remove

Delete the `EliteMining` folder and `~/.elitemining`. This also deletes your reports and bookmarks.
