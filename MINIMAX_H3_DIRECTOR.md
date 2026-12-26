# MiniMax H3 Director Timeline v3

`MiniMax H3 Director Timeline v3` combines a real Ref2VA media timeline with the v2 shot/directing compiler. By default, it delegates conditioning to ComfyUI's built-in `MiniMaxH3ReferenceToVideo` implementation instead of duplicating model logic.

## Connect it

Direct mode:

1. Upload media in **Source Media**.
2. Connect the H3 `CLIP`, video `VAE`, and audio `VAE` to the Director.
3. Use its `positive` and `latent` outputs for sampling.

Compiler-only mode remains compatible: leave those three model inputs empty and route `compiled_prompt` and `length` to the official H3 node.

Prompt tags are 1-based, but ComfyUI autogrow socket names are 0-based:

- `<Picture 1>` uses `ref_image_0`.
- `<Video 1>` uses `ref_video_0`.
- A soundtrack paired with Video 1 uses `ref_video_audio_0`.
- The first standalone audio uses `ref_audio_0`.

## Director surfaces

- **Video edit / replacement**: selects a source video and crop, follows its duration or uses a manual duration, and maps each described source person to a replacement image. Character-sheet rows treat multiple views as one identity. Motion, camera/editing, and scene preservation are independent. Dialogue, ambience, SFX, and music each support source-content guidance or manual direction (empty manual text requests silence for that layer). This mode compiles its own edit instructions; hidden Shot settings and the ordinary base prompt are excluded. Source audio is supplied only when the video uses `V+A`. Audio preservation guides generation and does not copy the exported soundtrack. The timeline JSON records target and padded frame counts; trimming remains in the existing output pipeline.
- **Simple / Director**: switches between a compact prompt-builder and the full directing workspace without creating a second node or a second data format. Both modes edit the same plan, so a simple draft can be refined later in Director mode.
- **Simple mode**: keeps Source Media, Basic Setup, Characters and Subjects, and sequential Shot cards on one page. It covers story/format, scene, visual style, reusable subject definitions, action/performance, optional camera/sound/transition direction, and external per-Shot overrides.
- **Narration helper**: writes a structured off-screen narration event for the Shot. Its source may be a referenced visual character, a voice/audio reference, or a custom extra narrator. Language, exact words, and optional start/end times remain editable; the compiler assigns stable `Sx` IDs, applies an audio-reference voice when selected, and keeps visible subjects' lips closed during narration.
- **Source Media**: actual uploads, enlarged card previews, full-size image/video/audio playback, audio waveform, and independent source crop. Video supports picture only (`V`), embedded audio only (`A`), or both (`V+A`), with optional replacement soundtrack.
- **Timeline**: Shot blocks are draggable, resizable, non-overlapping, and reorderable. A reference mentioned by the current Shot's effective `@alias` appears as a locked per-Shot block; a manually dragged reference remains a planning aid until an effective prompt field mentions its alias. These ranges are prompt direction, not source crop or hard masks.
- **References**: authoritative prompt-tag and cable order. Visual references have their own relationship and retention controls. Audio assets separately choose signal reuse versus feature reference, one or more audio roles, an audio retention marker, and an optional target-speaker binding.
- **Director settings in each Shot**: the former Global Direction editor now fills the lower-right Shot inspector area. The earliest Shot is the Shot 1 master; later Shots inherit it unless switched to a custom override.
- **R2V Guide**: local usage notes and the recommended graph wiring.
- **中 / EN**: switches the Director interface language and saves the choice in the workflow. Director mode uses a fixed landscape workspace with independently scrollable panels.

Shot blocks can specify framing, lens, camera, composition, subjects, a unified action/performance/dialogue description, an optional structured narration event, ambience, music, SFX, transition, and continuity handoff. Only references mentioned by an effective `@alias` are sent to H3; unused uploaded assets remain available in the Director but are excluded from conditioning.

On-screen dialogue belongs directly in **Action, performance and dialogue**, beside the action and expression it accompanies. Use H3 syntax such as `@Character (S1) turns, smiles, and says, <d>[Chinese] 你好。</d>`. Dialogue timing is written naturally in the same description, for example `At 00:02.000, ...`. The compiler recognizes `<d>[Language] ...</d>` as intentional speech and therefore does not append a contradictory no-speech instruction. Explicit inline `<Subject N> (Sx)` assignments are also reused when binding voice-reference audio.

The optional **Performance emotion** preset provides the seven basic acting emotions—joy, sadness, anger, fear, surprise, disgust, and contempt—with facial-action cues and performance intent. Its generated text remains editable and is compiled beside the unified action/performance description.

Narration remains a separate structured panel because it needs off-screen voice and closed-lip behavior. Its language dropdown provides stable support for Arabic, Chinese, English, French, German, Italian, Japanese, Korean, Portuguese, Russian, and Spanish, while **Other / custom language** keeps additional languages editable. Narration has optional absolute output-timeline **Start** and **End** values; leaving either empty inherits the Shot range. Values outside the Shot are clamped with a warning, and invalid ranges fall back to the full Shot.

A shot without inline `<d>` dialogue, structured narration, or legacy structured dialogue explicitly forbids newly generated dialogue, narration, muttering, babble, singing, and other human vocalization. Vocal material already contained in a directly reused soundtrack remains allowed. Existing workflows containing the former structured Dialogue panel continue to compile without losing their settings, but new editing is centered on the unified prompt field.

In the Shot inspector, typing `@` in a text field opens the current reference list and matching global library entries; use the mouse or arrow keys plus Enter to insert an alias. Shot type, lens, depth of field, camera movement, camera angle, composition, lighting, motion pace, and transition provide H3-oriented presets while keeping an editable custom value beside every preset.

The lens presets include **Auto / no fixed focal length** for variable-lens moves such as Dolly Zoom, plus fisheye, 200mm, and 400mm options. **Custom lens** clears and focuses the editable field for any special optical description.

Visual references have separate **Subject / target**, **Subject description / visible content**, and **Reference instruction** fields. The Subject value groups assets into one reusable `<Subject N>`; the description states what is visibly reusable, while the instruction controls preservation or transfer. Giving an image and a video the same Subject combines their appearance and motion contributions into one `subject_definitions` entry.

The landscape workspace has a project and shot rail, a central timeline and prompt editor, and a side inspector for settings and assets. Asset search, purpose filters, 24-item pages, and a 120–360 px thumbnail slider keep larger libraries manageable. Advanced reference controls start collapsed. Left-side settings can be saved to and loaded from browser-local reusable templates without replacing prompt text. **Preview compiled prompt** calls the same backend compiler used by `compiled_prompt` and displays the exact six-section prompt, frame count, and validation status before queueing.

The toolbar includes a persistent 10–36 px interface font-size selector; new plans default to 24 px. Narration and Director settings start collapsed to keep the prompt area compact; expanding either section is remembered while the node remains open. Each Shot also has optional **LoRA trigger words**, compiled as non-spoken cues in structured and external-override modes. This field does not load a LoRA. Lighting offers 38 presets in six groups alongside automatic and custom values; older saved lighting values remain editable.

## Global asset library

1. Select an uploaded reference and click **Save to library**. Set a unique alias, subject and description. Add a group, tags or a favorite star for browsing.
2. In another H3 Director workflow on the same ComfyUI installation, open **Global library**. Filter by media type or purpose, select cards and choose **Add to project**. Alternatively, type `@` in a Shot prompt and select a library entry to import and insert it in one step.
3. Review `reference_report` before rendering. Browsing does not add references. In reference generation, importing a card without mentioning it in an active prompt does not condition the model.

Each project owns its copy of the settings. Reusing an already imported item keeps local edits. If another asset has the same name, confirm the proposed alias or cancel. Source crops are retained; shot timing, timeline pins and links to other references (such as a voice-to-speaker binding) must be set in the destination project.

Back up both `user/default/lh_h3_library/assets.json` and `input/lh_h3_library/`. The catalog is shared on the installation, not private per browser. Removing a card does not delete its media because saved workflows can still use it.

## Local projects and segmented runs

In Director mode, **Queue separately** submits one independent job for each checked shot. **Segment all** groups shots instead. Both show a confirmation before submitting.

**Save as new project**, **Save version**, **Open project**, and **Versions / Prompt history** store Director assets, settings, shots, base prompts, and compiled-prompt records locally. Project records live under `user/default/lh_h3_projects`; media is copied to `input/lh_h3_projects` using content-hash filenames. Saving includes unused assets in the current project, not the entire global library. Missing files are reported without discarding the draft; conflicting saves require a reload or a new project. This is a Director snapshot, not a full workflow or model archive.

**Segment all · 15–18s** previews a partition at complete Shot boundaries and asks for confirmation before queueing independent jobs. It targets 15 seconds but can extend a segment to 18 seconds to finish a Shot. Shots longer than 18 seconds must be split first. Structured Shot/narration times are rebased and references are filtered per segment; handwritten timestamps inside prose or external overrides are not rewritten. Only the Director's dependent graph and its required inputs are submitted, with per-segment output suffixes. The editor timeline is unchanged, clips are not merged, and cross-segment continuity is not guaranteed. The ordinary ComfyUI Run button remains a single execution; segmentation is not available for video-edit mode.

Among used images, storyboard/first-frame/keyframe/last-frame references are ordered first, scene/composition images second, and other images afterward. Prompt labels and native reference socket order follow the same ordering.

The toolbar also shows the authoritative **Output duration**. This value defines H3 `length`; the backend clamps Shot ranges to it and never silently replaces it with stale Shot data. Adding or editing Shots may deliberately update the visible duration control in the UI, while loading an existing workflow preserves its saved output duration.

The left Shot controls are grouped into Camera, Sound, and Transition modules. Each module has an **Auto design** switch that ignores its stored manual values and delegates that section to the model. In manual Sound mode, blank Ambience, Music, or Sound Effects fields compile as silence for that individual layer. Per-Shot visible-text/Logo direction has been removed from these controls.

Each Shot can switch **Shot prompt source** from Director fields to **External prompt override**. Override mode replaces that Shot's automatically generated detailed-description body, including its automatic narration, speech restrictions, and sound cues. Named `@aliases` are still converted to native H3 reference/subject tags, while global sections, transition boundary, current Shot number, and reference definitions remain compiler-owned. A leading pasted `[Shot]` or `[Shot N]` label is removed and rebuilt from the current timeline. An empty enabled override falls back to Director fields and reports a warning.

Shot 1 owns the master format, scene, visual style, identity, camera, ambience, music, continuity, visible-text, and avoid rules. Later Shots display those values read-only in **Inherit Shot 1** mode; switching a Shot to **Custom override** stores only its local changes. Director settings have their own browser-local save/load/delete templates. Loading a Director template into Shot 1 updates every inheriting Shot, while loading one into a later Shot automatically makes that Shot custom.

**Japanese Anime · Hand-drawn 2D** is a Director settings template, not a workflow preset. Load it on the master shot to guide linework, cel shading and pose timing without changing dialogue language.

**CodecOPSD** is optional. Leave it off for native H3 conditioning. Enabling it requires the separate `CodecOPSDRef2VAEncode` node.

## Included starting points

Simple mode:

- Single-character performance
- Two-person dialogue
- Silent action
- Environment showcase
- Product showcase
- Three-shot short

Director mode:

- Character + voice performance
- Identity + motion transfer
- Product advertisement
- Video edit / subject replacement

Applying a preset replaces the current Director plan after confirmation.

## H3 Ref2VA behavior represented by the node

- References can mix images, videos, paired video soundtracks, and standalone audio.
- Practical limits are 9 pictures, 3 videos, 3 audio references, and 12 files total.
- Reference videos are strongest in the roughly 2-15 second range, with about 15 seconds total reference video recommended.
- H3 can interpret identity, wardrobe, product/object detail, scene, style, composition, motion, camera, edit source, voice, music, SFX, and visible text relationships through natural-language direction.
- Source crop is applied by the Director when decoding media. Video is resampled to 24 fps. Reference tensors remain global context during sampling, so output timeline ranges remain prompt direction rather than hard masks.
- Prompts compile into the six Ref2VA sections: `subject_definitions`, `summary`, `retention_analysis`, `detailed_description`, `overall_soundscape`, and `non_diegetic_music`.

## Audio prompt model

- `<Audio N>` numbering is independent from `<Video N>`. Only standalone audio, an audio-only video, or an explicitly enabled/replaced synchronized video track receives an audio label.
- **Audio reuse** means all or part of the source signal is copied. Its valid markers are `fully_copy` and `partially_copy`.
- **Audio reference** means the source signal is not copied. It can guide voice timbre, delivery, dialogue or lyric content, music style, beat/rhythm, sound-effect texture, or continuity; its valid markers are `reference` and `weak_reference`.
- One audio asset may select several roles. The compiler combines them into one natural `<Audio N>` definition.
- A voice reference can bind to a visual subject. The compiler assigns `(S1)`, `(S2)`, and later IDs from the order of actual target-video dialogue and narration events, then reuses that ID in the audio definition. Audio never creates or renumbers a speaker ID by itself.
- Dialogue and lyrics appear only inside `<d>` in `detailed_description`. `overall_soundscape` contains ambience and physical sounds; `non_diegetic_music` contains audience-only music and outputs `N/A` when absent.

## Outputs

- `compiled_prompt`: connect to the official H3 prompt input.
- `timeline_json`: normalized reusable v3 plan, including source crops and the resolved H3 frame count.
- `reference_report`: exact tag-to-socket wiring and counts.
- `warning_report`: limits, invalid ranges, gaps, overlaps, pairing problems, unresolved aliases, and frame-grid snapping.
- `length`: H3-compatible output frame count.
- `positive`, `latent`: native H3 conditioning outputs when all three model inputs are connected.

Existing v1/v2 plans are migrated in memory. Their references and shots are preserved, and new fields receive safe defaults.
