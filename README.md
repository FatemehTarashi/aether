# aether

**English** | [فارسی](README.fa.md)

A single-file terminal particle simulation and generative ambient synth written in Python (standard library only).

Particles orbit gravity sources on a truecolor Unicode Braille canvas (`2x4` subpixels per cell) and pluck tuned vertical strings as they cross them, streaming stereo PCM audio directly to `paplay` or `aplay`.

```text
 ✦ A E T H E R   Binary Waltz · Nebula  │  ◎ 24:18 (inhale)       G:+1.0x  │  ♪+PAD ▄▆  │  210 pts 
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠂⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⢀⣀⠤⠤⠀⠠⢄⡀⠀⠀⠁⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⣀⣀⠀⠀⡀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⡀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⣠⠖⠉⢀⣠⠤⠄⢀⣀⠈⠑⢦⡀⠀⠀⠀⡇⠀⠀⠀⠀⡠⠞⠉⠁⠀⠀⠀⠉⠙⠦⡀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠐⠃⠀⠰⠉⠀⠀⡄⠀⠈⠱⡄⠀⢳⠀⠀⠀⡇⠀⠀⠀⠘⠁⠀⠀⠀⠀⡄⠀⠀⠀⠀⠘⡄⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠁⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⢰⡀⠀⢧⠀⠀⠉⠏⠁⠀⢠⠁⠀⣀⠀⠀⠀⡇⠀⠀⠀⢇⠀⠀⠀⠀⠉⠏⠁⠀⠀⠀⢀⠁⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⢀⠀⠀⠀⡇⠀⠀⠀⠳⣄⠀⠙⠒⠀⠤⠴⠚⠁⢀⡴⠃⠀⠀⠀⡇⠀⠀⠀⠈⠣⣄⠀⠀⠀⠀⠀⠀⢀⡤⠋⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠄⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠉⠒⠤⠀⠠⠤⠔⠊⠁⠀⠀⠀⠀⠀⡇⠀⠀⠀⡀⠀⠈⠉⠃⠀⠐⠒⠋⠉⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀
⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⠀⡇⠀⠀⠀⠀⠀⠀⠀⠀⠀
 [1-5] Scene  [Space] Supernova  [Drag/Scroll] Gravity  [D] Drone  [S] Harp  [P] Palette  [Q] Quit 
```

## Features
- **Braille subpixel rendering**: `2x4` dot matrix per character cell with 24-bit RGB color blending, background starfield, ripples, and `DEC 2026` synchronized terminal updates (~36 FPS).
- **Procedural stereo audio**: synthesizes pentatonic/Lydian bell tones (`220 Hz` to `880 Hz`) with a 12 ms soft attack, exponential decay, and two delay taps (`210 ms`, `420 ms`), panned left/right based on string position. No audio files or external packages.
- **Mouse and anti-gravity support**: SGR terminal mouse tracking for dragging particles, right-clicking to place new gravity sources, and scrolling down to invert gravity into repulsors.
- **Background drone & Pomodoro timer**: optional stereo `A2 + E3` pad (`D`) and a 25-minute focus timer with an 8-second breathing ring (`F`).

## Usage
Requires Python 3.10+ and a truecolor terminal (Kitty, Alacritty, WezTerm, Ghostty, GNOME Terminal, Konsole, iTerm2, tmux, etc.).

```bash
python3 aether.py
```

On Linux, audio plays automatically through `paplay` (PulseAudio / PipeWire) or `aplay` (ALSA). If neither is installed, the visual simulation still runs normally (`♪ N/A`).

To run the non-interactive sanity check:

```bash
python3 aether.py --test
```

## Controls

| Key / Mouse | Action |
| :--- | :--- |
| Left-click / drag | Pull particles toward cursor and emit sparks |
| Right-click or `W` | Add a gravity star (`✦`) |
| Scroll wheel or `+` / `-` | Adjust gravity (`< 0` switches stars to repulsion `◌`) |
| `0` | Reset gravity multiplier to `+1.0x` |
| `1` - `5` | Switch presets (Binary Waltz, Spiral Nebula, Zen Rain, Event Horizon, Lissajous Loom) |
| `Space` | Central particle burst |
| `P` | Cycle color palettes (Nebula, Ember, Aurora, Sakura, Mono) |
| `S` | Toggle harp strings |
| `D` | Toggle stereo background drone |
| `M` | Mute / unmute audio |
| `F` | Toggle 25-minute focus timer and breathing ring |
| `K` / `C` | Pause simulation (`K`), clear particles (`C`) |
| `?` / `H` | Toggle extended controls hint |
| `Q` / `Esc` | Quit and restore terminal state |

## Security Notes
- Zero third-party dependencies, no network calls, and no filesystem writes.
- `paplay`/`aplay` are resolved from system paths (`/usr/bin`, `/bin`, `/usr/local/bin`), rejecting binaries in the current working directory, and spawned with `shell=False` and `close_fds=True`.
- Terminal input strips CSI, SS3, and OSC escape sequences with bounded quantifiers and caps processed events per frame so large clipboard pastes or multi-byte keys do not misfire commands or stall the loop.
- No external input or environment strings are echoed into ANSI output.
- `SIGWINCH`, `SIGTERM`, and `SIGHUP` use atomic flags so `termios` and mouse tracking always reset cleanly on exit.

<details>
<summary>Built by Gemini Carbon in ~3 minutes under a 5-minute stopwatch challenge (click for design notes)</summary>

This project started from a single prompt: *"Build an attractive minimal app in 5 minutes. If it goes past 5 minutes, I'm hitting Stop."* The only constraints picked up front were **"surprise me with the concept"** and **"run it in the terminal."**

- **Timeline**: The initial working version (orbital physics, Braille renderer, mouse support, focus timer, and live PCM synth) was written and PTY-tested in about 2.5 minutes. With roughly 2 minutes left on the clock, a second pass added stereo panning, two-tap echo, background drone, shockwave ripples, mouse-wheel anti-gravity, and the Lissajous preset. Input/subprocess hardening was added afterward during security review.
- **Why zero dependencies and no audio files**: Under a 5-minute deadline in a sandboxed environment without network access, relying on `pip` packages or external `.wav` assets adds failure modes. Precomputing 1.25-second sine/overtone buffers in memory (~35 ms at startup) and piping raw `s16le` PCM to `paplay`/`aplay` kept everything in one self-contained file.
- **Why Unicode Braille (`2x4`)**: Standard ASCII cells are too coarse for smooth orbital curves. Packing `2x4` subpixels into `U+2800..U+28FF` gives 8x spatial resolution while keeping Python frame generation under 1 ms.
- **Why a pentatonic/Lydian scale**: Most terminal apps are silent, so tying particle trajectories directly to spatial sound was the main surprise. Tuning the strings to `A, B, D, E, F#` ensures random simultaneous crossings always form consonant intervals rather than dissonance.

</details>

## License
Licensed under [`MITNC-1.1`](LICENSE) (`LicenseRef-MITNC-1.1`), MIT + No Capture License. See [the-shop/mitnc](https://github.com/the-shop/mitnc) for details.
