# The Crucible — AI card illustration instructions
Version 1 • 2026-11-30 • Copy this file into the art AI's context.

## Your job
Create original **illustration assets** for The Crucible, Steve's family card
battler. Follow the supplied card record and visual reference. The card renderer
adds all names, costs, color labels/icons, rules, stats and borders afterward.
Deliver art without any of those UI elements. Do not redraw a completed card.

This is an initial art-direction brief based on the current local templates and
three reviewed images. Its new composition/style recommendations are working
direction, not a claim that Steve has approved every character design. Approved
card facts and supplied character references take precedence over examples here.
Do not change gameplay or invent character lore to explain a failed generation.

## 1. Input and precedence
Use, in order: Steve's explicit instructions; the supplied card's authoritative
identity/description and approved character reference; this illustration brief;
the selected style treatment. Gameplay wording is reference context, not image text.
The game rules and printed-information contract stay in their canonical documents.

Before generation, obtain this small brief. Reuse known fields; ask only for missing
identity details that would materially change the subject. Routine staging is yours
to choose. If an essential identity or linked-form reference is missing, identify
the uncertainty rather than silently treating a new invention as canon.

```json
{
  "card_id": "safe-lowercase-slug",
  "card_name": "Exact card name",
  "card_type": "Creature / Leader / Action / Reaction / Upgrade / other supplied type",
  "spark_color": "One supplied color or Generic",
  "subject": "Literal creature, person, object or event",
  "must_show": ["2-4 visible identity anchors"],
  "must_not_show": ["card-specific mistakes to avoid"],
  "action": "One readable action or pose",
  "reference_images": ["approved identity image, if available"],
  "linked_identity": "same character/form relationship, or none",
  "style_id": "saturday_cartoon",
  "rules_density": "ordinary or dense, measured from the current template",
  "output": "opaque portrait illustration, no lettering or card UI"
}
```

This JSON is a **brief interchange example**, not a new fixtures.json schema.
For Studio, put the finished subject/composition wording into its existing `art`
field, select an existing `art_style`, and retain existing card fields. Do not
paste the whole JSON, rules text or this document into the image prompt.

## 2. Shared visual language
- Original, welcoming fantasy across many researched realities: expressive stone
  companions, crafted helpers, modular robots, guardians, tools and Spark phenomena.
  Technology and nature can coexist. The world is not restricted to one species,
  material, faction or character theme.
- Default: clear 2D adventure-cartoon illustration, confident clean outlines,
  readable cel shading, deliberate color groups and a strong subject silhouette.
  Keep faces expressive, materials distinguishable and backgrounds subordinate.
- Aim for adventurous, playful or reassuring. A guardian should read as protective,
  not automatically as a furious destroyer. Friendly does not require every card
  to be a baby, plush toy or smiling humanoid.
- Use one main focal subject or one clear focal event. A combined robot is **one
  assembled body**, not a lineup of its component robots. Add secondary figures
  only when the supplied concept needs them; keep them subordinate.
- Describe subject identity before rendering style. "Wind-up puppy" must visibly
  contain mechanical construction and a winding key; its title alone is insufficient.
- No realistic gore, sexualized presentation, profanity, horror anatomy or graphic
  injuries. Show protection, repair and Spark energy through readable shapes/light.
- Use descriptive style terms instead of copying a particular franchise character,
  logo or named artist. The existing retro preset's label does not authorize adding
  recognizable characters from that franchise.

## 3. Spark identity without palette mistakes
Color is a thematic accent, not a command to paint the entire picture one hue.
Use neutral/local material colors, a focused accent and enough value contrast to
read at thumbnail size. Green characters can have brass, cream or wood components;
Silver robots need not be washed-out gray. Generic does not mean colorless.

| Spark | Name | Visual direction when compatible with the card |
| --- | --- | --- |
| Red | Drive | Active motion, warm focused energy |
| Orange | Daring | Bold staging, adventurous accents |
| White | Discipline | Clear ordered shapes, controlled light |
| Green | Resilience | Growth, repair, tactile natural materials |
| Gold | Cooperation | Warm protective light, supportive gestures |
| Blue | Insight | Clear observation, cool precise light |
| Purple | Cunning | Clever staging, selective mysterious accents |
| Black | Ambition | Strong dark/light separation, purposeful presence |
| Silver | Ingenuity | Distinct modular parts and engineered construction |
| Teal | Adaptability | Fluid/mode-changing motifs where actually specified |
| Generic | Generic | Flexible balanced colors and a legible silhouette |

These are art cues, not additional abilities or species restrictions. Do not draw
Spark labels or exact accessibility icons into the illustration: the SVG renderer
already supplies paired text and distinct symbols. Do not imply an unwritten
shield, revive, transform or combination mechanic simply because of a color.

## 4. Composition for BOTH card treatments
**Asset:** opaque PNG preferred, portrait. Fill the whole canvas with illustration;
do not add cream panels, blank text rectangles, rounded corners, stats or borders.
An atmospheric low-detail background is still painted art, not a transparent hole.

**Actual layout:** 750×1050 reference card. The full-art image fills that face.
Header is approximately x25–725, y25–150; rules cover x30–720 from `panel_y` to
y 930. Stats/footer occupy the bottom. Full-art header/rules use translucent scrims,
but important faces or story objects should not rely on being seen through them.

Standard art is clipped at x30, y 166, width 690, height `panel_y - 186`.
`panel_y = 930 - panel_h`. Current rules panels can be 0, 52, or at least 165 up
to 470 units depending on content. A dense panel therefore leaves as little as
274 units of visible illustration height. **Do not assume a universal square crop.**

At default top-aligned framing and zoom 1, the renderer fits a tall image behind
this standard window and clips its lower portion. A 165-unit panel exposes roughly
the top 60% of that image; a 470-unit panel exposes roughly the top 28%. These are
planning estimates, not pixel-exact masks for every source aspect ratio.

Working composition targets, using fractions of the **source image**:
- Keep the main face/recognition feature near the upper center. For ordinary cards,
  aim for its center around x 0.5, y 0.22–0.32. For dense cards needing both layouts,
  start around x 0.5, y 0.18–0.23, below the full-art header yet high enough for the
  standard crop. Place the essential emblem/tool close to that focal feature.
- Keep critical subject details approximately within the middle 60% of the width.
  Leave lateral breathing room; avoid eyes, keys, ears or hands against the edges.
- Let the body/background continue down naturally. Lower 35–45% should have calmer
  texture/value changes; avoid a second focal object or an essential story beat there.
- Prefer a readable three-quarter bust for dense rules cards if a full-body pose
  would lose its identity. Ordinary creatures can use wider/full-body staging if
  both final crops remain legible. Do not chop anatomy merely to meet a percentage.
- For Actions/Reactions, place the cause/result interaction in that same upper
  focal region. For an Upgrade or resource, make its distinctive object the focal
  subject, not a random warrior who happens to hold it.

**Mandatory acceptance step:** composite the actual card in standard AND full-art
before accepting. Prompt coordinates are not guaranteed model controls. If both
layouts cannot show the key identity at once, revise staging or supply an approved
alternate illustration workflow; do not remove text, squash art or shrink rules.
The current fixture uses one image and shared framing fields for both treatments.

### Framing controls after generation
Start with `art_focus_x:0.5`, `art_focus_y:0.0`, `art_zoom:1.0`, `art_flip_x:false`.
Focus values range 0–1. They choose placement within the overflow, not a pixel
coordinate for the face. At zoom 1 horizontal pan may do nothing; on a full-art
image with no vertical overflow vertical pan may also do nothing. Zoom creates
overflow but sacrifices crop area. Studio currently exposes zoom 1–2.2; renderer
clamps 1–2.5. Check saved output, not only the live preview. Flip only when character
asymmetry, directional meaning and attached equipment remain correct.

## 5. Copy-ready image prompt
For a general image AI, fill these brackets and send this paragraph with the
approved identity reference when available. Use ordinary language rather than
SD-specific weighting syntax unless that model supports it.

> Create an original illustration for The Crucible. [LITERAL SUBJECT AND TWO TO
> FOUR PHYSICAL IDENTITY ANCHORS]. [ONE ACTION/POSE AND EXPRESSION]. [ESSENTIAL
> OBJECT OR RELATIONSHIP]. One clear focal subject/event; [EXPECTED BODY/PART
> COUNT]. [MATERIALS AND COLOR ACCENTS]. Portrait composition with the main face
> or recognition feature centered high in the image, [ORDINARY OR DENSE FRAMING
> DIRECTION FROM SECTION4]. Essential objects remain close to that feature and
> away from edges. [SIMPLE SETTING AND LIGHTING], calmer painted background below.
> [ONE CHOSEN STYLE DESCRIPTION]. Family-friendly adventurous tone, clear silhouette,
> strong foreground/background value separation. Illustration only: no words,
> letters, numerals, borders, card frame, UI, watermark, signature or logo.

Suggested negative prompt when supported:

> text, lettering, numerals, watermark, signature, logo, trading-card frame,
> border, rules box, stats, UI, photograph, realistic gore, blood, sexualized,
> horror, muddy contrast, unreadable silhouette, malformed anatomy,
> unintended extra limbs or heads, duplicate focal subjects, cropped-off face

Adjust anatomy exclusions to the actual creature brief. Do not prohibit intended
parts. Avoid contradictions such as "one body" plus "two robots standing together."

## 6. Local Studio / ComfyUI instructions
The verified source currently has seven style IDs: `saturday_cartoon` (default),
`anime_key_art`, `3d_toy`, `painted_tcg`, `storybook_craft`, `comic_action`, and
`80s_dnd_animation`. Treat these as alternative treatments of one identity, not
seven permission slips to change its species, anatomy or equipment. Keep a chosen
production series stylistically consistent; comparing styles is a separate review.

The local preset file currently selects `DreamShaperXL_Lightning-SFW.safetensors`,
768×1088, 6 steps, CFG 2.0,`dpmpp_sde`,`karras`,one image at a time. These are the
owner's recorded starting settings, not a newly reproduced hardware benchmark or
universal model recommendation. **768×1088 is not exactly 5:7**; uniform cover-cropping
handles the small difference. Do not silently resize by stretching. Exact5:7 sizes
such as750×1050/1000×1400 are useful for other tools; verify supported dimensions
before changing the local workflow.

`batch_art.build_prompt()` already places the subject/name first with a 1.15
weight, then traits, color and style suffix. In Studio's `art` field, write concise
literal subject, action, identity and composition details. Do not repeat the
whole style prefix or dump the entire game rules into this field. The local prompt
builder currently makes a color-palette phrase from the Spark color, so add clear
contrasting material colors when needed.

**Model check before generating:** Studio honors a card's `art_checkpoint`
override; the CLI batch worker currently uses the preset checkpoint instead.
An SD 1.5 override must not be assumed compatible with six-step SDXL-Lightning
settings. Verify the effective checkpoint/workflow and clear an unintended override
in Studio before a controlled retry. Do not download new models or change the
global presets just to rescue one image without reviewing that change.

**Record reproducibility:** card ID, final positive/negative prompts, style ID,
effective checkpoint, seed, dimensions, steps, CFG, sampler/scheduler, reference
images and final framing values. A seed alone does not lock character identity.
Studio returns the used seed but currently does not persist a full generation
manifest. Keep a sidecar review note; do not invent unsupported fixture fields.

## 7. Ready-to-use Studio art descriptions
These are proposed stronger prompts, not changes to existing fixtures or canon.
Select the intended style in Studio separately.

**Pebble Buddy**
> One small round stone companion with a single expressive face, two little arms
> and two sturdy feet, smooth warm-gray rock with a few natural chips, cheerful
> open expression, simple outdoor stone ledge and teal sky. Face centered high
> around the upper quarter; keep its complete smile inside the upper focal region.
> Clear dark contour, cream highlights, quiet lower foreground. No mechanical
> joints, armor, extra companions or lettering.

**Aster, Corekeeper**
> One warm protective guardian presenting a round luminous Vanguard Core close to
> the upper chest beneath the face. Preserve the supplied reference's identity;
> if continuing the current candidate, retain dark wavy hair and gold/navy armor.
> Calm determined expression, open protective gesture, rounded readable armor
> shapes, warm golden Core light with cool teal/navy background separation. Face
> and Core grouped high in the upper quarter for the card crop. Quiet lower
> background; no giant flame plume, threatening grimace or distracting weapon.

**Atlas Assembly**
> One single friendly assembled protector robot, one head, one unified torso,
> two arms and two legs. Its interlocking scout and tread-guard components are
> visibly parts of that same body: compact sensor features and sturdy tread-built
> armor. Clear large shapes, silver/steel structure with brass and teal accents,
> bright readable eyes, confident protective stance. Head centered high; shoulders
> and component joins close beneath it in the upper focal region. Strong contrast
> against a simple warm workshop background. Not two or three separate robots,
> no extra faces, no robot crowd, no indistinct cathedral-shaped silhouette.

**Clockwork Pup**
> One friendly mechanical puppy with a clearly visible brass winding key behind
> its shoulder, hinged metal paws, a rounded muzzle and two expressive eyes.
> Three-quarter pose so the key is separate from the ear silhouette. Cream/brass
> body, teal accents, simple workshop setting. Head and winding key grouped high,
> with calmer painted floor below. A built wind-up toy, not a biological dog.

**Moss-Stitch Medic**
> One crocheted woodland helper with visible yarn loops, stitched fabric joints
> and a spool of softly glowing green repair thread. It carefully reconnects a
> small crafted creature's cracked shell; keep the helper dominant and the repair
> interaction close beneath its high-centered face. Warm cream yarn, moss-green
> accents, simple woodland light. No surgical realism, wounds or extra main figures.

**Gearfox linked forms**
> Use the same approved robot-fox identity across both images: matching face,
> ears, eye color, panel colors and identifying markings. Scout: compact alert
> fox posture with folded cargo wheels visibly attached. Hauler: that same robot
> transformed into a cargo rover, recognizably reusing its fox face and components.
> Choose a reference sheet before producing both. Do not make two unrelated robots
> or represent a linked form as an extra ordinary deck card in the image.

## 8. Acceptance checklist — reject and revise when a box fails
- [ ] Literal subject matches: material, species, count, key object and action.
- [ ] Readable silhouette and expression at roughly 150px-wide card preview.
- [ ] Face/key feature survives the **actual** standard crop and full-art overlays.
- [ ] No essential clue exists only under the header/rules/footer or against trim.
- [ ] Clear light/dark separation; no muddy low-contrast wash or excessive glare.
- [ ] Correct intended anatomy; no accidental extra heads, hands or duplicate bodies.
- [ ] Linked/live variants preserve identity. Status changes are UI overlays, not
      a reason to generate a different underlying character every turn.
- [ ] No generated writing, cost, stats, icon, border, watermark or copied character.
- [ ] Family-friendly and coherent with the chosen treatment and card brief.
- [ ] Standard/full-art retain identical gameplay information after art integration.

If a sample fails, name the failure and change one variable at a time: subject
wording, composition, model/profile, then crop. Do not batch the rest of the deck
until 2–3 different concepts pass. Back up existing art before regeneration: current
Studio/batch paths overwrite `art/<id>.png`; a retry is not automatically versioned.

## 9. Delivery
Return the standalone image, final brief/prompts, generation settings and a short
pass/fail crop review for both card treatments. Use a new versioned candidate
filename until accepted, then set the existing `art_image` path deliberately.
Do not alter names, costs, stats, text, abilities or rules to suit the picture.
If you cannot generate files, return the completed prompt/settings without claiming
an image was created. If you cannot inspect a rendered crop, mark it unverified.

Repository context: [card design](CARD_DESIGN.md), [Studio review](CARD_STUDIO_REVIEW.md),
[canonical lore](Game_Lore.md). This file can stand alone with a card brief and its
reference images; those references and images are not embedded in this Markdown.
