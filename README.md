# Radio

Amateur radio tools, one folder per project. Each folder has its own README,
tests and CI workflow.

## Projects

- [antenna-model](antenna-model/): models HF antennas with NEC2 (pattern,
  takeoff angle, gain, impedance, SWR) before changing anything in the yard.
- [band-privileges](band-privileges/): "can I operate here?" for US amateur HF,
  by frequency, mode and license class, citing 47 CFR Part 97.
- [codeplug-check](codeplug-check/): checks a CHIRP CSV channel list for
  out-of-band transmit channels, wrong repeater offsets, missing tones and
  duplicates.
- [foxhunt](foxhunt/): fox hunting tools with an RTL-SDR: live signal meter,
  schedule learning, bearings and a map. Receive only.
- [ft8-forecast](ft8-forecast/) (Skipcast): which band to try for FT8 right
  now, from your own WSJT-X/JTDX data.
- [matchet](matchet/): reads a NanoVNA over USB and explains the measurement in
  plain words.

## Related repositories

- [Wavesift](https://github.com/Battlehippo/wavesift): desktop ESP32 SDR scanner
  for 2.4 GHz (spectrum, waterfall, Bluetooth LE, Zigbee/Thread and Wi-Fi
  activity). Receive only. It lives in its own repository because it is a fork
  of [ESPARGOS/esp-web-sdr](https://github.com/ESPARGOS/esp-web-sdr): staying a
  fork keeps upstream fixes easy to pull in, and its GPL-3.0 license stays
  separate from this repository's MIT license.

## License

MIT (see [LICENSE](LICENSE)).
