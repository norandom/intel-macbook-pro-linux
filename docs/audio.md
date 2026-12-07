# Audio

Three independent parts: a 3D chain for music headphones (`tasks/audio_effects.py`, EasyEffects),
a DSP for the built-in speakers (`tasks/speaker_dsp.py`, WirePlumber) and control of a
Sennheiser BTD 700 dongle (`tasks/btd700.py`). None of them touches the
system PipeWire, WirePlumber or ALSA UCM files; everything is per user, except one udev rule
for the dongle.

## Headphone presets

EasyEffects runs as a user service in both sessions: wanted by `hypr-desktop.target` in
Hyprland and by `plasma-workspace.target` in KDE.

Every preset starts from the same chain: AutoEq correction for the Bose QC35, bass enhancer,
crossfeed, a binaural convolver (MIT KEMAR at 85 % wet) and a limiter at -1 dB. The variants
add a room:

| Config `music_preset` | `hypr-3d` | What it adds |
|---|---|---|
| `plain` (default) | `plain` | Nothing: the 3D chain on its own |
| `room` | `room` | Short room reverb, more spherical, closest to Boom3D |
| `stage` | `stage` | More space than room, vocals kept in front (my pick) |
| `room+` | `plus` | Room plus exciter and a gentle maximizer |
| `auditorium` | `auditorium` | A measured head-and-room response (ASH Listening Set, CC BY-NC-SA, downloaded at deploy) |

I tuned it on Therion and Hans Zimmer, so dense passages keep their punch instead of turning
into mush.

```sh
hypr-3d stage    # switch the preset live
hypr-3d off      # effects off for a straight A/B comparison
hypr-3d on
hypr-3d status
```

`music_boost_db` adds level for the music headphones (+2 dB is about 20 % louder); the limiter
still caps peaks.

## Music headphones vs headsets

The deploy treats some Bluetooth devices as music headphones:

- they get the configured preset automatically when they connect;
- they're trusted, so A2DP reconnects by itself;
- they stay in A2DP music mode, never the call profile, and their microphone never becomes the
  default input.

Which devices: `music_headphones = ["My QC35"]` (names or MACs as shown by
`bluetoothctl devices`). Unset, every paired Bose device counts. Everything else, a headset such
as AirPods, stays a normal headset that can take calls. The internal mic and speakers work for
calls without any of this.

Pair the headphones first, then re-run `tasks/audio_effects.py`. `music_codec = "sbc_xq"` sounds
cleaner but can tick when Wi-Fi is on 2.4 GHz.

The built-in speakers and the T2 headphone jack always load the empty `Bypass` preset, and so
does any device the deploy doesn't know.

## Sennheiser BTD 700 dongle

The BTD 700 is a USB sound card that does the Bluetooth itself (aptX Lossless, aptX Adaptive,
LC3). Linux sees a sink called "BTD 700 Analog Stereo"; the headphones behind it never show up
in the Bluetooth settings, and they pair with the dongle's button. Sound works without any
setup. With `btd700 = true` the deploy adds what Sennheiser's Dongle Control app does on other
systems, built from [btd700ctl](https://github.com/sobalap/btd700ctl) (source in
`files/btd700`):

- `btd700d` runs in the background: while headphones are connected the dongle is the default
  output, and the previous output comes back when they disconnect;
- the dongle's sink loads the `music_preset`, like the music headphones above (I use it with a
  Bowers & Wilkins Px8 S2);
- `btd700_audio_mode` is written to the dongle: `"high_quality"` (default), `"gaming"` for low
  latency, or `"broadcast"`;
- `btd700mon` shows what the link is doing, e.g.
  `Streaming Audio  codec: aptX Lossless  44.1 kHz / 16-bit  mode: High Quality`.

Plug the dongle in before the deploy, so the preset and the mode can be applied. Only the
logged-in user may talk to the dongle's control interface. The status LED can't be switched
off: the dongle has no command for it.

Re-run: `.venv/bin/pyinfra @local tasks/btd700.py --use-sudo-password`, then
`tasks/audio_effects.py`.

## Speaker DSP (MacBookPro16,1)

The six built-in speakers sound thin on Linux without processing. With `speaker_dsp = true` they
get the t2linux DSP from [lemmyg/t2-apple-audio-dsp](https://github.com/lemmyg/t2-apple-audio-dsp):
an FIR crossover, bass enhancement (bankstown) and a limiter, similar to what macOS does behind
the scenes. It's a WirePlumber drop-in for the speakers only, so it works in KDE and Hyprland.

The task checks the DMI model and does nothing on other Macs. `speaker_dsp = false` and a re-run
removes the drop-in. Each change restarts WirePlumber, so audio blips once.

## Change it

| You want | Change |
|---|---|
| Another preset by default | `music_preset` |
| Other headphones counted as music headphones | `music_headphones` |
| An EQ curve for your own headphones | replace the file in `files/audio-effects/autoeq/` (an AutoEq `ParametricEQ.txt`) and update `AUTOEQ_FILE` and `AUTOEQ_SHA256` in `manage/audio_effects.py` |
| Different chain or room settings | the `preset_*` functions in `manage/audio_effects.py` |
| Speaker DSP on or off | `speaker_dsp` |

Without your own AutoEq file, any headphones in `music_headphones` get the QC35 correction curve.
That's deliberate: the QC35 and AirPods have a similar enough sound signature that one profile
serves both for music. To use it with AirPods, add their name to `music_headphones`. They then
stay in music mode, so calls on them need the internal mic, or leave them out on call days.

## AirPods extras

[LibrePods](https://github.com/kavishdevar/librepods) is a Linux tray app (plus `librepods-ctl`)
that talks Apple's AirPods protocol: battery for each bud and the case, switching between noise
cancelling and transparency, ear detection. AirPods Pro 2 are fully supported, older models
get battery and basic controls. It isn't installed by this repo yet; it's still in active
development, so check its README for your model first.

Re-run: `.venv/bin/pyinfra @local tasks/audio_effects.py --use-sudo-password` (and
`tasks/speaker_dsp.py` for the speakers).
