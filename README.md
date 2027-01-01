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
- [mesh-checkup](mesh-checkup/): a security app for your own MeshCore nodes. Just
  started; takes over from mesh-privacy.
- [mesh-privacy](mesh-privacy/): what a stranger can learn about your own
  MeshCore nodes. Listens only.

## License

MIT (see [LICENSE](LICENSE)).
