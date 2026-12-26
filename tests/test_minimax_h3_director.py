import json
import pathlib
import sys
import unittest
import tempfile
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch
from fractions import Fraction

import av
import numpy as np


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import lh_minimax_h3_director as director


def image_ref(index, name, **values):
    ref = {
        "id": f"ref_{index}",
        "name": name,
        "type": "image",
        "subject": name,
        "purpose": "identity",
        "mode": "preserve",
        "fidelity": "strict",
        "start": 0,
        "end": 10,
        "enabled": True,
        "sourcePath": f"{name}.png",
    }
    ref.update(values)
    return ref


def shot(index, start, end, action, **values):
    item = {"id": f"shot_{index}", "title": f"Shot {index}", "start": start, "end": end, "action": action}
    item.update(values)
    return item


class DirectorCompilerTests(unittest.TestCase):
    def test_library_snapshot_and_deduplication(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(director.folder_paths, "get_input_directory", return_value=tmp), \
                patch.object(director.folder_paths, "get_user_directory", return_value=tmp):
            root = pathlib.Path(tmp)
            director.Image.new("RGB", (520, 320), "blue").save(root / "Alice.png")
            request = director._project_request
            ref = image_ref(1, "Alice", description="Blue hair", timelinePinned=True)
            save = {"action": "library_save", "ref": ref, "tags": "blue", "group": "cast", "favorite": True}
            first, = request(save)
            self.assertNotIn("timelinePinned", first["ref"])
            self.assertTrue((root / first["thumbnail"]).is_file())
            with self.assertRaises(ValueError):
                request(save)
            rows = request(dict(save, ref=dict(ref, name="Other")))
            self.assertEqual(rows[1]["ref"]["sourcePath"], first["ref"]["sourcePath"])
            (root / "Alice.png").unlink()
            snapshot = request({"action": "library_list"})[0]
            plan = {"references": [dict(row["ref"], id=row["id"], start=0, end=5) for row in rows],
                    "shots": [shot(1, 0, 5, "@Alice turns to the left.")]}
            prompt, timeline, report, *_ = director.compile_director("", 5, plan)
            self.assertIn("Blue hair", prompt)
            self.assertEqual([r["name"] for r in json.loads(timeline)["references"]], ["Alice"])
            self.assertIn("@Other", report)
            request({**first, "action": "library_save", "ref": dict(first["ref"], description="New")})
            self.assertEqual(snapshot["ref"]["description"], "Blue hair")
            with self.assertRaises(ValueError):
                request({**first, "action": "library_delete"})
            latest = request({"action": "library_list"})[0]
            self.assertEqual(len(request({**latest, "action": "library_delete"})), 1)
            self.assertTrue((root / snapshot["ref"]["sourcePath"]).exists())
            with self.assertRaises(ValueError):
                request(dict(save, ref=dict(ref, sourcePath="../escape.png")))

    def test_lora_triggers_compile_for_structured_and_override_prompts(self):
        for override in (False, True):
            data = {"shots": [shot(1, 0, 5, "A landscape.", loraTriggers="my_trigger, cinematic_detail",
                    promptOverrideEnabled=override, promptOverride="An ocean landscape.")]}
            result = director.compile_director("", 5, data)
            self.assertIn("LoRA trigger cues (not spoken): my_trigger, cinematic_detail", result[0])
            self.assertEqual(result[0].count("my_trigger"), 1)
            self.assertEqual(json.loads(result[1])["shots"][0]["loraTriggers"], "my_trigger, cinematic_detail")
        result = director.compile_director("", 5, {"shots": [shot(1, 0, 5, "A landscape.")]})
        self.assertNotIn("LoRA trigger cues", result[0])
    def test_segments_extend_to_shot_boundary_and_reset_times(self):
        data = {"references": [image_ref(1, "Alice"), image_ref(2, "Bob")], "shots": [
            shot(1, 0, 8, "@Alice walks."), shot(2, 8, 16, "@Alice sits."),
            shot(3, 16, 24, "@Bob waves.", narration="Hello.", narrator="Narrator", narrationStart=17, narrationEnd=20)]}
        parts = director.plan_director_segments("", 24, data)
        self.assertEqual([part["duration"] for part in parts], [16, 8])
        last = parts[1]["director_data"]["shots"][0]
        self.assertEqual((last["start"], last["end"]), (0, 8))
        self.assertEqual((last["narrationStart"], last["narrationEnd"]), (1, 4))
        self.assertEqual(data["shots"][2]["start"], 16)
        compiled = json.loads(director.compile_director("", 8, parts[1]["director_data"])[1])
        self.assertEqual([ref["name"] for ref in compiled["references"]], ["Bob"])
        self.assertIn("[Shot 1]", parts[1]["compiled_prompt"])
        self.assertNotIn("[Shot 3]", parts[1]["compiled_prompt"])

    def test_selected_shots_queue_individually_in_timeline_order(self):
        data = {"references": [image_ref(1, "Alice"), image_ref(2, "Bob")], "shots": [
            shot(1, 0, 3, "@Alice walks."), shot(2, 3, 6, "@Bob sits."),
            shot(3, 6, 10, "@Alice waves.", narration="Hello", narrationStart=7, narrationEnd=9)]}
        parts = director.plan_director_segments("", 10, data, ["shot_3", "shot_1"])
        self.assertEqual([part["duration"] for part in parts], [3, 4])
        self.assertEqual(parts[1]["director_data"]["shots"][0]["narrationStart"], 1)
        for part in parts:
            self.assertNotIn("Bob", part["compiled_prompt"])
        for ids in ([], ["missing"]):
            with self.assertRaises(ValueError):
                director.plan_director_segments("", 10, data, ids)

    def test_segments_never_split_a_shot_or_exceed_safety_limit(self):
        def split(lengths):
            cursor = 0
            shots = []
            for i, length in enumerate(lengths, 1):
                shots.append(shot(i, cursor, cursor + length, "A landscape."))
                cursor += length
            return director.plan_director_segments("", cursor, {"shots": shots})
        for lengths, expected in [([10, 10], [10, 10]), ([10, 8, 5], [18, 5]), ([5, 5, 5, 5], [15, 5]), ([18], [18])]:
            parts = split(lengths)
            self.assertEqual([part["duration"] for part in parts], expected)
            self.assertTrue(all(part["length"] / 24 <= 18 for part in parts))
        with self.assertRaisesRegex(ValueError, "exceeds 18"):
            split([19])

    def test_project_versions_archive_entire_library_and_keep_prompt_history(self):
        with tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).parent) as temporary:
            root = pathlib.Path(temporary)
            inputs = root / "input"
            inputs.mkdir()
            (inputs / "Alice.png").write_bytes(b"test image content")
            (inputs / "Unused.png").write_bytes(b"unused library image")
            with patch.object(director.folder_paths, "get_input_directory", return_value=str(inputs)), \
                 patch.object(director.folder_paths, "get_user_directory", return_value=str(root / "user")):
                payload = {"name": "Project A", "duration": 5, "base_prompt": "", "director_data": {
                    "references": [image_ref(1, "Alice"), image_ref(2, "Unused")],
                    "shots": [shot(1, 0, 5, "@Alice walks.")]}}
                first = director._save_project(payload)
                self.assertEqual(first["revision"], "00000001")
                self.assertEqual(len(first["director_data"]["references"]), 2)
                self.assertNotIn("@Unused", first["compiled_prompt"])
                archived = first["director_data"]["references"][0]["sourcePath"]
                self.assertEqual((inputs / archived).read_bytes(), b"test image content")
                (inputs / "Alice.png").unlink()
                payload.update(id=first["id"], revision=first["revision"], director_data=first["director_data"])
                payload["director_data"]["shots"][0]["action"] = "@Alice sits."
                second = director._save_project(payload)
                self.assertEqual(second["revision"], "00000002")
                self.assertEqual(second["missing_media"], [])
                self.assertIn("walks", director._read_project(first["id"], "00000001")["compiled_prompt"])
                self.assertIn("sits", director._read_project(first["id"])["compiled_prompt"])
                with self.assertRaisesRegex(ValueError, "another editor"):
                    director._save_project(payload)
                self.assertEqual(len(director._project_request({"action": "list"})), 1)
                self.assertEqual(len(director._project_request({"action": "history", "id": first["id"]})), 2)

    def test_project_rejects_path_escape_and_records_missing_assets(self):
        with tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).parent) as temporary:
            with patch.object(director.folder_paths, "get_input_directory", return_value=temporary), \
                 patch.object(director.folder_paths, "get_user_directory", return_value=temporary):
                with self.assertRaises(ValueError):
                    director._read_project("../outside")
                payload = {"name": "Draft", "director_data": {"references": [image_ref(1, "Missing")], "shots": []}}
                result = director._save_project(payload)
                self.assertEqual(result["missing_media"], ["Missing.png"])
                payload["director_data"]["references"][0]["sourcePath"] = "../outside.png"
                with self.assertRaises(ValueError):
                    director._save_project(payload)

    def test_legacy_performance_defaults_do_not_request_speech(self):
        legacy = {
            "scene": "A clean performance space with an unobstructed view of the speaker's face.",
            "audioRules": "Generate clean dialogue with precise natural lip sync and subtle room tone. No narrator or overlapping speech.",
        }
        for custom in (False, True):
            data = {"global": legacy, "shots": [shot(1, 0, 8, "A girl reads silently.",
                    music="Instrumental saxophone.", directionMode="custom" if custom else "inherit",
                    directionOverrides=legacy if custom else {})]}
            result = director.compile_director("", 8, data)
            self.assertNotIn("Generate clean dialogue", result[0])
            self.assertNotIn("speaker's face", result[0])
            self.assertIn("Speech is forbidden throughout this shot", result[0])
            self.assertIn("instructions, never spoken words", result[0])
            self.assertIn("Instrumental saxophone", result[0])
            data["shots"][0]["dialogue"] = "Hello."
            result = director.compile_director("", 8, data)
            self.assertIn("<d>[Chinese] Hello.</d>", result[0])
            self.assertNotIn("Speech is forbidden throughout this shot", result[0])

    def test_frame_and_scene_images_precede_identity_and_load_in_tag_order(self):
        refs = [image_ref(1, "Alice"), image_ref(2, "Unused", frameRole="storyboard"),
                image_ref(3, "Room", purpose="scene"), image_ref(4, "Board", frameRole="storyboard"),
                image_ref(5, "Bob"), image_ref(6, "Street", purpose="scene")]
        result = director.compile_director("", 8, {"references": refs, "shots": [
            shot(1, 0, 8, "@Bob and @Alice in @Street and @Room, following @Board.")]})
        used = json.loads(result[1])["references"]
        self.assertEqual([ref["name"] for ref in used], ["Board", "Room", "Street", "Alice", "Bob"])
        self.assertEqual([ref["tag"] for ref in used], [f"<Picture {i}>" for i in range(1, 6)])
        with patch.object(director, "_load_image", side_effect=lambda path: path):
            images, _, _, _ = director._load_director_media(used)
        self.assertEqual(list(images), [f"ref_image_{i}" for i in range(5)])
        self.assertEqual(list(images.values()), ["Board.png", "Room.png", "Street.png", "Alice.png", "Bob.png"])
        self.assertIn("<Picture 4>", result[0])
        self.assertNotIn("@Alice", result[0])

    def edit_plan(self, **edit):
        source = image_ref(1, "Source", type="video", sourcePath="source.mp4", sourceDuration=12,
                           trimStart=2, trimEnd=9, mediaMode="video_audio")
        return {
            "settings": {"uiMode": "edit"},
            "references": [source, image_ref(2, "Alice"), image_ref(3, "Bob")],
            "global": {"scene": "OLD SCENE", "audioRules": "OLD AUDIO"},
            "shots": [shot(1, 0, 5, "OLD ACTION", camera="OLD CAMERA")],
            "edit": {"sourceRefId": "ref_1", "replacements": [
                {"refId": "ref_2", "target": "woman in black on the right", "scope": "hair and clothing", "characterSheet": True},
                {"refId": "ref_3", "target": "man in blue on the left", "scope": "face"},
            ], **edit},
        }

    def test_edit_mappings_replace_hidden_shot_controls(self):
        result = director.compile_director("OLD BASE", 5, self.edit_plan())
        for text in ("woman in black on the right", "man in blue on the left", "hair and clothing", "multi-view character sheet"):
            self.assertIn(text, result[0])
        for text in ("OLD BASE", "OLD ACTION", "OLD CAMERA", "OLD SCENE", "OLD AUDIO", "@Alice", "@Source"):
            self.assertNotIn(text, result[0])
        timeline = json.loads(result[1])
        self.assertEqual(timeline["duration"], 7)
        self.assertEqual(timeline["shots"], [])
        self.assertEqual(len(timeline["edit"]["replacements"]), 2)
        self.assertEqual(timeline["edit"]["targetFrameCount"], 168)
        self.assertEqual(result[4], 175)
        self.assertEqual(timeline["edit"]["paddingFrames"], 7)
        self.assertIn("does not copy the original audio", result[3])

    def test_edit_manual_sound_and_manual_duration(self):
        result = director.compile_director("", 5, self.edit_plan(
            followSource=False, dialogueMode="manual", dialogue="Say hello.",
            ambienceMode="manual", ambience="Wind in trees.", sfxMode="manual", sfx="",
            musicMode="manual", music="Quiet piano."))
        self.assertEqual(json.loads(result[1])["duration"], 5)
        self.assertIn("Wind in trees.", result[0])
        self.assertIn("No physical sound effects.", result[0])
        self.assertIn("non_diegetic_music:\nQuiet piano.", result[0])
        self.assertNotIn("does not copy the original audio", result[3])

    def test_edit_requires_selected_source_and_known_source_duration(self):
        with self.assertRaisesRegex(ValueError, "source video"):
            director.compile_director("", 5, self.edit_plan(sourceRefId="missing"))
        data = self.edit_plan()
        data["references"][0].update(sourceDuration=0, trimEnd=None)
        with self.assertRaisesRegex(ValueError, "crop duration"):
            director.compile_director("", 5, data)

    def test_edit_incomplete_mapping_does_not_load_unused_image(self):
        data = self.edit_plan()
        data["edit"]["replacements"][1]["target"] = ""
        result = director.compile_director("", 5, data)
        self.assertEqual([ref["name"] for ref in json.loads(result[1])["references"]], ["Source", "Alice"])
        self.assertIn("incomplete replacement", result[3])

    def test_edit_reference_pads_tail_before_native_h3_truncation(self):
        native = ModuleType("comfy_extras.nodes_minimax_h3")
        execute = Mock(return_value=SimpleNamespace(result=("positive", "latent")))
        native.MiniMaxH3ReferenceToVideo = SimpleNamespace(execute=execute)
        frames = director.torch.arange(168.0).reshape(168, 1, 1, 1)
        media = ({}, {"ref_video_0": frames}, {}, {})
        with patch.dict(sys.modules, {native.__name__: native}), patch.object(director, "_load_director_media", return_value=media):
            result = director.LHMiniMaxH3DirectorTimeline().compile(
                5, "", self.edit_plan(), clip=object(), vae=object(), audio_vae=object())
        padded = execute.call_args.kwargs["ref_videos"]["ref_video_0"]
        self.assertEqual(padded.shape[0], result[4])
        self.assertTrue(director.torch.equal(padded[:168], frames))
        self.assertTrue((padded[168:] == 167).all())

    def test_camera_details_compile_and_select_references(self):
        result = self.compile(5, [image_ref(1, "A"), image_ref(2, "Unused")], [
            shot(1, 0, 5, "Waits.", focusTarget="@A", cameraTarget="@A",
                 shotRelation="two-shot", focusMode="continuous focus tracking",
                 cameraSpeed="slow camera movement", transitionOut="fade out")])
        self.assertEqual(len(json.loads(result[1])["references"]), 1)
        for text in ("Focus on", "The camera follows", "two-shot", "slow camera movement", "At the end of this shot: fade out"):
            self.assertIn(text, result[0])
        self.assertNotIn("@A", result[0])

    def test_camera_auto_ignores_detail_reference(self):
        result = self.compile(5, [image_ref(1, "A")], [
            shot(1, 0, 5, "An empty room.", cameraAuto=True, focusTarget="@A",
                 cameraSpeed="fast camera movement", transitionAuto=True, transitionOut="fade out")])
        self.assertEqual(json.loads(result[1])["references"], [])
        self.assertNotIn("fast camera movement", result[0])
        self.assertNotIn("At the end of this shot: fade out", result[0])

    def test_override_ignores_new_controls(self):
        result = self.compile(5, [image_ref(1, "A")], [
            shot(1, 0, 5, "", focusTarget="@A", transitionOut="fade out",
                 promptOverrideEnabled=True, promptOverride="A river flows.")])
        self.assertEqual(json.loads(result[1])["references"], [])
        self.assertNotIn("At the end of this shot", result[0])

    def test_t8_bridge_uses_director_media_at_each_resolution(self):
        native = Mock()
        native.execute.return_value = SimpleNamespace(result=("positive", "latent", None, "", "", ""))
        registry = ModuleType("nodes")
        registry.NODE_CLASS_MAPPINGS = {"MiniMaxH3AudioConditioningT8": native}
        compiled = self.compile(10, [image_ref(1, "A"), image_ref(2, "Unused")], [shot(1, 0, 10, "@A waits.")])
        media = ({"ref_image_0": object()}, {}, {}, {})
        with patch.dict(sys.modules, {"nodes": registry}), patch.object(director, "_load_director_media", return_value=media) as loader:
            bridge = director.LHMiniMaxH3DirectorT8Conditioning()
            for width, height in ((1280, 736), (1920, 1088)):
                output = bridge.encode("clip", "video_vae", "audio_vae", compiled[0], compiled[1], width, height)
                self.assertEqual(output, ("positive", "latent"))
                values = native.execute.call_args.kwargs
                self.assertEqual((values["width"], values["height"]), (width, height))
                self.assertEqual(values["length"], compiled[4])
                self.assertIs(values["ref_images"], media[0])
                self.assertEqual([ref["name"] for ref in loader.call_args.args[0]], ["A"])
                self.assertEqual(values["audio_mode"], "native")

    def test_chinese_text_next_to_alias(self):
        result = self.compile(5, [image_ref(1, "Alice")], [shot(1, 0, 5, "@Alice走进房间。")])
        self.assertEqual(len(json.loads(result[1])["references"]), 1)
        self.assertNotIn("@Alice", result[0])

    def test_plain_dialogue_does_not_receive_speech_ban(self):
        for action in ('@A says: Hello.', '@A轻声说：“你好。”'):
            result = self.compile(5, [image_ref(1, "A")], [shot(1, 0, 5, action)])
            self.assertNotIn("Speech is forbidden", result[0])
        silent = self.compile(5, [image_ref(1, "A")], [shot(1, 0, 5, "@A walks.")])
        self.assertIn("Speech is forbidden", silent[0])

    def test_global_style_alias_is_resolved_in_final_prompt(self):
        result = self.compile(5, [image_ref(1, "A")], [shot(1, 0, 5, "@A waits.")],
                              {"visualStyle": "A portrait of @A"})
        self.assertNotIn("@A", result[0])

    def test_reordered_custom_shot_keeps_direction(self):
        result = self.compile(5, [image_ref(1, "A"), image_ref(2, "B")], [
            shot(1, 2, 5, "waits."),
            shot(2, 0, 2, "waits.", directionMode="custom", directionOverrides={"scene": "@B"}),
        ], {"scene": "@A"})
        shots = json.loads(result[1])["shots"]
        self.assertEqual(shots[0]["directionOverrides"]["scene"], "@B")
        self.assertEqual(shots[0]["activeReferenceIds"], ["ref_2"])
        self.assertEqual(shots[1]["activeReferenceIds"], ["ref_1"])

    def test_empty_music_does_not_emit_global_music(self):
        result = self.compile(5, [], [shot(1, 0, 2, "waits."),
            shot(2, 2, 5, "waits.", directionMode="custom", directionOverrides={"musicRules": "N/A"})],
            {"musicRules": "Jazz throughout."})
        self.assertNotIn("Jazz throughout", result[0])
        self.assertIn("Shot 2: no music", result[0])

    def test_packed_stereo_audio_preserves_channels_and_crop(self):
        samples = np.arange(960, dtype=np.int16).reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="stereo")
        frame.sample_rate = 48000
        frame.pts = 0
        frame.time_base = Fraction(1, 48000)
        container = Mock()
        container.streams = [SimpleNamespace(type="audio", rate=48000)]
        container.decode.return_value = [frame]
        with patch.object(av, "open", return_value=container), patch.object(director, "_resolve_input_path", return_value="test.mov"):
            result = director._load_embedded_audio("test.mov", 0.002, 0.006)
        self.assertEqual(tuple(result["waveform"].shape), (1, 2, 192))
        self.assertAlmostEqual(result["waveform"][0, 0, 0].item(), 192 / 32768)
        self.assertAlmostEqual(result["waveform"][0, 1, 0].item(), 193 / 32768)
        container.close.assert_called_once()

    def test_native_conditioning_uses_named_arguments(self):
        native = ModuleType("comfy_extras.nodes_minimax_h3")
        execute = Mock(return_value=SimpleNamespace(result=("positive", "latent")))
        native.MiniMaxH3ReferenceToVideo = SimpleNamespace(execute=execute)
        clip, vae, audio_vae = object(), object(), object()
        media = ({"ref_image_1": object()}, {}, {}, {})
        data = {"references": [image_ref(1, "A")], "shots": [shot(1, 0, 5, "@A waits.")]}
        with patch.dict(sys.modules, {native.__name__: native}), patch.object(
            director, "_load_director_media", return_value=media
        ):
            result = director.LHMiniMaxH3DirectorTimeline().compile(
                5, "", data, width=1344, height=768, ref_image_size="max",
                clip=clip, vae=vae, audio_vae=audio_vae,
            )
        execute.assert_called_once_with(
            clip=clip, vae=vae, audio_vae=audio_vae, prompt=result[0],
            width=1344, height=768, length=result[4], ref_image_size="max",
            ref_images=media[0], ref_videos=media[1],
            ref_video_audios=media[2], ref_audios=media[3],
        )
        self.assertEqual(result[-2:], ("positive", "latent"))

    def compile(self, duration, references, shots, global_data=None):
        return director.compile_director("", duration, {
            "references": references,
            "shots": shots,
            "global": global_data or {},
        })

    def test_shot_reference_scope_follows_effective_aliases(self):
        result = self.compile(10, [image_ref(1, "A"), image_ref(2, "B")], [
            shot(1, 0, 5, "@A walks alone."),
            shot(2, 5, 10, "@B walks alone.", transition="cut"),
        ])
        timeline = json.loads(result[1])
        self.assertEqual(timeline["shots"][0]["activeReferenceIds"], ["ref_1"])
        self.assertEqual(timeline["shots"][1]["activeReferenceIds"], ["ref_2"])
        self.assertIn("<Subject 1> (appears in [Shot 1])", result[0])
        self.assertIn("<Subject 2> (appears in [Shot 2])", result[0])

    def test_unmentioned_reference_is_not_sent_to_h3(self):
        result = self.compile(5, [image_ref(1, "Used"), image_ref(2, "Unused")], [
            shot(1, 0, 5, "@Used walks alone."),
        ])
        timeline = json.loads(result[1])
        self.assertEqual([ref["name"] for ref in timeline["references"]], ["Used"])
        self.assertIn("Excluded because no effective prompt field mentions their @alias: @Unused.", result[2])

    def test_deleted_shot_detaches_legacy_reference_bar(self):
        ref = image_ref(1, "A", timelinePinned=True, timelineShotId="deleted_shot")
        result = self.compile(5, [ref], [shot(1, 0, 5, "@A waits.")])
        timeline_ref = json.loads(result[1])["references"][0]
        self.assertFalse(timeline_ref["timelinePinned"])
        self.assertIn("detached from a deleted Shot", result[3])

    def test_picture_only_video_ignores_stale_external_audio(self):
        video = {
            "id": "video_1", "name": "clip", "type": "video", "subject": "actor", "purpose": "motion",
            "mode": "preserve", "fidelity": "balanced", "mediaMode": "video", "sourcePath": "clip.mp4",
            "attachedAudioPath": "old.wav", "start": 0, "end": 5, "duration": 5, "enabled": True,
        }
        result = self.compile(5, [video], [shot(1, 0, 5, "@clip moves.")])
        ref = json.loads(result[1])["references"][0]
        self.assertNotIn("audioTag", ref)
        self.assertNotIn("ref_video_audio_", result[2])

    def test_transitions_use_natural_cut_without_scenetrans(self):
        result = self.compile(10, [image_ref(1, "A")], [
            shot(1, 0, 5, "@A waits.", transition="cut"),
            shot(2, 5, 10, "@A leaves.", transition="cut"),
        ])
        self.assertNotIn("<scenetrans>", result[0])
        self.assertNotIn("Transition: cut", result[0])
        self.assertIn("[Shot 2] At 00:05.000, the shot cuts to Shot 2", result[0])

    def test_duration_input_is_authoritative(self):
        result = self.compile(5, [image_ref(1, "A")], [shot(1, 0, 10, "@A waits.")])
        timeline = json.loads(result[1])
        self.assertEqual(timeline["duration"], 5)
        self.assertEqual(timeline["shots"][0]["end"], 5)

    def test_duplicate_explicit_speaker_ids_are_reassigned(self):
        result = self.compile(5, [image_ref(1, "A"), image_ref(2, "B")], [
            shot(1, 0, 5, "@A (S1) says, <d>[English] A.</d> @B (S1) says, <d>[English] B.</d>"),
        ])
        self.assertIn("<Subject 1> (S1)", result[0])
        self.assertIn("<Subject 2> (S2)", result[0])
        self.assertIn("assigned to multiple subjects", result[3])

    def test_image_replacement_is_not_mislabeled_video_editing(self):
        ref = image_ref(1, "Wardrobe", purpose="wardrobe", mode="replace")
        result = self.compile(5, [ref], [shot(1, 0, 5, "@Wardrobe appears.")])
        summary = result[0].split("summary:\n", 1)[1].split("\n\nretention_analysis:", 1)[0]
        self.assertNotIn("video editing", summary)


if __name__ == "__main__":
    unittest.main()
