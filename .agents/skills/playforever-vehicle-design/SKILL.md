---
name: playforever-vehicle-design
description: >-
  Design Playforever-inspired heirloom toy vehicles (classic cars, open-wheel racers,
  trucks, vans, aircraft, and watercraft) in OpenSCAD + BOSL2 for support-free,
  glue-free multi-color FDM 3D printing on the Bambu Lab X2D. Use whenever the user
  asks for a Playforever-style vehicle, sculpted heirloom desk car/plane/boat, or
  retro toy vehicle.
compatibility: Use alongside openscad-fdm-modeling (OpenSCAD Manifold + BOSL2)
metadata:
  category: 3d-printing
  standard: agentskills.io
---

# Playforever-Style Heirloom Vehicle Design

Use this skill alongside [`openscad-fdm-modeling`](../openscad-fdm-modeling/SKILL.md) whenever designing retro-modern Playforever-inspired toy vehicles.

> [!IMPORTANT]
> **Visual Style Anchor First**: Before sculpting geometry, call `read_file` on [`resources/playforever_style_reference.png`](./resources/playforever_style_reference.png) to calibrate chunkiness, graphic restraint, wheel boldness, and cockpit simplicity.

---

## 1. Aesthetic Language, Restraint & Proportions

Playforever vehicles are **minimalist graphic art objects**, not literal scale-model replicas:

- **Sculptural Simplification**: Distill the inspiration vehicle into bold, uninterrupted volumes with generous shoulder curvature, taut crowned surfaces, and only the **3–5 iconic marque cues** that make the silhouette unmistakable.
- **Zero Fragile Micro-Details**: Omit windshield wipers, side mirrors, antennas, door handles, micro-badges, tiny dashboards, steering wheels, gear shifters, and multi-bolster miniature seats.
- **Restrained 3–4 Filament Palette**: Commit to **1 primary body color + 2–3 bold graphic accents** (e.g., dark visor/tires, brushed/silk chrome trim, one racing stripe or hull contrast). Avoid 5–6+ color clutter.
- **Chunky Heirloom Stance & Scale**: Emphasize slightly wider, planted proportions and bold, chunky wheel/tire or wing/hull ratios relative to real-world blueprints. Confirm target scale tier (e.g., Compact Mini vs. Desk Heirloom) with `ask_question`, and match scale across companion vehicles in a collection.
- **Solid vs. Hollow**: Default to heavy solid bodies for heirloom tactile weight; add hollow interiors and clocked screw splits (per `openscad-fdm-modeling/references/snap_fits_and_clocked_threads.md`) only when a hidden compartment is requested.

---

## 2. Hull & Print-Orientation Archetypes

Choose the hull architecture and build-plate orientation that matches the vehicle class. Use `openscad-fdm-modeling`'s **monotone PCHIP + BOSL2 `round_corners(..., method="smooth", joint=...)`** lofting so curved hulls are liquid-smooth without facet bands:

1. **Flat-Underbody Horizontal Lofts** *(classic cars, muscle cars, roadsters, vans, trucks)*:
   - Print upright on a flat `Z = 0` underbody (`joint = 0` along floorpan contact edges, zero supports, `no_brim`). For high-clearance trucks/vans, either separate chassis and cab modules or keep a clean recessed under-pan.
2. **Vertically Split Fuselages & Cigar Racers** *(aircraft, open-wheel Grand Prix racers, streamlined rockets)*:
   - Split transversely so each section prints nose-up or tail-up on a flat `Z = 0` parting plane (using `outer_only` brims when slender, `Z / min_XY > 1.2`), eliminating belly overhang failure.
3. **V-Hull Watercraft** *(speedboats, runabouts, hydroplanes)*:
   - Print deck-down on a flat `Z = 0` deck (`<= 45°` deadrise chines rising in `+Z`) or vertically split bow/stern, paired with an optional minimal cradle stand.

---

## 3. Cabin & Glazing Archetypes

Always partition cabin glazing or cockpit inserts as separate flat-printing snap-in modules — never leave tiny detailed interiors exposed:

- **Wrap-Around "Bandit-Mask" Visor** *(closed-cabin cars, vans, jets)*: Single monolithic dark glazing band wrapping windshield and side windows, seated on a **flat horizontal sill** so it prints flat at `Z = 0` with zero supports.
- **Open Cockpit / Aero Windscreen** *(open-wheel racers, roadsters, speedboats)*: Clean recessed cockpit tub with sloped coaming lip, bold single-piece windscreen, and **monolithic graphic forms** (e.g., Playforever-style chunky helmeted driver bust, smooth twin roll-hoop humps, or minimal single-piece bench pad — never tiny steering wheels or levers).
- **Recessed Cab Glazing** *(utility trucks, boxy vans)*: Deep-set monolithic window blocks keyed into `45°`-vaulted cab pockets.

---

## 4. Undercarriage & Running-Gear Archetypes

Branch strictly by vehicle class — keep wheels, rims, and struts bold and chunky (avoid spindly multi-spoke scale rims):

- **Enclosed-Fender Vehicles** *(cars, roadsters, vans, trucks)*:
  - Loft circular outer wheel arches (`r_arch = r_tire + clearance`) inward to a `45°`-peaked inner vault with vertex-matched chords so arches print support-free with clean circular openings.
  - Mount free-rolling chunky radial tires + bold-faced rims (e.g., 5-spoke, clean dish, or 8-spoke) on bed-flat XY-split stub-axle hub caps locking into `45°` teardrop sockets, with positive radial bearing clearance and axial hub play on both inner and outer faces.
- **Exposed-Wheel & Landing-Gear Vehicles** *(open-wheel racers, aircraft)*:
  - Print axles, wishbones, and landing struts flat in XY for bending strength; attach via C-cradle snap clips, split-barb through-pins, or keyed sockets.
- **Wheel-Less Craft** *(boats, watercraft)*:
  - Keep a clean continuous keel and offer a minimal matching display cradle.
- **Optional Soft-Grip Tires**: Whenever real rubber tires are desirable, offer a separate optional `TPU 95A` tire `.3mf` following `openscad-fdm-modeling`'s Main Left Direct-Drive TPU rules.

---

## 5. Print-Bed-Relative Multi-Color Livery

- **Exact Boolean Complements**: Model the complete body monolith once, then derive `primary = monolith - livery_cutter` and `livery = monolith ∩ livery_cutter` (`0.000 mm³` overlap) exported as multi-material `subparts` sharing one `<object>`.
- **Orient Bevels Relative to Print-Bed `+Z`** so every individual color mesh prints support-free:
  - `+Z`-facing surfaces (hoods, roofs, decks): steep `45°` inverted V-keel tapering to a fine bottom spine.
  - Vertical or sloped side walls (flanks, rockers, tail panels): `45°`-beveled inward wedges.
  - Axial stripes on vertically printed fuselages: pure vertical Z extrusions; circumferential bands use `<= 45°` conical transitions.

---

## 6. Modular Trim, Assembly Order & Downstream Workflow

- Partition contrasting trim (glazing, grilles, bumpers, scoops, wings, cowls, pods) into flat `Z = 0` snap-in parts using `openscad-fdm-modeling`'s compliant snap-fit families and 3-pose boolean verification.
- **Ergonomic Assembly Sequence**: Always order assembly steps **inner/recessed trim first → outer/overhanging fascia second → running gear/wheels last** (verifying `0.000 mm³` swept-path clearance along each insertion vector).
- Follow [`openscad-fdm-modeling`](../openscad-fdm-modeling/SKILL.md) and its `references/` for `fitment_test` coupons, multi-plate `.3mf` packaging (`crosshatch` + `infill_combination` + `--no-sparse-layers auto` + Variable Layer Height on Z-curved shells), Assembly View (`assemble_transform`), optional LEGO-style PDF manuals, `audit_fdm_project.py` (with live Bambu Studio CLI slice check), and `fdm-reviewer` sign-off.
