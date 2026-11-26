# Geometry/rig checkpoint

## Gate 1 PASS (evidence: production/mom-avatar/evidence/gate1/)
- One continuous bust (SDF surface-nets, smooth-union of torso + 3 neck capsules, collar rings) with three heads; centre head higher, sides 0.93 scale turned out 12 deg.
- Head: landmark face grid (109x~42), cranium, bob = shell + blunt notched fringe + pointed side/back sections (thickened shells), cat-eye glasses (pale frame, dark lens, bridge, arms), angry brows (region 5), eye glints (region 12) in the lens plane.
- Total 66,890 vertices (<100k). Determinism: two builds hash-identical (9dc36510...), ConfigHash 45104d05..., see determinism.txt.
- uv0 (shading lane request): per head 0..1 across the head box x[-0.125,0.125], y[-0.17,0.17] in head frame, u increases to the viewer's right, v up. Bust: 0..1 across the bust bounds, same orientation.
- colors32: r=regionId, g=headId (1 L, 2 C, 3 R, 0 bust), b=0, a=255. Vertices are split per region so r never interpolates across a boundary. Layer 30.

## Gate 2 PASS (evidence: .../gate2/, checks.txt)
- 11 blendshapes in MomShape order (REST zero) + smile, browRaise; frame weight 100; delta normals.
- Lip loops welded outside the mouth corners; aperture band is not a surface, so REST/MBP seal exactly (gap 0).
- Teeth/tongue/cavity follow the shared MomMouthTable through MomHeadRig.Apply().
- Edit-mode Camera.Render does not refresh skinned blendshapes: capture renders a CPU BakeMesh copy (runtime unaffected).
