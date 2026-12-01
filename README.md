# Bill Launcher

<p align="center">
  <img src="program_info/BillLauncher.logo.png" width="256" alt="Bill Launcher logo"/>
</p>

**Bill Launcher** is a custom launcher for Minecraft that allows you to easily manage
multiple installations of Minecraft at once.

Bill Launcher is a rebranded distribution of [Prism Launcher](https://github.com/PrismLauncher/PrismLauncher)
(via the [PrismLauncher-cracked](https://github.com/Pegoku/PrismLauncher-cracked) fork),
which is itself a fork of PolyMC / MultiMC. All credit for the original work belongs to
the Prism Launcher, PolyMC and MultiMC contributors; this project is distributed under the
same [GPL-3.0](COPYING.md) license.

## Downloading

Build it from source (see [BUILD.md](BUILD.md)), or grab binaries from the
[Actions builds](https://github.com/evanthiageorgiou-bot/bill-launcher/actions) of this repository.

## Getting started

Install the launcher, add a Microsoft account (or an offline account, as supported by the
upstream fork this project is based on), create an instance, pick a Minecraft version and play.

The app stores its data under:

- Linux: `~/.local/share/BillLauncher/`
- Windows: `%appdata%/BillLauncher/`
- macOS: `~/Library/Application Support/BillLauncher/`

## Building

Bill Launcher builds with CMake and Qt (5.15+ or 6.x). See [BUILD.md](BUILD.md) for
full platform-by-platform instructions:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j$(nproc)
```

## License

- [COPYING.md](COPYING.md) — GPL-3.0 (the license of Prism Launcher, PolyMC, MultiMC and this fork)
- [LICENSE](LICENSE)

## Acknowledgements

Bill Launcher would not exist without:

- [Prism Launcher](https://github.com/PrismLauncher/PrismLauncher) and its contributors
- [PolyMC](https://github.com/PolyMC/PolyMC) and its contributors
- [MultiMC](https://github.com/MultiMC/Launcher) and its contributors
- All the libraries bundled in [libraries/](libraries/)
