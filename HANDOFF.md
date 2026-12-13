# HANDOFF (Last Updated: 2026-12-13)

- **Phase:** V12-30 3D + light on branch `v1.2/V12-30-space` (ADR-119, ADR-120). The user put
  3D first; floor = `../kinetix-work/refs/e33_ref.mp4` (EDIT_PLAYBOOK §20).
- **Built:** 3D layers + `s.camera`, `k.world(THREE)` (video, type, models, particles),
  `s.bloom`, `kx_rays`, `kx_anamorph`. Proof: `examples/oath`; tests `test_space.py`,
  `test_light.py` (5 mutants killed).
- **Open:** lint `low_contrast` counts a roto cut-out in front of type as the type (false
  positive, -6 on oath). Oath 4.8-5.3 s still dark.
- **Next:** that lint; write-on light strokes; clean plates for parallax; then V11-03,
  V11-21, Blocks (PLAN).
- **Gate:** failures passed alone (load); rerun with the GPU idle.
