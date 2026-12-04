# G1-D Dex1 cylinder manipulation in Isaac Lab

The stock Cylinder task ran with CPU PhysX, its official G1-D, PackingTable, free 0.4 kg cylinder and local copy of the warehouse. All actions were issued by joint name to the dedicated stepped simulator on loopback. The controller reads the initial cylinder pose and computes the target 25 mm back and 100 mm to the right in the pre-motion base frame. This target is local to each initial placement.

| Seed | Maximum bottom clearance | Final center error | Stationary in final second |
| --- | ---: | ---: | --- |
| 8 | 80.3 mm | 2.5 mm | Yes |
| 42 | 81.3 mm | 3.3 mm | Yes |
| 9 | 80.2 mm | 2.3 mm | Yes |
| 0, original hold | 81.5 mm | 12.3 mm | No |
| 0, repeated with longer hold | 81.6 mm | 12.3 mm | Yes |

Three of four initial runs passed the one-second stability test. Repeating seed 0 with 5.5 s of settling gave a pass on all four placements with the extended observation. No automatic reset occurred during any accepted trial. During earlier controller tuning, a grasp point ahead of the physical finger pads missed the cylinder once and toppled it once. Those traces are retained under `tuning-01` and `tuning-02`. Seed 8 was used during tuning and is part of the four-placement evaluation.

The final driver uses a grasp site 154 mm forward of the measured left wrist, within the distal pad surfaces in the composed Isaac robot geometry. Its 0.39 rad forward waist pitch reaches the sampled points. After the close command the finger slides held near 19 mm under load, then opened to approximately 41 mm at release. Forward kinematics from the recorded joints places the withdrawn grasp site at least 121 mm from the final object center. Hardware was not used.

The stock API reports positions to 0.1 mm and quaternions to five decimals. Each 20 Hz sample records the stock free-object pose, base pose, grasp-site FK and both finger slides. Independent analysis computes the physical bottom from the upright cylinder's 175 mm half-height, 18 mm radius and measured axis at every sample. A pass requires a 50 mm lift, final center within 50 mm of the predeclared target, opening and withdrawal, and a full second under 5 mm/s and 0.05 rad/s with bottom height within 1 mm of the table. Final axis tilt was below 0.004 degrees in each accepted trial. Table support and gripping are inferred from pose, joint closure and motion. The stock API does not publish contact forces or contact pairs. The accompanying MuJoCo runs record direct solver contacts independently.

To reproduce, start a dedicated session in one terminal from the repository root, then run the second block in another terminal once the probe produces `step.json`. Use a fresh path for each run.

```bash
bash demo/v2/official/launch-env.sh cylinder artifacts/isaac-preflight/v2-official/repeat-stock --hold 600
```

```bash
driver=demo/v2/official/cylinder
run=artifacts/isaac-preflight/v2-official/repeat-8
OPENBLAS_NUM_THREADS=1 .venv/bin/python "$driver/drive_cylinder.py" \
  artifacts/isaac-preflight/v2-official/repeat-stock "$run" --seed 8
.venv/bin/python "$driver/assess.py" "$run" "$run/published" --seed 8
```

Repeat with seeds 42, 0 and 9. Add `--settle-ticks 550` to the driver for the extended seed-0 hold. A stock reset randomizes the cylinder reproducibly. The provider re-establishes a hovering base after each reset, so exact traces may vary across session histories. The acquisition session retained every trial in a single simulator instance.
