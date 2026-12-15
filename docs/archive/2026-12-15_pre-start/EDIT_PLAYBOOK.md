# THE EDIT PLAYBOOK
*Craft rules for any edit: what separates great from slop.*

These are floors, not ceilings. If you know a better move, make it. Every rule has a reason, so break it when the reason points the other way, and do it on purpose. The user's instructions and assets always win.

## THE CARD (read this first; open a section when your plan touches it)
**The floor is a global phenomenon: every second breathtaking, not one or two moments.** Our
last edits scored lint 100 and the user gave one 1.5/10. "It runs" is not "it is good".
Never ship sloppy: fast and efficient, but look, test, re-look, and redo what is weak.
0. **Plan before pixels; every choice has a why.** `<edit>/EDIT_PLAN.md` first, living, with its
   effects ledger and words table (WORKFLOW "EDIT_PLAN.md"). A moment with no why is the weak spot.
1. **Story first** (§1, §15): "the viewer should feel ___"; the song's "I" in one sentence; a
   lyric-to-shot table before footage. A shot that contradicts its line is cut. One shot, one place.
2. **Energy is measured, like sync** (§17). Run `bench/edit_meter.py out.mp4 --sections ...`.
   Hype/AMV floors: >= 2.5 picture events/s, a 1 s window with motion >= 12, luma span >= 130 (a
   real dark AND a real bright), the last section the most energetic. Quiet passages are short and
   chosen; everything else moves.
3. **Every shot moves on purpose** (§9, §17). Pick each shot's camera move from the family (punch
   on a hit, whip out along its motion, decaying shake, speed ramp into the key frame, drift on a
   hold): >= 3 different moves per 10 s. One slow push on most shots is a slideshow. The bar's pulse
   gets one visible signature on every hit, scaled by section; the full stack only on drops.
4. **Words: right, on time, and ALL of them** (§15). Confirm the text (stem ASR vs published; the
   user wins), force-align, then GENERATE the on-screen word list from the aligned file by code,
   never by hand. Every sung word in the window reads >= 0.3 s from its onset ±1 frame; no line
   closes on a cut before its last word; skip a line only as a written choice in the words table.
   The meter's `--words/--shown` coverage must pass.
5. **Type is designed per moment, not a subtitle track** (§7, §17). A size ladder: hook words big on
   drops, quiet lines small and tracked; placed in the shot's quiet area; 4-6 behaviours chosen by
   meaning; whole short lines beat half-built ones held across cuts. Nothing clipped by the frame;
   a matte never hides a letter of the hero word.
6. **Sync truth comes from a trained tracker, checked on the export** (§18): Beat This! beats and
   downbeats, never a hand-fit grid (one was half a beat out and passed every check). Drops on the
   downbeat where the sub enters; inserts pre-lap with their sound on the beat. Ship gate:
   `edit_meter.py out.mp4 --sync --cuts timeline.json` >= 85 % of cuts within 1 frame.
7. **One film, one light, one peak** (§16): the last drop is the maximum of motion, brightness,
   saturation and loudness, measured. Withhold ONE thing for it, not everything. Grade with real
   blacks and colour separation, never a lifted grey or sepia wash over every shot.
8. **Look to invent, not to audit (§19).** Every shot's frames get an IDEA pass before and after
   building: what is in this frame (light, eyes, mouth, motion, empty space, texture) and what
   could be built from it right here? Write 2+ ideas per second, build the best.
9. **Never hand back mediocre; watch as a viewer.** Watch EVERY frame of out.mp4 as a stranger
   scrolling (would I stop, feel it, rewind?). Any second under 9 is redone with a new idea (not a
   stronger move), exported and watched again. "The tools can't" counts only after two other ideas
   the tools CAN sell were tried. Meters are the minimum, never the verdict.
10. **Space and a signature are the floor, asked or not** (§20, SKILL §6.10-11, `examples/ash`):
   `kinetix depth` on the shots you build on, a `k.move` per shot, light in depth, and per section
   one moment built from its own passes (`depth` blade, `hold`, `mosh`, `w.dust`, `w.footage`, `w.shatter`,
   `w.writeOn`, type behind a matte). Stock transitions only where the story turns. "Does a
   template pack have this?" Yes = replace it. Review: `flat_edit`, `no_signature`.
11. **Every second is intended, then checked.** EDIT_PLAN's seconds table says what each second
   gives the viewer. After export: `bench/edit_meter.py out.mp4 --genre hype|calm|ad|talk|story
   --intent EDIT_PLAN.md --watch w.png` (fails `no_hook`, `dead_seconds`, `flat_stretch`,
   `unplanned_seconds`); read w.png row by row: a second that misses or repeats is rebuilt.

---

## 1. HOW TO DECIDE

**Start with intent.** Before cutting, finish this sentence: *"At the end, the viewer should feel ___."* Every choice serves it.

**Murch's Rule of Six.** A cut should be, in order of importance:
1. True to the **emotion** (51%)
2. Advancing the **story** (23%)
3. **Rhythmically** right (10%)
4. Respecting **eye trace**, meaning where the viewer is looking (7%)
5. Respecting the **2D screen plane**, meaning direction and the axis (5%)
6. Respecting **3D spatial continuity** (4%)

When you must sacrifice something, give it up from the bottom of the list. A cut that *feels* right hides continuity errors; a perfectly matched cut can't save a dead moment. In fast vertical edits, eye trace matters more than 7%.

**The test for every element:** does this make the viewer feel, understand or keep watching more than the alternative? If not, cut it.

**The bar:** would a top editor put this moment in their reel? If the answer is "it's fine", it's not done. Spend your perfectionism on the **hook, the peaks and the ending**.

**Four quick tests:**
- **Mute:** does the picture work without sound?
- **Black screen:** does the sound work without picture?
- **Squint:** does each frame have one obvious focal point?
- **Pause:** does any random frame look deliberate?

---

## 2. SLOP vs ANTI-SLOP

Slop is any choice made because it was **easy, default or expected** rather than **right**.

| Area | SLOP | ANTI-SLOP |
|---|---|---|
| **Opening** | Black frame, fade-in, logo, "hey guys", slow establishing shot | Frame 0 is already striking: mid-action, mid-claim or the peak. Within 0.5 s the viewer knows what's happening and why to stay |
| **Cuts** | Random order; cutting on dull frames, mid-blink or mid-word; dead air at the head and tail of shots | Every cut motivated by a beat, word, action, emotion or new info. Enter late, leave early, cut on action |
| **Cut speed** | So fast nothing registers (a classic AI-video tell), or so slow attention dies | Each shot lasts long enough to be *read*. Flurries only when designed |
| **Rhythm** | A cut on every kick (metronome), or no sync at all | Big moments on big hits. Let beats pass, then hit the drop hard. **Contrast makes hits hit** |
| **Sync depth** | Cut-on-beat only | Layered: cuts on beats, *motion inside shots* on beats, image matches lyric meaning, text and SFX on accents |
| **Pacing** | Constant fast or constant slow | Tension and release; an energy curve with real peaks and valleys |
| **Shot lengths** | All the same | Varied with the phrase and the emotion |
| **B-roll** | Generic stock "coverage" | Specific: mention a thing, show *that* thing |
| **Text animation** | The same pop-in every time; every word highlighted | A family of 4–6 behaviours rotated with logic. Emphasis only on words that matter |
| **Text style** | Default bold sans, rainbow gradients, "WAIT FOR IT", emoji spam, typos | 1–2 fonts chosen for tone, type treated as design, every word proofread |
| **Transitions** | A preset dissolve, star wipe or glitch on every cut | Hard cuts by default. Motivated transitions at section changes. Flashy ones only at peaks |
| **Effects** | Glow on everything; effects on every frame; effects hiding weak cuts | One hero effect per shot. Fix the cut before you decorate it |
| **Motion** | Linear; everything moves at once | Anticipation, action, settle. Overlap and stagger. One thing competes for attention at a time |
| **Camera** | The same zoom-in on every clip | A family of moves (push, pull, drift, whip, orbit, punch) chosen by meaning |
| **Colour** | Oversaturated; neon purple on black by default; mismatched clips | Neutralise, match, then grade. Contrast before saturation. Believable skin |
| **Composition** | Flat; three medium shots in a row | Depth layers, varied shot sizes, one focal point, space left for text |
| **AI imagery** | Morphing hands, wobbly geometry, garbled text, drifting logos left in | Every generated frame inspected; artefacts cut or masked |
| **SFX** | The same whoosh three times; sounds dropped on, not designed | Layered, varied, timed to the contact frame, matched to material and space |
| **Silence** | Music wall-to-wall | Silence as a weapon before big moments |
| **Music** | A crossfade slapped wherever the video ends | Edited on bar lines; ends on the track's real ending or sting |
| **Ending** | A limp fade into nothing | A final hit then a held frame, an abrupt-but-satisfying stop, or a seamless loop |

**Overdoing it is slop too.** Intensity without contrast, effects for their own sake, and variety so random it reads as noise all count. Good variety means **variation inside a coherent system**: same fonts and palette, different choreography. A deliberate repeating motif is fine, and better if it escalates each time.

---

## 3. CUTTING

- **Motivate every cut** with audio (a beat, word or breath), motion, emotion, new information, or a deliberate pattern break.
- **Cut on action.** Carry the motion across the cut by matching direction, speed and screen position.
- **Cut where the eye already is.** Put the incoming subject where the viewer was already looking.
- **The Murch blink.** Natural cut points fall on a blink or a completed thought, because the mind has just "closed" an idea.
- **Enter late, leave early.** Dead time at the head and tail of a shot is the #1 amateur tell. **But hold the hero frame:** the payoff deserves a beat to land.
- **J-cuts and L-cuts.** Let audio lead or trail the picture. Hard-synced audio on every cut sounds robotic.
- **Match cuts** on shape, colour, motion or eyeline are the cheapest way to look expensive. Hunt for rhymes between clips.
- **Avoid:** jump cuts that change nothing; cutting away from the reactions that make a moment land; the same shot twice in a row; stretched or squashed footage (crop or letterbox instead).

---

## 4. RHYTHM & MUSIC SYNC

**The five kinds of sync** (great edits use several at once):
1. **Beat sync:** cuts on beats, scene changes on downbeats and 4- or 8-bar phrase boundaries.
2. **Internal sync:** motion *inside* the shot hits the beat (a punch, a door slam, a head turn) with no cut needed. This is the mark of a great edit.
3. **Accent sync:** text pops, zoom punches and SFX land on accents.
4. **Lyric or meaning sync:** the image echoes what's being sung. Ignoring comprehensible lyrics reads as nonsense.
5. **Lip sync:** mouth movements match the syllables. Choose shots where only the mouth moves, and cut away before a mismatch shows.

**Hierarchy of hits:** drop/downbeat > snare > kick > hats > vocal accents. Put bigger moments on bigger hits.

**Don't sync every beat.** Let some pass, ride a long shot over a phrase, then hit hard.

**The ladder into a drop:** shots get shorter (4 beats → 2 → 1 → ½), then **1–2 beats of near-silence or a freeze**, then the biggest visual on the exact downbeat.

**No music?** Cut to the rhythm of the speech: breaths, pauses, stressed words.

**Supplied music is sacred.** Never replace it or re-time it.

---

## 5. PACING

- **Pacing is contrast, not speed.** Constant fast is as boring as constant slow.
- **Sketch the energy curve.** If it's flat, it's wrong.
- **Pause** after something important lands, before a drop, punchline or reveal, and after an intense run so the next one feels bigger.
- **Push** when information repeats or a moment has been absorbed.
- **Holds still breathe.** Keep a slight drift (a 2–4% push-in, the shot's own motion, grain) so no frame is dead. Not added particles.
- **Guide:** fast edits 1–4 beats per shot, calm edits 4–8+. Short-form shouldn't go more than about 5 s without a meaningful change; long-form, about 30–60 s.

---

## 6. HOOKS & RETENTION

**The hook gets disproportionate effort.** Viewers decide in roughly 1.5–2.5 seconds, and most drop-off happens in the first 3.
- Frame 0 is the thumbnail. Within ~0.5 s the viewer understands what's happening.
- A visual jolt, an audio jolt and a curiosity trigger land together.
- The promise must read **with the sound off**.
- **Pay off fast.** A great hook with a slow payoff still loses people at 3–8 s.
- **Angles:** verb-first payoff ("Fix X in one move"), result first, cold-open on the peak, mid-action, "stop doing X", an impossible visual, a specific startling number, silence then impact, an unanswerable question.
- Write at least 3 hook ideas and pick the strongest. **Strong ≠ loud.** Strong = clarity + curiosity + emotion + craft.
- Every hook gets paid off. No bait-and-switch.

**Holding attention:**
- **Open loops:** raise a question, delay the answer, pay it off. Nest small loops inside big ones.
- **Pattern interrupts** when attention would drift: every 2–5 s in short-form (new angle, B-roll, zoom, graphic, sound change), every 15–60 s in long-form. Make them *meaningful*, not random.
- **Stair-stepping:** escalate in visible stages, each bigger than the last (stakes, scale, speed, emotion).
- **Peak-end rule:** people remember the peak and the ending. Engineer both.
- **Contrast and surprise:** break the pattern you just taught (quiet → loud, wide → tight, fast → still, serious → absurd).
- **Cognitive ease:** clear audio, readable text, one focal point. Confusion kills retention.
- **Emotional spikes:** plan a few deliberate moments of laughter, awe, chills or relief.
- **Rewatchability:** loop the end into the start, or plant a detail worth catching the second time.
- **Cut anything that repeats** without adding feeling or clarity.

---

## 7. TEXT & CAPTIONS

**Text earns its place.** Use it to clarify, emphasise, hook, label or add personality. If the picture or audio already says it, skip it.

**Readability:**
- High contrast: contrast comes from the plate (darken, defocus or pick a quiet area), else a thin dark edge of about 8–10% of the font size. No boxes over footage (SKILL §3). A glow alone isn't enough.
- **Safe zones:** keep 5–6% margins. On vertical video, avoid the top ~10%, the bottom ~20% and the right-hand button column.
- Never put text over faces or the key action.
- Max 2 fonts (one display, one text). Max 3 sizes on screen at once. ALL CAPS only for 1–3 words.
- **Reading time:** about 0.3 s per word, 0.5 s per number.

**Captions:**
- **Short-form:** 1–5 words at a time or word-by-word, lower-middle of the frame, with the active word highlighted. Colour only the words that carry meaning (verbs, key nouns, numbers).
- **Long-form or subtitles:** 1–2 lines, ≤42 characters per line, each caption on screen ⅚ s to 7 s, ≤17–20 characters per second, lines broken at natural phrase stops.
- Words come from the audio or the user's script. Never guess.

**Text animation family** (build 4–6 and rotate them by meaning):

| Behaviour | Feel |
|---|---|
| **Mask rise:** slides up out of an invisible slot | Clean, premium |
| **Slam:** scale 1.8–3× → 1 with overshoot, quick RGB ghost | Impact |
| **Track-in:** letter-spacing contracts from wide to tight | Tension, reveal |
| **Stretch:** wide and flat settles to normal | Punchy, graphic |
| **Wipe:** left-to-right reveal with a bright edge | Narrative |
| **Glitch resolve:** slices corrupt, then lock on the beat | Digital |
| **Giant glyph:** one huge translucent word behind the action | Atmosphere |
| **Soft rise:** gentle fade and drift | Whisper, emotion |

- Text enters on a beat and leaves before the next cut. **Exits are faster than entrances.**
- **The best depth trick:** put text *behind* the subject (text layer, then the cut-out subject on top).
- Where possible, track text to objects or let it react to camera moves.

---

## 8. TRANSITIONS

- **The hard cut is the strongest transition.** Use it most. Every other transition must answer "why this one, here?"
- **Motivated transitions first:** a whip pan with a whoosh, an object passing the lens, a match cut, a zoom-through, a speed-ramp flow, or an audio bridge (sound changes before the picture does).
- **Flashy transitions** (glitch, zoom-warp, shatter, dive-into-the-eye) only at peaks and section changes. Never two of the same type in a row, and the same one ~3 times max per piece unless it's a motif.
- **Length:** 3–8 frames for snappy energy, 12–30+ frames for emotional moments. Both clips should be visible mid-transition.
- **Every visible transition gets a sound,** or a deliberate silence.
- **Variety comes from pictures, not plugins:** 2-4 transition types in a whole edit, reused with logic; vary shot size, direction, speed and silence instead. (ae_showcase: 31 transition types in 50 cuts read as a catalogue.)
- **Never:** star, heart or clock wipes, or default dissolves everywhere. A soft dissolve is right for showing that time has passed.

---

## 9. EFFECTS & MOTION

**Effect rules:**
- **One hero effect per shot.** At most two heavy effects on a frame. When something is the hero, strip the rest.
- **The hit stack** (shake + zoom punch 3–8% + 1–3 frame flash + chromatic split + layered sound) is **reserved for the biggest 2–4 moments**. Ordinary beats get one element.
- **Speed ramps:** ramp *into* the key frame (slow to ~0.3× around the hit, snap back to normal or faster), and freeze 2–4 frames on the best pose.
- **Zooms** must never show the frame edge. Don't zoom past the footage's sharpness.
- **Glow, bloom and grain** are dosed to taste and to the scene. Bright faces and fire white out fast.
- **Effects never hide a weak cut.** Fix the story first.

**Effects menu:** kick-pulse zoom; drift push-in; zoom cut (A rushes in, B settles); whip pan with motion blur; glitch slices; flash cut; eye or face glow; dive-into-the-eye transition; edge-ink/rotoscope frame on drops; freeze frame; split screen; text behind subject; clone or echo trails; shockwave on impact; letterbox open/close; film grain, halation, light leaks, VHS, halftone.

**Motion:**
- **Never linear.** Use anticipation (a small pull-back), then action, then overshoot (~10%), then settle. Snap fast, settle slow.
- **Overlap and stagger:** elements don't start and stop together. Stagger them by 2–4 frames along the eye's path.
- Long moves follow **arcs**, not straight lines.
- **Camera language:** push in = emphasis, pull out = reveal, whip = transition, orbit = grandeur, slight handheld = intensity.
- **Scale motion to meaning:** big moves for big moments, micro-motion for ambient life.

---

## 10. COLOUR & LOOK

**The grading order:**
1. **Neutralise:** set blacks, whites, mids and white balance. No colour casts, no clipped highlights, no crushed shadows.
2. **Match** shots to each other.
3. **Skin:** keep it on the vectorscope's skin-tone line. Fix casts before touching saturation.
4. **Look:** the creative grade. Apply LUTs last, at reduced strength.
5. **Finishing:** grain, halation, vignette.

**Contrast before saturation.** When an image seems to "need saturation", it usually needs *separation* (colour contrast). Oversaturated skin is the #1 beginner mistake.

**Palette:** 3–4 colours (dominant, accent, neutral, dark) plus one unexpected note. Avoid pure black with pure white; use near-black and off-white.

**Value beats hue:** a frame should read in greyscale, with a clear dark, a clear light and one bright focal spot.

**Colour tells story:** cool for calm, warm for fire or comfort, red for threat. Shift tint at section changes, not per clip.

**Composition:**
- Rule of thirds for people; centre and symmetry for logos, gods and drops.
- Vary shot size and angle.
- Build depth: background → midground → subject → foreground atmosphere → text.
- Pick **one light direction** and obey it.

**Style recipes** (pick one and commit to its ONE rule):

| Style | The rule |
|---|---|
| Epic | Everything lit from below by fire |
| Editorial paper | Flat shapes, no glow |
| Brutalist | Type IS the picture; hard cuts |
| Liquid chrome | One reflective blob morphs into everything |
| Risograph | Two inks, halftone, stepped 12 fps motion |
| Heavenly | Light from above, mist below |
| Retro CRT | Scanlines, phosphor bloom, tape wobble |
| Glitch poetry | Words corrupt, then resolve |

---

## 11. SOUND (half the edit)

**Priority:** clear voice → music → sound design → ambience.

**Sync:** viewers notice sound arriving *early* (beyond ~45 ms) much faster than late. Line up the sound's **transient** (the sharp spike, not the file start) with the contact frame. Nudge at most one frame early. Lip sync must be exact.

**Music editing:**
- Cut music on **bar or phrase lines**, on a drum hit, joining hit to hit so the edit hides in the beat.
- To shorten a track, cut from the middle. End on the track's **real ending or a sting**, never a crossfade wherever the video stops.
- Under speech, duck the music 10–18 dB, smoothly with no pumping. Carve space for the voice.

**Sound design:**
- **Design hits, don't drop them.** Layer 2–3 elements: low boom + mid impact + high air.
- **Never repeat the identical sample.** Vary pitch, layer, reverse it, change the tail.
- Match the **material** (metal, cloth, glass, energy, digital) and the **space** (reverb that fits the scene).
- **Whooshes lead the motion** and end on the cut.
- Risers, downlifters, stingers and braams are **structure**, not filler. Use them into and out of sections.
- **Room tone or ambience** under everything glues the cuts together. Avoid dead digital silence unless it's intended.
- **Silence is a sound effect.** A beat of silence before an impact makes the impact bigger.
- **Sidechain pump:** duck the music briefly on each kick for groove and punch.

**Voice:**
- Cut between words, in pauses or breaths, never inside a word.
- Don't strip every pause; speech without breaths sounds rushed and robotic.

**Generated music** (when none is supplied): pick tempo and key first, and stay in one scale. Use a 3–5 note motif that appears early and returns transformed at the end. Shape the track to match the picture (sparse intro, build, gap, drop, breakdown, final peak, ending).
- **Tempo by mood:** 70–85 emotional, 100–110 heavy, 120–128 driving, 140–150 aggressive.
- **Progressions that work:** Am–F–C–G, Dm–B♭–F–C, Am–G–F–E.

**Loudness:** about −14 LUFS for YouTube and social, −16 for podcasts, true peak below −1 dB. No clipping.

---

## 12. EDIT TYPES

### Beat montage / AMV / hype edit
- The arc follows the song: calm intro → build (shorter shots, closer framing, riser) → gap → **drop** (best shots, biggest effects) → emotional breakdown → second drop → fastest peak → finale that calls back to the opener.
- Use **all five syncs**, especially internal sync on hero moments and images that match the lyric meaning.
- Match-cut on motion direction, shape and colour for flow. Use one unified grade across all clips.
- Kinetic text tells a short story in 1–3 words per phrase, not random slogans.
- **Don't:** hold more than 8 beats after the first drop, use the same effect on every cut, or use clips unrelated to the song's meaning.
- **Floors (§17):** >= 2.5 picture events/s, a peak second with motion >= 12, luma span >= 130, the last section the most energetic, every sung word readable.

### Vertical short (TikTok / Reels / Shorts)
- 15–35 s is the sweet spot. Hook in under 2 s, payoff fast.
- A visual change every 2–4 s. Word-by-word captions in the safe zone.
- Reframe so faces are never cropped. Loop the end into the start.
- **Don't:** use intro cards, put text under the app UI, or leave dead air.

### Talking head / interview / YouTube explainer
- Edit from the transcript: remove filler and long pauses, and cut on completed thoughts.
- Hide jump cuts with **5–8% punch-ins on alternate cuts** or with B-roll.
- **Show the thing when it's mentioned:** specific B-roll, a screenshot, a graphic, a number on screen.
- Novice editors chase pace and forget emotion. Keep the human moments, laughs and reactions.

### Long-form YouTube
- **Frontload:** tease the best moments in the first minute, where most viewers leave.
- Then switch from *telling* what's coming to *showing* it.
- **Re-engage about every 3 minutes** with a twist, escalation or new rule. Stair-step the stakes.
- End abruptly but satisfyingly, with no limp outro.

### Trailer / teaser
- Cold open → Act 1 (world and characters) → Act 2 (complication) → Act 3 (intensify; montages live here) → stinger silence → title → **button** (one last laugh, scare or tease after the title).
- **Never resolve anything.** The lull is what makes the build land.
- Often one music cue per act. Cut rate accelerates. Risers into hits.

### Music / lyric video
- Words appear exactly when they're sung, one line at a time, ≤6 words per card.
- The stressed word slams on its beat. The chorus gets a bigger layout; the bridge goes minimal.
- Typography is the star. Never alter the lyrics.

### Highlight reel
- Pick moments by motion, crowd noise or peaks, each with 0.5–2 s of lead-in.
- **Stair-step the order:** second-best first, best last or on the drop.

### Ad / explainer / brand piece
- Hook (a human or visual question, not the logo) → problem → solution/people → proof (only real facts) → CTA + logo hold ≥1.5 s.
- Calm with a clear pulse, generous space, warm light, readable contrast.

### Logo sting (2–5 s)
- One idea, one sentence: anticipation → build → **one hit** (flash, shockwave, sound) → settle with a light sweep → hold.
- A 3-note sound signature that can be reused.

### Photo slideshow
- 3–5 s per photo, or beat multiples. Slow push-ins on stills.
- Hard cuts on beats, or soft dissolves for memories.
- **Upgrade:** cut out the subject, add 3-layer parallax, put text behind the subject.

### Screen recording / tutorial
- Trim dead time and speed up waits 2–4× with a small "2×" tag.
- Zoom into the active area. Keep the cursor visible. One caption per step. Never speed up speech.

### Podcast / voice
- Cut long silences down to natural pauses and level the speakers.
- Light denoise only; a watery voice means too much.
- For a video version, use one strong still or a simple waveform plus captions.

### Roto / background swap / relight
- Cut the subject out cleanly, then sell it:
  - **Light wrap** (background light bleeding onto the edges)
  - A rim light from the new light direction
  - Matched grain and blur
  - A contact shadow or mist at the feet
- Pull bright clothes down slightly so they don't clip.
- A razor-sharp cutout on a soft background looks pasted.

---

## 13. SAFETY & HONESTY (non-negotiable)

- **No more than 3 flashes in any one second.** Never flash or strobe saturated red. Full-frame white flashes stay under ~0.15 s.
- **Never invent** facts, stats, quotes, testimonials or lyrics. Never fake a real brand.
- **Use the footage, music and assets you were given.** Don't swap them out.

---

## 14. BEFORE YOU SHIP: THE SLOP AUDIT

Answer each question honestly. Any "yes" means fix it.

- Does anything exist because it was *easy* rather than *right*?
- Is the same text animation, transition, sound or camera move repeated back-to-back?
- Are cut lengths uniform, or shot sizes unchanged for too long?
- Can the viewer predict the next 3 moments? Is the energy curve flat? Is there no "ooh" moment?
- Is there any effect without a job, redundant text, or generic B-roll?
- Is the sync only on beats, when the footage allows internal or meaning sync?
- Is there a spot where silence would hit harder? A chopped music ending?
- Is the story lost under effects? Is there intensity with no contrast? Are cuts too fast to read?
- Does the hook fail with the sound off? Is the ending limp?

Then **rebuild the 3 weakest seconds**, and watch it once as a stranger would, first with sound and then muted.


---

## 15. LESSONS FROM REAL REVIEWS (hard rules: each one cost a rejected edit)

**One story, then shots.** Before picking a single shot, write one sentence: who the song's "I" is and what happens to them. Then write the lyric-to-shot table: every line gets a shot that *means* it (a grief line over grief, "calling out my name" over someone screaming a name). A shot whose content contradicts its line (a grinning fighter under a line about loss) is cut, however good it looks. An edit that only changes shot every beat reads as random.

**A small vocabulary beats a catalogue.** Pick 3-5 signature treatments that come from the material (fire: heat and embers; eyes: glow; motion: trails) and reuse them with logic. Never give every shot its own gimmick to avoid repeats: emboss, CRT, thermal, dither, VHS, CMYK, pixel sort, kaleidoscope, mirror, panels and sketch filters look cheap unless the concept is about them. Most shots are clean footage, a grade and a camera move. "Never repeat" applies to back-to-back moments, not to a deliberate motif.

**Sync is measured, never assumed.**
- Build the beat grid from the audio's own attacks: take the strongest percussive attacks (the bar accents) as anchors and space the beats evenly between them. Don't snap a weak beat to the nearest transient: it grabs a hi-hat. Never reuse a tracker's beat list unchecked; one sat 27 ms off the hits on average.
- Cuts land within 1 frame of that grid. A cut that should land on a hit but is 2-3 frames late is felt as "not synced".
- The lint's beat rules can skip themselves ("no steady pulse") on audio edits; then verify sync yourself and say so.

**Words land on the syllable.**
- Time lyrics from the vocal stem: force-align the corrected text on short windows (one line each). For held chorus notes, where aligners collapse, read note onsets off a pitch track.
- A word's first visible frame is its sung onset, ±1 frame. No fly-in that starts before the word: the entrance *starts* on the onset and snaps in within 4-8 frames.
- Nothing (a zoom blur, a flash, a cut) may hide a word for more than ~4 frames after it is sung. A word sung within 2 frames of a cut moves into the next shot, in front.
- More than ~3 words a second: build a line or a stack (LET THE / WORLD / BURN) that grows word by word. Never replace one huge word with the next in place: at 90 ms apart they pile into each other.

**Eyes deserve real work.** Measure eye positions on a full-size frame (thumbnails mislead by a whole eye). A good eye glow keeps the iris's own detail (recolour it from its luma, keep the pupil and catch-light), then adds a soft two-radius bloom and a thin anamorphic streak. It rides the plate and ignites over 4-5 frames. Ring halos, stars and flat discs read as cheap. A dive into the eye shows the next shot *inside the pupil* as the camera rushes in, drawn after the camera pass so it stays sharp.

**Restraint on hits.** The full stack (shockwave, zoom blur, chroma, flash, layered sound) is reserved for the 2-4 real drops. Ordinary hits get one element. Chromatic aberration is a seasoning, never a sauce. Grade fire on luma (a per-channel highlight roll-off turns fire lime green) and keep it orange-red.

**Get the words right before timing them** (one pipeline; it replaced two older versions, kept in `docs/archive/2026-12-02_pre-taste-floors/`). Never paint a lyric you have not confirmed: a guessed word ("I let *it* burn") is worse than no word. Show the whole phrase a viewer hears ("calling out my name", not "calling") and let it outlive its shot when the line ends on a cut. Two checks before any export: **coverage** (every voiced, loud span of the stem has words on screen; a missing sentence between two lyrics is a failure) and **sync** (every word within 1 frame of its onset, every cut on the grid).

**How to hear a song right (any song; replaces guessing).** Every step is measured:
1. **Transcribe in the models' best condition.** Run Qwen3-ASR (the best open model for sung lyrics) in **long context**: 20 s windows with a 10 s hop. Run it on both the edit's *own* audio, splices included, and that audio's separated vocal stem. Short 3-4 s fragments of a stem are its worst condition: they produced nonsense and missed whole lines.
2. **Published lyrics are a hypothesis, not the truth.** Audio edits cut, repeat and replace lines; this song's edit has no published bridge at all.
3. **Let the acoustics decide** (`showcase45/tools/lyric_judge.py`). Score each competing text (published, each model's version, and nothing) by its CTC likelihood against the stem, relative to silence. Show only text that beats "no words". A passage no text explains (processed vocals, ad-libs) gets **no lyrics**, never guessed ones.
4. **Time the winning text** with CTC forced alignment, one short window per line.
5. **Verify what the viewer sees, not what the plan says.** A word counts as shown only if its block is visible from its onset for at least 0.3 s. A line whose block closes at the next cut is a missing line. Every voiced span of the stem must be covered. Then look at one exported frame just after each line's last word.

**3D effects must be built from the picture.** Flat halos, rings and stickers floating near a subject read as cheap. Build the effect out of the footage itself, and keep every piece of it tracked to the footage frame by frame:
- the subject's own pixels as 3D particles that lift away through the moving camera, while the plate burns away along the same sweep;
- flames and steam rising off its matte;
- type locked behind it in depth.

**Hits the viewer feels.** Find the pulse that repeats in nearly every bar: measure each eighth-note slot's drum strength across all bars (in half-time trap it is the snare on beat 3, every ~2.6 s). Give that hit ONE small signature, the same every time so the viewer learns to feel it coming (a 4-5 % punch-in, or a shake that decays in about 14 frames, or an exposure pop of 5 % or less; never all of them: that is the full stack).

Give the downbeat a lighter bump. Scale both by section (soft in grief and breathers, full in drops). The full stack stays reserved for the drops. One pop per bar never strobes; still run the strobe rule on the final file.

**Sound effects are recorded, chosen and placed.** Never ship synthesized ticks, shings or glitches as filler: they read as cheap.
- **Source:** the user's own kit first, then CC0/Pixabay via `fetch`.
- **Choose:** measure each candidate (attack, where its peak sits, sub-to-air balance) and pick by job: booms with sub weight for drops, fire for "burn", air for designed moves.
- **Place:** align each sample's loudest moment to its hit. Cut risers at their peak so the silence before a drop is real.
- **Restraint:** few sounds, mixed under the music, never on a plain hard cut. The music's own drums are the beat.

**Check every export's container.** Frame count, fps and duration must match the timeline (a browser update once broke export timestamps). If they don't, remux before judging anything, and never let the lint judge a broken file.

**One shot, one place.** Never use the same source shot twice in an edit, even at different seconds, unless the repeat is a deliberate callback the viewer is meant to notice.

**Every frame of anything tracked.** Anything pinned to moving footage (type orbiting a head, an eye glow, a pupil dive) must be tracked per frame from the footage: a matte, a point track or keyframes measured on full-size frames. Then check it on a sheet of every 2nd or 3rd frame across the whole shot, not just its first frame. A ring that starts on the head and drifts off by the end of the shot is a broken edit.

**When a line names an action, do it to the picture.** "Let it all *burn*" over a titan means the titan burns: rotoscope it, and make flames rise off its matte and off the word.

**Judge like the viewer.** For every lyric moment, render the frame of the sung onset and the 2 frames after, and check that the word is readable there. Then ask of every shot: "why this shot under this line?" If the answer is "it looked cool", replace it.

---

## 16. ONE FILM, ONE LIGHT, ONE PEAK (measured on our own five finished edits, 2026-11-25)

Engine facts first: since V11-11 **translucent pixels draw at their own alpha**. Edits made before it
were tuned on glows that drew at full strength, so their streaks, embers and blooms come out fainter:
raise those layers' alpha on purpose. Look at glows and thin type at full size, and trust your eye
over lint 100.

1. **One peak.** Plan motion, brightness, saturation and loudness per section and make the last
   drop the maximum of all four. SHOWCASE45's final drop had 45 % less motion than drop 2, and
   all its drops sat within 1.1 dB of each other: the climax was the weakest moment.
2. **Withhold.** Keep one word, one colour, one framing or the full low end out until the peak.
   What was never withheld cannot arrive.
3. **One light.** Type, 3D, fire and particles take the plate's light direction, colour, black
   level, depth softness and grain. Measured: type kept the same R/B ratio (1.08) beside a
   bonfire, a crimson sky and a burning body, with 4-7x less noise than the plate. Bright things
   light their neighbours; a glowing figure next to an unlit white slab is two pictures.
4. **The grade serves the figure.** If more than ~2 % of pixels clip in one channel, or the hero
   turns into a silhouette nobody chose, the grade is broken (one shot had 82 % of pixels at
   B <= 3). Two palettes in opposition beat one palette everywhere: ours are 43-60 % warm and
   about 1 % cool.
5. **Cuts are joined, not only timed.** On the beat is the floor. Match gaze, motion vector, shape
   or light across the join. Where nothing matches, the mismatch is the idea.
6. **Respect the source.** A 720p 0.85 Mb/s clip cannot take a 1.25x push, a hard grade and a
   close-up. Check bitrate and size before casting it as the hero; get a better copy, or use it
   small, dark, fast or stylised.
7. **Sound is half the picture.** Foley, air and room under the music; a pre-lap into each section;
   a real silence before the peak; each drop at least 1-1.5 dB bigger than the one before. Never
   the same sample more than twice.
8. **Originality ledger.** List the signature idea, type pairing and palette of the last three
   edits and use none of them. Four of our five edits put a giant word behind the same titan.
   Examples in SKILL and here are examples, not the house style.
9. **Subtract last, above the floor.** Before shipping, remove one word, one effect and one sound
   from every section and compare; keep the quieter version only if it still clears the Card 2
   energy floors and the Card 4 coverage. (Truth-bench: subtraction with no floor gave a dead edit.)
10. **Check the layout of type as boxes**: nothing over an iris, no two words overlapping unless
    stacked on purpose, margins >= 5 %, no ghost of the subject through its own matte.


---

## 17. ENERGY, CAMERA AND TYPE ARE MEASURED (truth-bench, 2026-12-02)

The truth-bench edit (`kinetix-work/_truth_bench/edit`, LET THE WORLD BURN, 30.6 s) had a good
story, an 80-line plan, measured sync and lint 100, and it was lifeless. Measured on the export:

| Measure (`bench/edit_meter.py`) | truth-bench (rejected) | popular AMV short A (hype) | B (calm lyric) | Floor (hype/AMV) |
|---|---|---|---|---|
| Picture events per second | **1.14** | 2.96 | 1.59 | >= 2.5 (calm: 1.5) |
| Peak 1 s motion | **4.8** | 27.4 | 12.8 | >= 12 |
| Luma span (darkest to brightest 1 s) | **95** | 172 | 132 | >= 130 |
| Last section the most energetic | **no** (D3 1.41 < D2 2.53) | yes | yes | yes |
| Sung words readable >= 0.3 s | **48 of 62** | every line | every line | all |

**Our own past edits are not references.** MONSTERS, SHOWCASE45 and every earlier showcase were
rejected by the user too; never calibrate taste, floors or "good" against them. Two external
references (578K and 893K views) is thin: the floors only catch a dead edit. Add references the
user picks (measure, keep the numbers, delete the media).

**Why it died (each cause seen in its frames and data):**
1. **A slideshow camera.** 14 of 24 shots moved only by one `push` of 1.00 -> 1.03-1.08 eased over
   the whole shot (one was 1.00 -> 1.00: frozen); 7 got a 2-4 % punch on their first frame only,
   3 a shake; no whips, no punch on the pulse inside shots, 3 speed ramps. SKILL §3 bans
   constant zoom on every shot; nothing measured it.
2. **Beat-only cutting on a 93 BPM song.** One cut per beat at most (0.645 s) even in drop 2; the
   build held 1.3-2 s shots. On slow songs the drops need 8th-note cuts, impact frames and type
   slams to reach 2+ events/s.
3. **The peak was not the peak.** The plan said "D3: 10/10"; the meter says D3 moved less than D2.
   Plans state energy; only the decoded file proves it.
4. **A grey-sepia wash.** The ASH grade lifted blacks to 0.045 and cut saturation to 20 %, and
   the EMBER grade turned the rest brown: no frame went truly dark or bright (span 95).
5. **Type as a subtitle track.** Two fixed slots (top-left caps, lower italic), one entrance for
   every word, words accumulating one at a time, so most frames showed half a line ("THEN NO",
   "if i can't"). "THEN NO ONE CAN" ran off the right edge. The hero BURN sat behind the hood's
   matte and read "BU RN".
6. **Withhold-everything.** Card rules (withhold until D3, subtract last, hard cuts by default,
   one element on ordinary beats) all push one way; no rule pushed back. Each was right alone;
   together, with no floor, they produced timidity. The floors (Card 2) are the counterweight.
7. **Effects at invisible strength.** Shimmer displaced 0.007 UV, the embers were a few pixels:
   at sheet size neither exists. An effect a viewer cannot see at phone size is not an effect.

**What the popular references do (2 shorts, measured then deleted; numbers only):** heavy,
contrasty grades (crushed blacks, one saturated hue family), the camera never still (shake,
punch, zoom blur, focus pulls), fades to black and flashes as rhythm (luma swings 0 -> 170), a
rising energy curve whose end is the maximum, and small, tracked caps or a typewriter reveal of
the WHOLE line in the lower third: the type is readable and complete, not huge. Big type is a
tool for hook words, not the default.

**Camera family, chosen per shot (write it in the moments table):**
| Move | Use it when | Mechanics |
|---|---|---|
| Punch | a hit inside the shot | scale 1 -> 1.06-1.12 in 2-3 f (outExpo), settle 10-14 f, motion blur |
| Whip | outgoing shot moves | 6-10 f along its `flow_dir_deg`, directional blur, sound leads |
| Decaying shake | impacts, screams | 8-16 px, decays in ~14 f (`K.shake` x `K.pulse`) |
| Speed ramp | into the key frame | 1x -> 0.3x (flow) for 6-12 f -> 1.5x out |
| Drift | holds, grief | 2-4 % over the shot plus a slight x drift; never on two shots in a row |
| Zoom-through / dive | section changes | 8-14 f, the next shot inside the focal point |

**Trick menu (popular editor moves; pick by meaning, never all):**
- **Face-locked camera:** track the face per frame (`faces`), move the plate so the face stays
  pinned while the world swings (zoom, roll 5-15 deg, drift) around it. The viewer's eye never
  has to search; the world lurches instead of them. Grief and rage close-ups.
- **Velocity:** speed ramps inside a shot on the beat (2-3x into the hit, 0.3-0.5x after, flow
  below 0.5x). The most recognisable modern AMV move: time itself pulses with the music.
- **Dive / zoom-through:** rush into an eye, a mouth or a fire; the next shot is inside it
  (`kx_zoomthrough`). One per edit, at a section change.
- **Roll whip:** a whip with 6-12 deg of roll that settles; reads as a camera thrown, not slid.
- **Impact freeze:** 2-4 frames held on the best pose, inked or inverted, then snap back.
- **Re-slam:** on a fast montage, the hook word re-lands per shot (new size or place) instead of
  one block parked across 5 cuts like a sticker.
- **Black breath:** 0.3-0.6 s of black and near-silence before the last drop; type alone in it.
- **Light-matched type:** type picks up the plate's fire (glow, flicker) on fire shots.

**Genre floors.** The table above is the hype/AMV floor. Calm lyric edits (reference B) may sit
near 1.5 events/s but still swing luma and still move every shot. Talking heads and ads use §12.


---

## 18. TRUTH, PERCEPTION, INVENTION (the proof edit, 2026-12-02)

The proof edit passed lint 100, the energy floors and 62/62 words, and the user still called it
"cheap, bland, random, off-beat". Measuring the delivered file showed why:

**1. The beat was wrong, and every check agreed with the mistake.** My comb-fit grid was half a
beat out of phase: a median 310 ms from Beat This!, which librosa matched within 35 ms. Drop 2 sat
0.5 s before the real downbeat. The lint and my meter both judged cuts against that same grid, so
everything looked "on the beat".
- **Beat truth = Beat This!** (`beat_this`, final0, installed; beats AND downbeats, ~1 s a song
  on the GPU). Treat librosa as a second opinion: it should agree within ~50 ms. Investigate
  wherever the two disagree.
- **BeatScope** (`C:\Local Ai stuff\beatstudio`, MIT). Its own tracker scores like librosa
  (beat F 0.70 / downbeat F 0.41 on Ballroom). Use it for bars, sections and per-band onsets
  only after importing Beat This! beats; never as the beat source.
- **Drops** are the downbeat where the sub-bass actually enters. Confirm it on the <90 Hz band:
  all three drops in this song matched the downbeats within 30 ms.
- **Hierarchy:**
  - downbeats for section changes and big moments;
  - beats for ordinary cuts;
  - 8ths only inside a run.
  - Never cut on a slot just because it exists: a syncopated trap kick is not an 8th grid.
- **No phantom beats.** Where there are no drums, cut on the tracked beats or the vocal phrase
  onsets, never on a grid extended into silence.
- **Inserts** (flash frames, visions): pre-lap so the cut BACK lands on the beat, and put their
  sound on that beat. A thump on the pre-lap moved the felt beat 4 frames early; moving it took
  cuts on the beat from 85 % to 92 %, as Beat This! hears the export.
- **Verify on the delivered file:** `bench/edit_meter.py out.mp4 --sync --cuts timeline.json`
  runs Beat This! on out.mp4's own audio. Never judge sync against your own grid.

**2. Perception is the agent's blind spot.**
- The agent cannot hear, and a contact sheet every 0.25 s skips 14 of every 15 frames: it
  never saw most whips, ramps or flashes.
- Rules:
  - pull a strip of every frame from -8 to +8 around every transition;
  - pull frame-by-frame strips of every drop;
  - run the meter;
  - scan for frame edges (a rolled or slid plate must still cover the frame: scale by
    cos(r) + sin(r)*16/9 and by 1 + |offset| / half-width).
- The user's ear and eye are the final check: ask for Studio pins on anything timing-related.

**3. Spectacle needs invention, not a template.**
- The trick menu (§17) and any block library are VOCABULARY, not a recipe. Each edit must:
  - invent at least one move that only its footage makes possible (here: the burning crosses
    reflected inside a pupil, used as the dive into D2);
  - change at least one block in a way the last edit didn't;
  - never reuse the last edit's signature move.
- Set intensity by the edit's references and genre, not by the restraint numbers in §9 and
  §15. Those keep calm edits clean; a hype AMV needs:
  - hits that punch 10-25 %;
  - shakes of 20-40 px on impacts;
  - at least one depth or 3D moment where the footage allows it: matte-layer parallax, 3D type,
    particles built from the picture's own pixels;
  - a transition people would rewind for at each section change.
- Restraint still means contrast: quiet sections are quiet on purpose, so the loud ones can be
  louder.

**4. Code that serves the idea.**
- Write one small data-driven camera solver (moves as data: drift, push, snap, whip with roll,
  shake, face-lock pivot, dive, plus a coverage guard), not per-shot hacks. The time saved goes
  to choreography.
- Layout in the edit page uses `offsetTop`/`offsetLeft`. `getBoundingClientRect` gave viewport
  coordinates and put a plate shade at mid-frame.
- Draw type after the finish pass, because the vignette dims edge words.
- Every bespoke tool written for an edit is a missing engine capability: name it in the edit's
  STAGES.md and in PLAN.md.

**5. The innovation floor (user, 2026-12-02: "the floor is a masterclass in creativity").**
Bare minimum for every edit: psychologically gripping, a masterclass in storytelling, and at
least three constructions that make a viewer ask "what sorcery is this", each one:
- built from the edit's own footage (a matte, a depth map, flow, its pixels), not an overlay;
- carrying story, not decoration (the thing the line is about happens TO the picture);
- new: not in our last three edits, and not a stock CapCut preset. Examples of the bar, never to
  be repeated as templates: a loved one burning to ash in the arms that hold her on "let you go";
  a memory living inside a silhouette and igniting from its edges; a vertigo dolly-zoom where a
  rotoscoped face holds its size while the world rushes away.
The plan's ledger says, per construction, what makes it new and what it replaced. An agent
that writes "whip" or "zoom" there has not finished planning.

**6. Think on the page, then build, then look, then change.**
- The plan argues options for every moment (WORKFLOW).
- After each export, look at the frames that matter at full rate, write what is weak in the
  living plan, and fix the biggest weakness before polishing anything else.


---

## 19. THE FINAL WATCH AND THE GLOBAL-PHENOMENON FLOOR (user, 2026-12-02)

**Why.** The proof edit's Roxy moment (a flat inferno texture pasted inside her matte, so her face
"just turns orange") passed the agent's own check: it saw 8 thumbnails at 384 px, confirmed the
mechanism ran, and called it working. The user gave the edit 1.5/10. The matte was clean; the
construction and the judging were the failure.

**The floor.** Every second of the edit is something a stranger would stop scrolling for, and the
whole is something people would share: story that grips, sync that lands, constructions that read
as sorcery, type that is designed. Not one or two good moments in a lyric video.

**The idea pass (user, 2026-12-02: "why do you not look at the frames and think 'x would be
great here'?").** The proof edit's v5 watch produced a verdict per second and no ideas, and it
shipped at 4.5/10 with three weak seconds "explained" instead of fixed. Watching is for inventing.
For every shot, on its own frames, before building and after every export:
1. **Inventory the frame:** its light source, the eyes, the mouth, the hands, the direction of
   motion, the empty space, the texture (rain, smoke, fire, blood, cloth), what changes inside it.
2. **Ask what each of those could DO on this beat and this word:** the light spills onto the next
   shot; the mouth's scream ripples the frame; the empty sky holds the word; the motion carries
   the cut; the texture becomes the transition; the frame splits into panels; time freezes on the
   pose. Write 2-3 ideas per second in the plan, the wild one included.
3. **Pick by story and novelty,** build it, look at it at full size, frame by frame. If it reads
   fake, replace it with the next idea, never with nothing.
4. **Escalate a motif:** an idea that returns 3 times, bigger each time, beats 3 unrelated tricks.
5. **A held shot is a question, not a rest:** a shot over ~0.8 s with nothing happening inside it
   needs a reason written down, or an idea.

**The final watch (mandatory, after the last export, before saying "done").**
1. Pull EVERY frame: strips of consecutive frames covering the whole edit at a size where faces
   and type read (no 0.25 s sampling), plus full-size frames across every construction, every
   transition and every drop.
2. Watch as a viewer. For each second write one honest line: what it makes the viewer feel, and
   whether it clears the floor. "It works" / "the mechanism runs" is not an answer.
3. Score the edit 1-10 against the floor, with the three weakest seconds named. Below 9: run the
   idea pass on those seconds, build a new idea, export, watch again, and repeat: one redo round is
   not the loop. Hand back below 9 only when the user stops you; say so plainly and list exactly
   what is missing.
4. If the tools cannot make an idea look real, cut the idea or say so before building it. Never
   ship a construction that reads as an overlay.

**What makes a construction read as real, not a sticker.**
- It interacts with the picture's light: fire lights the subject from inside, spills on its
  neighbours, darkens and chars edges, throws smoke and heat haze. Grade the subject toward the
  effect; never fill a silhouette with another clip's texture and stop there.
- It comes from the subject's own pixels: particles, cracks, ash and dissolves sample the
  subject's colours and move with its motion (flow), at full resolution, every frame checked.
- It respects faces: a face never becomes a texture. If an effect crosses a face, the face is
  the hero of that frame: check it at full size.
- It has physics and time: anticipation, a front that accelerates, a tail that decays; no linear
  wipes.
- If the engine lacks what the idea needs (pixel particles, clean-plate inpainting, 3D), it is a
  PLAN card, and the edit uses an idea the tools can sell.


## 20. 3D AND LIGHT: "INCLUDE COOL 3D EFFECTS" (floor: the user's reference, 2026-12-13)
The floor is `../kinetix-work/refs/e33_ref.mp4` (40 s, watched frame by frame). Its "3D" is NOT
cards and cubes: it is **light living in depth around the footage**. Read SKILL §6.10 for the
calls; worked example `examples/oath` (review 100 before the type-behind-subject lint gap).
**What the reference does, per second, and our call for it**
| Reference move | Ours |
|---|---|
| sparks burst from a point on the hit, streaks, white-hot core, cools to orange | `w.particles('sparks', {at})`, `.time = (f - hit) / fps`, + `s.bloom` |
| embers / dust / bokeh drifting at many depths, near ones soft | `'embers'`, `'dust'`, `'bokeh'` at 2-3 z's (one far, one near with `blur`) |
| light shafts breaking around a silhouette | `kx_rays` in `s.post`, light off-frame, threshold just above the plate |
| anamorphic streaks on hot cores | `kx_anamorph`, threshold high (only sparks, glints) |
| glow soaked into highlights | `s.bloom`, threshold ABOVE the type and the plate's sky |
| giant serif title behind the subject, CA fringe, wide tracking | `k.html` at a z between plate and roto cut-out, `kx_chroma` that settles |
| the camera moving through layers | one `camera(f)` for every scene; plate far (scaled `(zoom+z)/zoom`), title mid, cut-out near |
| flash-white on drops, letterbox 2.39, grain, per-section grade | an exposure flash in the finish pass, `K.pulse` over the drops |
**Recipe (in this order):** 1. grade the plate DARK first (light only reads on dark: fog -> slate).
2. Layers in depth: plate far, title mid, roto cut-out near; one camera function. 3. Particles:
one ambient stream far + a few near and soft; a burst per big hit at a real place in the frame
(the blade, the impact). 4. Finish pass: rays, anamorph, flash, vignette, grain, bars; bloom
before it. 5. Retime where the source goes dead (a frame-filling dark close-up): hang the good
frames in slow motion on the hit; do not fight dead footage with more light.
**The 3D vocabulary (FORGE, `../kinetix-work/forge`, 2026-12-13), each on a beat and a reason:**
real 3D on a flat shot (`w.footage`: slow dolly-in for grief, a <= 5 deg orbit to show what he
holds, a vertigo dolly-zoom for dread, a rush into the face before the drop); a name written in
light while the subject holds it (`w.writeOn`); the drop as the frame shattering toward the lens
with the next shot burning behind it (`w.shatter` + sparks + flash); molten letters landing on a
tightening stagger (`w.letters`, emissive metal, not flat grey); a camera kick on every beat.
Arc: a cold, dark, desaturated build (`.look`) so warm light reads, then colour on the drop.
**Slop bans (each seen in our own spike frames, 2026-12-13):** flat grey cards on black; a 3D
move with no beat or story reason (cube on every cut); bloom over a white sky (the frame blows
out); white sparks that never cool; a uniform spark pincushion (vary size and speed, fewer);
type brighter than the light (it glows and pours rays); default heavy 3D type in front of the
subject; the same particle preset untouched in every shot; effects stacked to hide dead footage.
**Transitions by name (SKILL §6.11), judged 2026-12-14.** The stock set (`cube flip door swing
drop carousel slide spin tunnel whip zoom luma glitch lens shockwave flash burn`) is what every
template pack has: correct and clean, never the idea. Use one only where the story turns
(`tunnel` into a memory, `burn` into the last shot, `glitch` once on a hard hit), never per cut;
a hype run after the drop is hard cuts carried by camera kicks. **The signatures are ours alone,
built on the depth pass:** `depth` (a blade of light through the shot's real depth: the world
behind the subject turns over first; the drop of ASH: "his world catches fire, then him") and
`w.dust` (the shot as a point cloud blowing away in ash wisps and embers: an ending, a death).
One signature per edit section. Grade in one `s.post` for every shot (lens transitions forbid a
per-draw shader); keep each shot's own colour (ACES shoulder + split tone), never one orange
wash over a fire section (ASH's first grade did that: every shot looked the same).

---

## 21. ANY GENRE FROM A VAGUE PROMPT (the floor holds; the signature changes, 2026-12-14)
**Turn the vague ask into a brief first** (in EDIT_PLAN, 5 lines): who watches, on what screen,
the one feeling they leave with, the one sentence they repeat to a friend, the length the
platform rewards. Then build to that, not to the words of the request.
**Psychology every genre uses:** a pattern interrupt in the first second (motion + sound + a
question the viewer wants answered); open loops (show the payoff's edge, close it later);
contrast before every peak (quiet -> loud, dark -> light, slow -> fast); the peak-end rule (the
strongest moment last, a clean ending: people remember those two); faces and eyes hold
attention, and a gaze leads the next cut; rhythm the body can predict, then one surprise.
**Podcast / interview / talking head.** The words are the music: cut on breaths and stressed
syllables (`captions` word times), never mid-word; `talk` cuts the air and fillers in one call
(cuts snapped into silence) and hands back captions in edit time. Signature: the guest's strongest line as big
3D type BEHIND them (roto matte, `k.world` letters or HTML at a z), landing on the stressed
syllable; a `w.footage` push or a depth punch-in on the hook word; B-roll (`fetch`) the instant a
thing is named. Hooks: open on the best 3 s line, not on "hi". Sound: `sfx:whoosh` low under
punch-ins, a `music:chill` bed ducked under speech (k.audio gain stops), silence before the line
that matters.
**Photos (client, brand, property, hospital, product).** A still is a shot you have not moved
through yet: `kinetix depth` each photo, `w.footage` it, a `k.move` per photo (arc, dolly,
vertigo on the hero), light in depth (dust in a sunbeam, bokeh at night), `depth` blade or `hold`
between rooms. Order is a story (arrive -> people -> the craft -> the result -> the brand);
type is designed (a size ladder, the brand's own font if supplied); real blacks even when the
brand is white. Sound: `music:bright` or `music:epic` at the brand's pace, `sfx:` on reveals.
Never Ken Burns on a flat card: the floor is 2.5D. Source quality: `fetch` returns a contact
sheet: pick the sharpest, >= 1080 px on the short side for a hero (provider=wikimedia 1920 px).
**From nothing (stickman, explainer, logo, kinetic type).** Everything is code, so make it
alive: characters on a skeleton (`K.rig`, SKILL 6.13: poses keyed per beat, bent limbs, smears),
anticipation-action-follow through on every move, squash and stretch, impact frames (one white frame, a shake, `sfx:impact`),
camera moves in `k.world` even on 2D art (layers at z), particles on hits, a motif that returns.
Write the beat sheet against a `music:` cue's exact beats (beat i = i * 60 / bpm). Sound design
is half of it: a hit for every contact, whooshes on fast moves, a riser into the climax.
The energy floor holds for animation too: picture events are cuts, impact frames, camera snaps
and flashes, so a fight shot as one long take needs 2-3 of those a second (a cold agent's ink
duel measured 0.87/s: beautiful and slow). The quietest stretch is short and chosen.
**Judge every genre the same way:** watch out.mp4 as a stranger, second by second (Card 9); ask
of each signature "does a template pack have this?" (Card 10); a weak second gets a new idea.

---

## 22. LYRICS AND WORDS YOU CAN TRUST (moved from WORKFLOW, 2026-12-14)
- Run `captions(src, song=true)`, then READ the result. ASR mishears sung lines: on the
  KX-COLD-20 song it got two words of the hook wrong, and the user caught it.
- Get the published lyrics with ONE web search (title and artist from the file name or tags).
  Where the user has said what is sung, they win.
- Time the CONFIRMED text: `captions(src, song=true, lyrics="<text or lyrics.txt>")` force-aligns
  those words on the vocal stem, the whole lyric on the whole song at once, so announcements, ad-libs
  and long silences do not shift it (a 1905 quartet: 96 of 107 words within 0.15 s of hand-checked
  times, median 0.04 s, none lost). Spot-check the hook words and the held notes, then write `[{text, onset_s}]` for the meter. A web search may refuse to quote lyrics: a
  public-domain song's text can come from the user or a PD source; never paint ASR unchecked.
- Generate the on-screen words (`words_on_screen.json`: `[{w, t, out}]`, edit seconds) from
  the aligned file BY CODE; the edit reads it. A hand-typed word list dropped 10 of 62 sung words
  and a group exit at a cut hid 4 more (truth-bench). Check: `bench/edit_meter.py out.mp4 --words
  <aligned> --shown words_on_screen.json --offset <song s at edit 0>`.
- Never put an unconfirmed word on screen. Real quotes on screen are attributed (PLAYBOOK §13).

---

*You're not filling a checklist. You're making something a person will feel. Emotion first, story second; everything else serves those two. When torn between safe and bold, choose bold, then make sure it still reads.*
