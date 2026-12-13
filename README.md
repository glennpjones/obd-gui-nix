# odb-gui-nix

Basic GUI for reading engine fault codes and live data over OBD-II, using an OBDLink EX (USB) adapter.

![OBD viewer in demo mode](docs/screenshot.png)

## Run

Plug in the adapter, turn the ignition on, then:

```bash
scripts/run_obd.sh          # real car on /dev/ttyUSB0
scripts/run_obd.sh --demo   # fake car, no adapter needed
```

Your user needs to be in the `dialout` group.

## Limits

Generic OBD-II only: engine/emissions codes and live data. Clearing codes also resets the readiness monitors.

## Troubleshooting

Test the adapter by hand:

```bash
nix-shell -p picocom --run "picocom -b 115200 /dev/ttyUSB0"
```

Type `ATZ`, `ATSP0`, `0100`. Quit with Ctrl-A Ctrl-X.
