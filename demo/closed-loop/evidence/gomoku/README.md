# G1-D Gomoku evidence

Astra selected each black move from four current RGB camera views and arm/gripper encoders. Each round began with a submitted complete board and a move. The robot picked one free black stone, approached the selected intersection, and paused for an explicit release decision. Astra then read the board again after the arm returned. The physical scorer evaluated the submissions separately. The repository's freestyle rules supplied the independent winning-point and forced-defense checks.

| Task | Prototype 42 | Frozen seeds 43–45 | Live calls across all four | Latency across all four |
| --- | --- | --- | ---: | ---: |
| v3.1, unique one-move win | Pass | 3/3 | 24 | 238.04 s |
| v3.2, three black turns | Pass | 3/3 | 72 | 731.81 s |

v3.1 used four legal horizontal broken-four positions with distinct winning intersections. Placement error ranged from 0.147 to 0.890 mm. For v3.2 each of the four games began with a unique required block. Every game completed three physical placements with exact pre- and post-move reads. The simulated opponent introduced two white stones after separate requests. The opponent positions each free white piece 12 mm above its chosen empty point, then physics settles it in a labelled clip. The opponent does not operate the robot. These results cover these seeded families of positions.

The grid pitch was 14 mm and the placement limit was 3.5 mm. Individual stones were 11 mm in diameter, 6.8 mm thick and 7 g. Two rectangular 6 × 2.8 × 6 mm pad proxies on the official Dex1 slides gripped each black stone through solver contact. The fixture uses fixed-base G1-D arm/hand visuals, position servos, a generated board and tray, and the reduced tabletop. The fixed high views and the two wrist-mounted views use local camera calibrations. The autonomous simulation replaces the hardware workflow's operator approval with a fresh wrist-image observation and an explicit Astra release action.

All eight runs contain raw policy receipts, inputs, images, physical traces, scores, fast and measured-latency videos, and timing audits. The paired action packets match for every run. Within each task the prototype and all three validation runs share one adapter hash. v3.2 uses a narrower three-well supply tray following a controller-only reach check. The file `v31-frozen.py` archives the exact earlier v3.1 source recorded by the run receipts. The current adapter retains the same v3.1 calibration.

- [Fixture calibration](calibration.json)
- [Controller-only feasibility checks](feasibility.json)
- [Per-trial timing, usage and old-stone motion audit](audit.json)
- [Single-turn prototype](../../runs/gomoku-win-42/result.json)
- [Three-turn prototype](../../runs/gomoku-rounds-42/result.json)

To reproduce the truth-assisted controller check from the repository root, run `.venv/bin/python demo/closed-loop/gomoku_verify.py /tmp/gomoku-feasibility.json --seeds 42`. The live policy runs used `.venv/bin/python demo/closed-loop/run.py VERSION NEW_OUTPUT_DIRECTORY --seed SEED --max-decisions CAP --max-seconds 600`. CAP was 12 for v3.1 and 28 for v3.2. The three-turn trials each used 18 calls.
