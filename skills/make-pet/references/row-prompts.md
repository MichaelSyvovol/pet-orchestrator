# Row prompt templates

Fill the placeholders, save each filled prompt as `prompts/<name>.md` in the run folder, and attach the listed images.

Placeholders:

- `{pet_name}`: short display name.
- `{pet_id}`: lowercase id used in file names.
- `{identity}`: the character brief: shapes, proportions, palette, face, materials, accessories. Name every colour. Write "no props" if there are none.
- `{style}`: the style rules (see SKILL.md "Style rules for small sprites"), for example "bold black hand-inked outline, flat cel shading with two tones per material, no halftone, no gradients, crisp opaque edges".
- `{n}`: frame count of the row (from the atlas contract).
- `{state}`: state name. `{action}` and `{requirements}`: copy from the per-state table below.

Every prompt is run through Codex with the built-in image tool ("use the imagegen skill with the built-in image_gen tool"). Attach `references/canonical-base.png` and the layout guide `references/layout-guides/<state>.png` as images.

## Base pose

Attach nothing (or the owner's reference image, if one exists).

```
Create one clean full-body reference sprite for the desktop pet {pet_name}.

Pet identity: {identity}
Style: {style}

Place a single centered pose, facing the viewer, on a perfectly flat pure magenta #FF00FF chroma-key background. Keep the full pet visible, compact, readable at 192x208, and easy to animate. No scenery, text, borders, checkerboard transparency, shadows, glows, detached effects, or extra props. Keep #FF00FF and close colors (pink, purple, violet) out of the pet.
```

Save the approved result as `references/canonical-base.png`. Every later prompt depends on it.

## Row strip (all states except the look rows)

```
Create one horizontal animation strip for the desktop pet `{pet_id}`, state `{state}`.

Use the attached canonical base for identity. Use the attached layout guide only for slot count, spacing, centering, and padding; do not draw the guide.

Output exactly {n} full-body frames in one left-to-right row on flat pure magenta #FF00FF. Treat the row as {n} invisible equal-width slots: one centered complete pose per slot, evenly spaced, with clear magenta gaps between poses, no overlap, clipping, empty slots, labels, or borders.

Identity: same pet in every frame: {identity} Preserve silhouette, face, proportions, markings, palette, material, style, and props.
Style: {style}
Animation continuity: keep apparent pet scale and baseline stable within the row unless the state itself intentionally changes vertical position, such as `jumping`. Move the pose within the slot instead of redrawing the pet larger or smaller frame to frame.

State action: {action}

State requirements:
{requirements}

Clean extraction: crisp opaque edges, safe padding, no scenery, text, guide marks, checkerboard, shadows, glows, motion blur, speed lines, dust, detached effects, stray pixels, or chroma-key colors inside the pet.
```

### Per-state action and requirements

Frame counts and rows are in the atlas contract in SKILL.md.

`idle`
- Action: calm low-distraction resting loop: subtle breathing, a tiny blink, a slight head or body bob.
- CRITICAL: idle is the baseline state and its first frame is also the reduced-motion static pet.
- Only subtle motion; same pose, facing direction, silhouette, palette across all frames; still must read as animation, not identical copies.
- Feet or base stay planted. First and last frame are very close so the loop does not pop.
- No waving, walking, jumping, talking, large gestures, or new props.

`running-right`
- Action: dragging-right loop: directional movement to the right through body and limb poses only.
- The row must unmistakably face and travel right (screen-right).
- The cadence alternates visibly across the frames instead of repeating one nearly static stride.
- No speed lines, dust, floor shadows, motion trails, or detached effects.

`running-left`
- Same as `running-right`, mirrored in meaning: unmistakably face and travel left (screen-left). Redraw it; do not rely on a mirrored copy if the design is asymmetric (a sash, an antenna tilt, a one-sided mark).

`waving`
- Action: greeting loop: arm or paw down, raised, tilted, and returning in a friendly attention gesture.
- Show the greeting through the limb pose only. No wave marks, motion arcs, sparkles, symbols, or floating effects.

`jumping`
- Action: hover jump loop: anticipation, lift, airborne peak, descent, settle.
- Show the jump through pose and vertical body position only.
- No ground shadows, contact shadows, dust, smears, bounce pads, or marks under the pet. Background stays flat magenta.

`failed`
- Action: blocked or failed loop: slumped, deflated reaction with sad or closed eyes.
- Show it through slumped pose, drooping limbs, closed or sad eyes, and lower body position.
- Tears or small smoke puffs only if attached to the silhouette and inside the slot. No red X marks, floating symbols, detached stars, falling drops, or dust.

`waiting`
- Action: needs-input loop: expectant asking pose for approval, help, or user input.
- Patient and readable; must not look like idle or review.

`running`
- Action: working loop: focused active-task processing, thinking, scanning, effortful concentration. This is NOT locomotion.
- Busy hands, purposeful bobbing, thinking motion. No foot-running, jogging, raised knees, long steps, pumping arms, directional travel, speed lines, dust, or trails.
- Use a tool or prop only if it is already part of the pet identity.

`review`
- Action: ready-review loop: focused inspection of finished output with a lean, blink, narrowed eyes, head tilt, or hand pose.
- No magnifying glasses, papers, code, UI, punctuation, symbols, or other new props.

`raise-left-paw` (extra atlas)
- Action: raises the arm or paw on the VIEWER'S left and holds it up, palm out, then lowers it.
- Screen-left means the viewer's image edge, never the character's own left. The other arm stays down.
- No motion marks.

`raise-right-paw` (extra atlas)
- Same as `raise-left-paw` for the VIEWER'S right.

`sleep` (extra atlas)
- Action: eyes closed, slow breathing loop, small Zz attached near the head and inside the slot.
- The last frame must flow into the first so the loop is seamless. Calmer than idle; the pet may sit or curl, but keep scale and baseline.

`celebrate` (extra atlas)
- Action: joyful jump with both arms up: crouch, launch, peak with both arms raised, descend, land.
- No confetti, sparkles, or streamers in the art; the app draws those. No ground shadow.

## Look rows (atlas rows 9 and 10)

Sixteen gaze directions at 22.5 degree steps, clockwise from up: row 9 holds `000` to `157.5`, row 10 holds `180` to `337.5`. Screen-left and screen-right always mean the viewer's image edges.

Do it in two stages: first four cardinals, then the two rows.

### Stage 1: four cardinals

Attach: canonical base, a contact sheet of the finished standard rows, `look-cardinals.png` guide.

```
Create one horizontal four-cardinal anchor strip for the desktop pet `{pet_id}`.

Use the attached canonical base, completed contact sheet, and layout guide for exact identity, style, scale, baseline, face construction, materials, palette, markings, props, and spacing. Use the pet's natural gaze mechanism (eyes, lens, head turn, nose).

Output exactly four centered complete full-body poses in this exact left-to-right order: `000 up`, `090 screen-right`, `180 down`, `270 screen-left`. Screen-left and screen-right always mean the viewer's image edges, never the character's own left or right.

For `000`, keep the face broadly frontal and point the eyes and natural head mechanism toward the TOP edge. For `090`, put the nose tip, pupils, face surface, or natural aiming feature on the screen-right side of the head center. For `180`, keep the face broadly frontal and point toward the BOTTOM edge. For `270`, apply the inverse of `090` toward screen-left. Every cardinal must be unmistakable without labels.

One pose per invisible equal-width slot on a flat pure magenta #FF00FF background with generous padding. Keep scale, feet or base, lower body, and registration consistent across all four slots.

Do not rotate, skew, or tilt the whole sprite to fake gaze. No labels, degree text, arrows, boxes, guide marks, shadows, scenery, detached effects, or chroma-key colors inside the pet.
```

### Stage 2: row 9 and row 10

Attach: canonical base, contact sheet, `look-row-9.png` (or `look-row-10.png`) guide, the approved cardinal strip.

```
Create one horizontal look-direction strip for the desktop pet `{pet_id}`, atlas row {row}.

Use the attached canonical base, contact sheet, layout guide, and approved four-cardinal strip for identity, scale, registration, spacing, direction semantics, and continuity. The cardinal strip is authoritative for the up, screen-right, down, and screen-left pose families. Interpolate the intermediate directions as even 22.5-degree steps between those anchors.

Produce one unified eight-pose row drawn together: same face construction, proportions, line quality, lighting, materials, scale, baseline, and registration. Do not paste or independently restyle cells.

Output exactly 8 complete full-body frames in this exact left-to-right order: {directions}. Degrees are clockwise: 000 is up, 090 screen-right, 180 down, 270 screen-left.

{direction_targets}

Draw eight separated pose groups in left-to-right order with clear magenta space between neighbours so each pose can be detected without cutting through foreground. Use the same body height, head size, baseline, and planted-body position in every frame. Express direction through the eyes, face, head, and upper body, not by moving, rotating, or rescaling the whole sprite.

{boundary_lock}

Do not add labels, degree text, arrows, grids, shadows, glows, scenery, detached effects, or chroma-key colors inside the pet.
```

Row 9 values:
- `{directions}`: `000, 022.5, 045, 067.5, 090, 112.5, 135, 157.5`.
- `{direction_targets}`: 000 vertical up; 022.5 to 067.5 screen-right and up; 090 screen-right; 112.5 to 157.5 screen-right and down.
- `{boundary_lock}`: "157.5 must be one even 22.5-degree step before 180: match the approved 180 pose's body size, baseline, and expression."

Row 10 values:
- `{directions}`: `180, 202.5, 225, 247.5, 270, 292.5, 315, 337.5`.
- `{direction_targets}`: 180 vertical down; 202.5 to 247.5 screen-left and down; 270 screen-left; 292.5 to 337.5 screen-left and up.
- `{boundary_lock}`: "337.5 must be one even 22.5-degree step before 000 and flow into the row-9 `000` pose: match its body size, baseline, and expression."

## Retry prompt (a weak row)

Attach the same images plus the rejected strip. Say what was wrong in one line.

```
Redo row `{state}` for `{pet_id}`: exactly {n} full-body frames in one horizontal strip on flat pure magenta #FF00FF. Same identity, style, scale and baseline as the attached canonical base. The previous attempt (attached) failed because: {problem}. Keep everything else, fix that, and keep clear magenta gaps between poses. Action: {action}
```

Useful problems to name: pose count wrong, neighbours touching, scale drift between frames, character redrawn differently (say which feature), magenta or pink inside the character, drop shadow or effects, wrong facing direction.
