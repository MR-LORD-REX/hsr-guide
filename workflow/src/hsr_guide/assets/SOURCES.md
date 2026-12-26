# Bundled shared assets

- Fonts: hsr_cards/src/hsr_cards/assets/fonts (DIN Bold, DIN Regular, hsr-icon).
- Elements: hsr_cards/src/hsr_cards/assets/elements.
- Paths: hsr_cards/.nanoka_cache/4.7.51/en/assets/pathicon.
- Stats: only generic Icon*.webp files from hsr_cards/.nanoka_cache/4.7.51/en/assets/skillicons;
  energy/healing icons from hsr_cards/src/hsr_cards/assets/prydwen_builds/property.
- Panels and relic slots: supplied teams.png, relics.png, materials.png, body.png,
  feet.png, sphere.png, and rope.png in the workspace root.
- Endgame headers: supplied memory-of-chaos.png, pure-fiction.png,
  apocalyptic-shadow.png, and anomaly-arbitration.png in the workspace root.

Character portraits, splash art, skills, materials, cones, and relic-set art are
requested from the exact URLs in typed prydwen-py AssetRef objects at runtime.
They stay in a bounded process memory cache; they are never written to the asset
directory or a disk image cache. No icons.zip entries are bundled.

Artwork and game marks belong to their respective owners.

