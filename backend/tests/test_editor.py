import asyncio
import json
import random
import unittest
from base64 import b64encode
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageCms, ImageDraw
from starlette.datastructures import Headers

from chatbox.codex import CodexClient
from chatbox.editor import (
    BoundaryAdjustment, CanvasExpansion, ImageRequest, adjust_composite_boundary, composite_expansion,
    composite_region, describe_image_result,
    editor_max_retries, prepare_editor_guide, read_boundary_script, read_expansion, read_region_mask,
    region_detail_boxes, save_expansion_guide, save_original_detail_crops,
)
from chatbox.files import RuntimeFiles, encode_compact, raster_signature
from chatbox.main import collect_attachments, compact_response, create_turn, detail_content, edit_preview, retry_edit
from chatbox.service import ChatService, CodexTurn, Run
from chatbox.store import Store


def encode(image, format_name="PNG", **options):
    file = BytesIO()
    image.save(file, format=format_name, **options)
    file.seek(0)
    return file


class EditorRegionTest(unittest.TestCase):
    def test_full_resolution_mask_and_guide_preserve_small_selected_detail(self):
        source = Image.new("RGB", (1500, 1400), (20, 50, 90))
        raw = encode(source)
        mask = Image.new("RGBA", source.size)
        mask.putpixel((1492, 1388), (255, 40, 118, 255))
        selection = read_region_mask(encode(mask).getvalue(), raw)
        self.assertEqual(selection.size, source.size)
        self.assertEqual(selection.getbbox(), (1492, 1388, 1493, 1389))
        guide = prepare_editor_guide(raw, selection, None)
        with Image.open(BytesIO(guide.png)) as image:
            self.assertEqual(image.size, source.size)
            self.assertEqual(image.getpixel((100, 100)), source.getpixel((100, 100)))
            self.assertNotEqual(image.getpixel((1492, 1388)), source.getpixel((1492, 1388)))

    def test_detail_crops_track_disconnected_masks_in_original_coordinates(self):
        selection = Image.new("L", (400, 300))
        selection.paste(255, (2, 5, 15, 25))
        selection.paste(255, (350, 250, 390, 285))
        regions = region_detail_boxes(selection, (1600, 1200))
        self.assertEqual({region.component for region in regions}, {0, 1})
        self.assertTrue(any(region.bounds[0] == 0 for region in regions))
        with TemporaryDirectory() as directory:
            candidate = Path(directory) / "candidate.png"
            Image.new("RGB", (1600, 1200), "white").save(candidate)
            crops = save_original_detail_crops(candidate, selection, None)
            geometry = json.loads((Path(directory) / "candidate-detail-map.json").read_text(encoding="utf-8"))
            self.assertEqual(geometry["mask_to_canvas_scale"], [4, 4])
            records = geometry["crops"]
            self.assertEqual(len(crops), len(records))
            self.assertEqual({record["component"] for record in records}, {0, 1})
            for path, record in zip(crops, records, strict=True):
                with Image.open(path) as image:
                    self.assertEqual(list(image.size), record["crop_size"])
                    self.assertEqual(record["source_size"], [1600, 1200])
                    self.assertEqual(image.size, (record["source_box"][2] - record["source_box"][0],
                                                  record["source_box"][3] - record["source_box"][1]))

    def test_composite_preserves_decoded_pixels_outside_selection(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        base = Image.new("RGBA", (40, 30), (38, 62, 79, 110))
        overlay = Image.new("RGBA", base.size)
        overlay.paste((255, 40, 118, 255), (12, 8, 28, 22))
        source_data = encode(base, icc_profile=profile).getvalue()
        mask = read_region_mask(encode(overlay).getvalue(), BytesIO(source_data))
        candidate = encode(Image.new("RGB", (80, 60), "green")).getvalue()
        with TemporaryDirectory() as directory:
            source = Path(directory) / "source.png"
            source.write_bytes(source_data)
            result = composite_region(source, candidate, mask)
            self.assertEqual(source.read_bytes(), source_data)
        with Image.open(BytesIO(result)) as published:
            self.assertEqual(published.size, base.size)
            self.assertEqual(published.info["icc_profile"], profile)
            self.assertAlmostEqual(published.getpixel((20, 15))[1], 128, delta=2)
            self.assertEqual(published.getpixel((20, 15))[3], 255)
            self.assertNotEqual(published.getpixel((12, 8)), published.getpixel((20, 15)))
            for y in range(base.height):
                for x in range(base.width):
                    if not mask.getpixel((x, y)):
                        self.assertEqual(published.getpixel((x, y)), base.getpixel((x, y)))

    def test_mask_uses_display_orientation_and_rejects_empty_or_misaligned_masks(self):
        exif = Image.Exif()
        exif[274] = 6
        raw = encode(Image.new("RGB", (1500, 900)), exif=exif)
        for size, alpha, message in [
            ((1280, 768), 255, "không khớp"),
            ((768, 1280), 0, "Hãy tô"),
        ]:
            with self.subTest(size=size, alpha=alpha), self.assertRaisesRegex(ValueError, message):
                read_region_mask(encode(Image.new("RGBA", size, (255, 40, 118, alpha))).getvalue(), raw)
        mask = encode(Image.new("RGBA", (768, 1280), (255, 40, 118, 255))).getvalue()
        self.assertEqual(read_region_mask(mask, raw).size, (768, 1280))

    def test_corrects_consistent_color_shift_around_the_selection(self):
        background = (45, 62, 89)
        base = Image.new("RGB", (80, 80), background)
        candidate = Image.new("RGB", base.size, (38, 52, 77))
        candidate.paste((29, 130, 55), (32, 32, 48, 48))
        selection = Image.new("L", base.size)
        selection.paste(255, (24, 24, 56, 56))
        with TemporaryDirectory() as directory:
            source = Path(directory) / "source.png"
            base.save(source)
            result = composite_region(source, encode(candidate).getvalue(), selection)
        with Image.open(BytesIO(result)) as edited:
            self.assertEqual(edited.getpixel((24, 24)), (*background, 255))
            self.assertEqual(edited.getpixel((28, 28)), (*background, 255))
            self.assertEqual(edited.getpixel((40, 40)), (36, 140, 67, 255))


class CanvasExpansionTest(unittest.TestCase):
    def test_cmyk_jpeg_accepts_region_and_expansion(self):
        raw = encode(Image.new("CMYK", (80, 60), (20, 40, 60, 0)), "JPEG")
        expansion = read_expansion("[10,0,0,10]", raw)
        mask = Image.new("RGBA", (80, 60))
        mask.paste((255, 40, 118, 255), (10, 10, 30, 30))
        selected = read_region_mask(encode(mask).getvalue(), raw)
        self.assertIsNotNone(prepare_editor_guide(raw, selected, None))
        self.assertEqual(prepare_editor_guide(raw, None, expansion).expansion_size, (90, 70))

    def test_pixel_script_only_accepts_fixed_operations_and_literal_coordinates(self):
        edits = read_boundary_script("tone(0, 5, 80, 90)\nextend_top(0, 0, 1000, 200)")
        self.assertEqual(edits[1], BoundaryAdjustment("extend_top", (0, 0, 1000, 200)))
        for invalid in ("import os", "tone(*[0, 5, 80, 90])", "a = 2", "tone(0, 5 + 2, 80, 90)", "run(0,0,1,1)"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                read_boundary_script(invalid)

    def test_tone_adjustment_changes_only_the_generated_side_of_expansion(self):
        base = Image.new("RGB", (160, 120), (80, 100, 120))
        expansion = CanvasExpansion(40, 0, 0, 0)
        canvas = Image.new("RGBA", (200, 120), (92, 112, 132, 255))
        box = expansion.protected_box(base.size)
        canvas.paste(base.crop((box[0] - 40, 0, base.width, base.height)), box)
        adjustments = (BoundaryAdjustment("tone", (70, 200, 240, 800)),)
        with TemporaryDirectory() as directory:
            source = Path(directory) / "original.png"
            base.save(source)
            original_composite = encode(canvas).getvalue()
            result = adjust_composite_boundary(source, original_composite, adjustments, None, expansion)
            no_change = adjust_composite_boundary(
                source, original_composite, (BoundaryAdjustment("tone", (500, 0, 1000, 1000)),), None, expansion,
            )
        self.assertIsNotNone(result)
        self.assertIsNone(no_change)
        with Image.open(BytesIO(result)) as repaired:
            self.assertLess(repaired.getpixel((38, 60))[0], canvas.getpixel((38, 60))[0])
            self.assertEqual(repaired.crop((40, 0, 200, 120)).tobytes(), canvas.crop((40, 0, 200, 120)).tobytes())
            self.assertEqual(repaired.getpixel((38, 5)), canvas.getpixel((38, 5)))

    def test_overscan_guide_keeps_final_frame_and_crops_reserve_when_alignment_has_low_detail(self):
        base = Image.new("RGB", (80, 40), "red")
        expansion = CanvasExpansion(0, 0, 20, 60)
        guide = prepare_editor_guide(encode(base), None, expansion)
        self.assertEqual(guide.expansion_size, (100, 100))
        self.assertEqual(guide.reserve, (5, 5))
        with Image.open(BytesIO(guide.png)) as generated_guide:
            self.assertEqual(generated_guide.size, (110, 110))
            self.assertEqual(generated_guide.getpixel((7, 5)), (64, 234, 255, 255))
        candidate = Image.new("RGB", (110, 110), "blue")
        candidate.paste("red", (0, 0, 110, 45))
        candidate.paste("yellow", (0, 0, 110, 5))
        with TemporaryDirectory() as directory:
            source = Path(directory) / "base.png"
            base.save(source)
            result = composite_expansion(source, encode(candidate).getvalue(), expansion, reserve=guide.reserve)
        with Image.open(BytesIO(result)) as merged:
            self.assertEqual(merged.size, guide.expansion_size)
            self.assertEqual(merged.getpixel((95, 0)), (255, 0, 0, 255))
            self.assertEqual(merged.getpixel((99, 99)), (0, 0, 255, 255))

    def test_restores_protected_rgba_pixels_at_an_asymmetric_offset(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        base = Image.new("RGBA", (60, 40), (71, 90, 103, 255))
        base.paste((67, 44, 92, 0), (4, 6, 18, 22))
        original = encode(base, icc_profile=profile).getvalue()
        expansion = read_expansion("[10,5,20,15]", BytesIO(original))
        self.assertEqual(expansion, CanvasExpansion(10, 5, 20, 15))
        self.assertEqual(expansion.size(base.size), (90, 60))
        candidate = encode(Image.new("RGB", (180, 120), "orange")).getvalue()
        with TemporaryDirectory() as directory:
            source = Path(directory) / "original.png"
            guide = Path(directory) / "guide.png"
            source.write_bytes(original)
            self.assertEqual(save_expansion_guide(source, expansion, guide), (90, 60))
            with Image.open(guide) as image:
                self.assertEqual(image.getpixel((0, 0)), (255, 40, 118, 255))
            result = composite_expansion(source, candidate, expansion)
            with self.assertRaisesRegex(ValueError, "Chưa căn được phần chồng lấn"):
                composite_expansion(source, encode(Image.new("RGB", (80, 80))).getvalue(), expansion)
        with Image.open(BytesIO(result)) as image:
            self.assertEqual(image.size, (90, 60))
            self.assertEqual(image.info["icc_profile"], profile)
            self.assertEqual(image.crop((12, 7, 68, 43)).tobytes(), base.crop((2, 2, 58, 38)).tobytes())
            self.assertEqual(image.getpixel((10, 20)), (255, 165, 0, 255))
            self.assertEqual(image.getpixel((89, 59)), (255, 165, 0, 255))

    def test_rejects_empty_negative_and_excessive_margins(self):
        stream = encode(Image.new("RGB", (80, 60)))
        for value in ("[0,0,0,0]", "[-1,0,0,0]", "[true,1,0,0]", "[1,0,0]", "[10000,9000,0,0]", "[1000,0,0,0]"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                read_expansion(value, stream)

    def test_registers_a_shifted_source_in_a_candidate_with_different_aspect_ratio(self):
        base = Image.new("RGB", (320, 240), "#45678c")
        draw = ImageDraw.Draw(base)
        randomizer = random.Random(13)
        for _ in range(90):
            x, y = randomizer.randrange(290), randomizer.randrange(210)
            radius = randomizer.randrange(3, 22)
            color = tuple(randomizer.randrange(256) for _ in range(3))
            draw.ellipse((x, y, x + radius, y + radius), fill=color)
        expansion = CanvasExpansion(40, 40, 40, 40)
        candidate = Image.new("RGB", (480, 350), "#315920")
        candidate.paste(base, (65, 55))
        with TemporaryDirectory() as directory:
            source = Path(directory) / "original.png"
            base.save(source)
            result = composite_expansion(source, encode(candidate).getvalue(), expansion)
            slight_gap = candidate.crop((27, 0, 480, 350))
            filled = composite_expansion(source, encode(slight_gap).getvalue(), expansion)
            with self.assertRaisesRegex(ValueError, "chưa phủ đủ"):
                cropped = candidate.crop((36, 0, 480, 350))
                composite_expansion(source, encode(cropped).getvalue(), expansion)
            partial = composite_expansion(source, encode(cropped).getvalue(), expansion, preview=True)
        for result_bytes in (result, filled):
            with Image.open(BytesIO(result_bytes)) as image:
                self.assertEqual(image.size, (400, 320))
                self.assertEqual(image.crop((50, 50, 350, 270)).tobytes(),
                                 base.convert("RGBA").crop((10, 10, 310, 230)).tobytes())
                self.assertEqual(image.getpixel((0, 0)), (49, 89, 32, 255))
        with Image.open(BytesIO(partial)) as image:
            self.assertEqual(image.size, (400, 320))
            self.assertEqual(image.getpixel((0, 0))[3], 0)
            self.assertEqual(image.getpixel((30, 20)), (49, 89, 32, 255))
            self.assertEqual(image.crop((50, 50, 350, 270)).tobytes(),
                             base.convert("RGBA").crop((10, 10, 310, 230)).tobytes())

    def test_only_the_strip_on_the_extended_side_can_change_even_with_legacy_flag_off(self):
        base = Image.new("RGB", (100, 100), "red")
        expansion = read_expansion('{"margins":[0,0,0,40],"blend_edge":false}', encode(base))
        candidate = encode(Image.new("RGB", (100, 140), "blue")).getvalue()
        with TemporaryDirectory() as directory:
            source = Path(directory) / "original.png"
            base.save(source)
            result = composite_expansion(source, candidate, expansion)
        with Image.open(BytesIO(result)) as image:
            protected = (0, 0, 100, 96)
            self.assertEqual(image.crop(protected).tobytes(), base.convert("RGBA").crop(protected).tobytes())
            self.assertEqual(image.getpixel((50, 99)), (0, 0, 255, 255))
            self.assertNotEqual(image.getpixel((50, 96)), image.getpixel((50, 99)))

    def test_accepts_a_nearby_ratio_with_matching_low_detail_overlap(self):
        base = Image.new("RGB", (100, 100), "red")
        expansion = CanvasExpansion(0, 0, 0, 40)
        with TemporaryDirectory() as directory:
            source = Path(directory) / "original.png"
            base.save(source)
            candidate = encode(Image.new("RGB", (106, 140), "red")).getvalue()
            with Image.open(BytesIO(composite_expansion(source, candidate, expansion))) as image:
                self.assertEqual(image.size, (100, 140))
            too_wide = encode(Image.new("RGB", (109, 140), "red")).getvalue()
            with self.assertRaisesRegex(ValueError, "Chưa căn được phần chồng lấn"):
                composite_expansion(source, too_wide, expansion)


class ImageResultTest(unittest.TestCase):
    def test_reports_size_mismatch_as_a_note(self):
        native = encode(Image.new("RGB", (941, 1672))).getvalue()
        suffix, note = describe_image_result(native, (1080, 1920))
        self.assertEqual(suffix, ".png")
        self.assertIn("941 × 1672", note)
        self.assertIn("1080 × 1920", note)

    def test_flags_an_unknown_format(self):
        suffix, note = describe_image_result(b"unknown", None)
        self.assertEqual(suffix, ".bin")
        self.assertIn("Chưa nhận diện", note)

    def test_no_note_when_size_matches(self):
        native = encode(Image.new("RGB", (14, 11))).getvalue()
        self.assertEqual(describe_image_result(native, (14, 11)), (".png", None))


class EditorConfigTest(unittest.TestCase):
    def test_retry_budget_is_configurable_and_capped(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(editor_max_retries(), 1)
        with patch.dict("os.environ", {"CHATBOX_EDITOR_MAX_RETRIES": "0"}):
            self.assertEqual(editor_max_retries(), 0)
        for legacy_value in ("2", "3"):
            with patch.dict("os.environ", {"CHATBOX_EDITOR_MAX_RETRIES": legacy_value}):
                self.assertEqual(editor_max_retries(), 1)
        with patch.dict("os.environ", {"CHATBOX_EDITOR_MAX_RETRIES": "4"}):
            with self.assertRaises(ValueError):
                editor_max_retries()


class CodexThreadTest(unittest.IsolatedAsyncioTestCase):
    async def test_injects_instructions_only_in_thread_open_rpc(self):
        client = CodexClient(Path("."), Mock())
        client.request = AsyncMock(return_value={"thread": {"id": "editor-thread"}})
        await client.open_thread(None, Path("."), developer_instructions="Raw image rules")
        client.request.assert_awaited_once_with("thread/start", {
            "cwd": ".", "approvalPolicy": "never", "developerInstructions": "Raw image rules",
        })
        client.loaded.clear()
        await client.open_thread("editor-thread", Path("."), developer_instructions="Raw image rules")
        self.assertEqual(client.request.await_args.args[0], "thread/resume")
        self.assertEqual(client.request.await_args.args[1]["developerInstructions"], "Raw image rules")


class EditorTurnTest(unittest.IsolatedAsyncioTestCase):
    async def test_missing_image_request_still_checks_inputs_and_reviews_composite(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, guide = root / "source.png", root / "guide.png"
            Image.new("RGB", (64, 64), "red").save(source)
            expansion = CanvasExpansion(8, 0, 24, 0)
            size = save_expansion_guide(source, expansion, guide)
            generated = encode(Image.new("RGB", (192, 128), "blue")).getvalue()
            files = Mock()
            files.publish.side_effect = lambda path, handle: {"path": path, "content": handle.read()}
            service = ChatService(Mock(), root, root, files)
            run = Run("local-session", "local-turn", Mock(), thread_id="test-thread")
            observed = [{"path": str(source)}, {"path": str(guide)}]

            async def codex_turn(run, params, *, editor_phase):
                if editor_phase == "generate":
                    return CodexTurn("completed", None, "", {"generation": {
                        "status": "completed", "result": b64encode(generated).decode(), "inputImages": observed,
                    }})
                self.assertIn("prompt was not recorded", params["input"][0]["text"])
                return CodexTurn("completed", None, '{"approved":true,"reason":"","repair_prompt":"","script":""}', {})

            with patch.object(service, "_codex_turn", side_effect=codex_turn) as turns:
                status, error, result = await service._run_editor(
                    run, {"input": []}, root, {"image-1": ("input/local-session/source.png", source)},
                    "image-1", "Expand", None, guide, expansion=expansion, expansion_size=size,
                )
                self.assertEqual((status, error), ("completed", None))
                self.assertEqual(turns.await_count, 2)
                self.assertIsNone(result["image_prompt"])
                observed.reverse()
                rejected, _, _ = await service._run_editor(
                    run, {"input": []}, root, {"image-1": ("input/local-session/source.png", source)},
                    "image-1", "Expand", None, guide, expansion=expansion, expansion_size=size,
                )
                self.assertEqual(rejected, "failed")

    async def test_local_editor_caps_pixel_repairs_at_three_and_saves_every_failed_composite(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            size = (96, 96)
            Image.new("RGB", size, "red").save(source)
            selection = Image.new("L", size)
            selection.paste(255, (24, 24, 72, 72))
            generated = encode(Image.new("RGB", size, "blue")).getvalue()
            files = Mock()
            files.publish.side_effect = lambda path, handle: {"path": path, "content": handle.read()}
            service = ChatService(Mock(), root, root, files)
            run = Run("local-session", "local-turn", Mock(), thread_id="test-thread")
            phases = []

            async def codex_turn(run, params, *, editor_phase):
                phases.append(editor_phase)
                if editor_phase == "generate":
                    event = {"status": "completed", "result": b64encode(generated).decode(),
                             "inputImages": [{"path": str(source)}]}
                    return CodexTurn("completed", None, "", {"generation": event})
                if editor_phase == "repair":
                    number = phases.count("repair")
                    with Image.open(params["input"][1]["path"]) as image:
                        modified = image.convert("RGBA")
                    modified.putpixel((30, 30), (number * 30, 40, 50, 255))
                    modified.save(root / f"sol-repair-{number}.png")
                    return CodexTurn("completed", None, "", {})
                verdict = '{"approved":false,"reason":"Visible border","repair_prompt":"Smooth it."'
                if phases.count("repair") < 3:
                    self.assertIn("script", params["outputSchema"]["properties"])
                    verdict += ',"script":"feather(200, 200, 800, 800)"'
                else:
                    self.assertNotIn("script", params["outputSchema"]["properties"])
                return CodexTurn("completed", None, verdict + "}", {})

            with (
                patch.object(service, "_codex_turn", side_effect=codex_turn),
                patch("chatbox.service.read_image_request", return_value=ImageRequest("image-1", size, "Edit")),
            ):
                status, _, _ = await service._run_editor(
                    run, {"input": []}, root, {"image-1": ("input/local-session/source.png", source)},
                    "image-1", "Edit", selection, None,
                )
            self.assertEqual(status, "failed")
            self.assertEqual(phases, ["generate", "review", "repair", "review", "repair", "review", "repair", "review"])
            outputs = {Path(item["path"]).name: item for item in run.items.values() if item["type"] == "output"}
            self.assertEqual(set(outputs), {"anh-ghep-lan-1.png", "anh-sua-mep-lan-1.png",
                                            "anh-sua-mep-lan-2.png", "anh-sua-mep-lan-3.png"})
            with Image.open(BytesIO(outputs["anh-sua-mep-lan-3.png"]["content"])) as image:
                self.assertEqual(image.getpixel((30, 30)), (90, 40, 50, 255))

    async def test_region_boundary_adjustment_uses_one_generation_and_rechecks_changed_pixels(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, guide = root / "source.png", root / "region-guide.png"
            Image.new("RGB", (180, 160), (40, 50, 60)).save(source)
            selection = Image.new("L", (180, 160))
            selection.paste(255, (40, 40, 140, 120))
            first = Image.new("RGB", (180, 160), (40, 50, 60))
            first.paste((55, 65, 75), (40, 40, 140, 120))
            files = Mock()
            files.publish.side_effect = lambda path, handle: {"path": path, "content": handle.read()}
            service = ChatService(Mock(), root, root, files)
            service.editor_retries = 1
            run = Run("local-session", "local-turn", Mock(), thread_id="test-thread")
            seed = root / "review-0.png"

            async def codex_turn(run, params, *, editor_phase):
                if editor_phase == "repair":
                    with Image.open(seed) as image:
                        modified = image.convert("RGBA")
                    modified.putpixel((41, 75), (60, 65, 70, 255))
                    modified.save(root / "sol-repair-1.png")
                    return CodexTurn("completed", None, "", {})
                if editor_phase == "review":
                    if Path(params["input"][1]["path"]).name == "review-0.png":
                        self.assertIn("script", params["outputSchema"]["properties"])
                        verdict = ('{"approved":false,"reason":"Visible border","repair_prompt":"Soften the boundary",'
                                   '"script":"feather(190, 340, 400, 640)"}')
                    else:
                        self.assertEqual(Path(params["input"][1]["path"]).name, "review-adjusted-1.png")
                        verdict = '{"approved":true,"reason":"","repair_prompt":""}'
                    return CodexTurn("completed", None, verdict, {})
                self.assertFalse(seed.exists())
                paths = [source, guide]
                event = {"status": "completed", "result": b64encode(encode(first).getvalue()).decode(),
                         "inputImages": [{"path": str(path)} for path in paths]}
                return CodexTurn("completed", None, "", {"generation": event})

            with (
                patch.object(service, "_codex_turn", side_effect=codex_turn) as turns,
                patch("chatbox.service.read_image_request",
                      return_value=ImageRequest("image-1", first.size, "Change the selected area")),
            ):
                status, error, delivered = await service._run_editor(
                    run, {"input": []}, root, {"image-1": ("input/local-session/source.png", source)},
                    "image-1", "Change the selected area", selection, guide,
                )
            self.assertEqual((status, error), ("completed", None))
            self.assertEqual(turns.await_count, 4)
            with Image.open(seed) as previous, Image.open(BytesIO(delivered["content"])) as repaired:
                self.assertEqual(repaired.getpixel((80, 75)), previous.getpixel((80, 75)))
                self.assertEqual(repaired.getpixel((20, 75)), previous.getpixel((20, 75)))
                self.assertNotEqual(repaired.getpixel((41, 75)), previous.getpixel((41, 75)))

    async def test_outpaint_with_shallow_missing_coverage_runs_sol_then_fills_with_a_script(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, guide = root / "source.png", root / "guide.png"
            base = Image.new("RGB", (160, 120), "#224466")
            randomizer = random.Random(34)
            draw = ImageDraw.Draw(base)
            for _ in range(60):
                x, y = randomizer.randrange(140), randomizer.randrange(100)
                radius = randomizer.randrange(3, 14)
                draw.ellipse((x, y, x + radius, y + radius),
                             fill=tuple(randomizer.randrange(256) for _ in range(3)))
            base.save(source)
            expansion = CanvasExpansion(0, 40, 0, 0)
            size = save_expansion_guide(source, expansion, guide)
            complete = Image.new("RGBA", size, "#334455")
            complete.paste(base, (0, 40))
            partial = complete.crop((0, 4, *size))
            files = Mock()
            files.publish.side_effect = lambda path, handle: {"path": path, "content": handle.read()}
            service = ChatService(Mock(), root, root, files)
            service.editor_retries = 1
            run = Run("local-session", "local-turn", Mock(), thread_id="test-thread")

            async def codex_turn(run, params, *, editor_phase):
                if editor_phase == "repair":
                    with Image.open(root / "review-0.png") as image:
                        modified = image.convert("RGBA")
                    modified.paste((51, 68, 85, 255), (0, 0, 160, 5))
                    modified.save(root / "sol-repair-1.png")
                    return CodexTurn("completed", None, "", {})
                if editor_phase == "review":
                    if Path(params["input"][1]["path"]).name == "review-0.png":
                        self.assertIn("missing output coverage", params["input"][0]["text"])
                        verdict = ('{"approved":false,"reason":"Missing top edge","repair_prompt":"Extend available pixels",'
                                   '"script":"extend_top(0, 0, 1000, 120)"}')
                    else:
                        verdict = '{"approved":true,"reason":"","repair_prompt":"","script":""}'
                    return CodexTurn("completed", None, verdict, {})
                self.assertEqual(editor_phase, "generate")
                paths = [source, guide]
                event = {"status": "completed", "result": b64encode(encode(partial).getvalue()).decode(),
                         "inputImages": [{"path": str(path)} for path in paths]}
                return CodexTurn("completed", None, "", {"generation": event})

            with (
                patch.object(service, "_codex_turn", side_effect=codex_turn) as turns,
                patch("chatbox.service.read_image_request", return_value=ImageRequest("image-1", size, "Expand")),
            ):
                status, error, delivered = await service._run_editor(
                    run, {"input": []}, root, {"image-1": ("input/local-session/source.png", source)},
                    "image-1", "Expand", None, guide, expansion=expansion, expansion_size=size,
                )
            self.assertEqual((status, error), ("completed", None))
            self.assertEqual(turns.await_count, 4)
            self.assertEqual(len([item for item in run.items.values() if item["type"] == "output"]), 2)
            with Image.open(BytesIO(delivered["content"])) as image:
                self.assertEqual(image.getpixel((30, 0)), (51, 68, 85, 255))
                self.assertEqual(image.crop((0, 60, 160, 160)).tobytes(),
                                 base.convert("RGBA").crop((0, 20, 160, 120)).tobytes())

    async def test_multi_image_requires_all_raw_references_and_gives_them_to_review(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            refs = [root / name for name in ("base.png", "donor.png", "third.png")]
            guide = root / "donor-guide.png"
            generated = encode(Image.new("RGB", (64, 64), "red")).getvalue()
            for path in (*refs, guide):
                path.write_bytes(generated)
            files = Mock()
            files.publish.return_value = {"path": "output/local-session/merge.png"}
            service = ChatService(Mock(), root, root, files)
            service.editor_retries = 1
            run = Run("local-session", "local-turn", Mock(), thread_id="test-thread")
            attempts = []

            async def codex_turn(run, params, *, editor_phase):
                if editor_phase == "generate":
                    attempts.append(params)
                    used = refs if len(attempts) == 1 else [*refs, guide]
                    event = {"status": "completed", "result": b64encode(generated).decode(),
                             "inputImages": [{"path": str(path)} for path in used]}
                    return CodexTurn("completed", None, "", {"generation": event})
                paths = [Path(item["path"]).name for item in params["input"] if item["type"] == "localImage"]
                self.assertEqual(paths, ["review-1.png", "base.png", "donor.png", "donor-guide.png", "third.png"])
                return CodexTurn("completed", None, '{"approved":true,"reason":"","repair_prompt":""}', {})

            with (
                patch.object(service, "_codex_turn", side_effect=codex_turn),
                patch("chatbox.service.read_image_request", return_value=ImageRequest("image-1", (64, 64), "Merge")),
            ):
                status, error, _ = await service._run_editor(
                    run, {"input": []}, root, {
                        f"image-{index}": (path.name, path) for index, path in enumerate(refs, start=1)
                    }, "image-1", "Merge", None, None, current_references=refs, donor_guides={refs[1]: guide},
                )
            self.assertEqual((status, error), ("completed", None))
            self.assertEqual(len(attempts), 2)
            files.publish.assert_called_once()

    async def test_expansion_reviews_the_exact_target_canvas_before_publishing(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, guide = root / "source.png", root / "guide.png"
            Image.new("RGB", (64, 64), "red").save(source)
            expansion = CanvasExpansion(8, 0, 24, 0)
            size = save_expansion_guide(source, expansion, guide)
            generated = encode(Image.new("RGB", (192, 128), "blue")).getvalue()
            event = {"status": "completed", "result": b64encode(generated).decode(),
                     "inputImages": [{"path": str(source)}, {"path": str(guide)}]}
            files = Mock()
            files.publish.side_effect = lambda path, handle: {"path": path, "content": handle.read()}
            service = ChatService(Mock(), root, root, files)
            run = Run("local-session", "local-turn", Mock(), thread_id="test-thread")

            async def codex_turn(run, params, *, editor_phase):
                if editor_phase == "generate":
                    return CodexTurn("completed", None, "", {"generation": event})
                paths = [Path(item["path"]).name for item in params["input"] if item["type"] == "localImage"]
                self.assertEqual(paths[:4], ["review-0.png", "source.png", "review-0-seam-left.png",
                                             "review-0-seam-right.png"])
                self.assertEqual(paths[-1], "guide.png")
                self.assertEqual(len([path for path in paths if "-detail-" in path]), 4)
                with Image.open(params["input"][1]["path"]) as review:
                    self.assertEqual(review.size, size)
                    self.assertEqual(review.getpixel((0, 0)), (0, 0, 255, 255))
                    self.assertEqual(review.getpixel((8, 0)), (0, 0, 255, 255))
                    self.assertEqual(review.getpixel((11, 0)), (255, 0, 0, 255))
                    self.assertEqual(review.getpixel((68, 63)), (255, 0, 0, 255))
                    self.assertEqual(review.getpixel((71, 63)), (0, 0, 255, 255))
                    self.assertEqual(review.getpixel((95, 63)), (0, 0, 255, 255))
                verdict = '{"approved":true,"reason":"","repair_prompt":""}'
                return CodexTurn("completed", None, verdict, {})

            with (
                patch.object(service, "_codex_turn", side_effect=codex_turn),
                patch("chatbox.service.read_image_request", return_value=ImageRequest("image-1", (100, 65), "Expand")),
            ):
                status, error, delivered = await service._run_editor(
                    run, {"input": []}, root, {"image-1": ("input/local-session/source.png", source)},
                    "image-1", "Expand", None, guide, expansion=expansion, expansion_size=size,
                )
            self.assertEqual((status, error), ("completed", None))
            self.assertEqual(delivered["content"], (root / "review-0.png").read_bytes())

    async def test_expansion_saves_raw_and_merge_when_review_rejects_the_geometry(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, guide = root / "source.png", root / "guide.png"
            Image.new("RGB", (64, 64), "red").save(source)
            expansion = CanvasExpansion(8, 0, 24, 0)
            size = save_expansion_guide(source, expansion, guide)
            generated = encode(Image.new("RGB", (192, 128), "green")).getvalue()
            references = [{"path": str(source)}, {"path": str(guide)}]
            event = {"status": "completed", "result": b64encode(generated).decode(), "inputImages": references}
            files = Mock()
            files.publish.side_effect = lambda path, handle: {"path": path, "content": handle.read()}
            service = ChatService(Mock(), root, root, files)
            service.editor_retries = 1
            run = Run("local-session", "local-turn", Mock(), thread_id="test-thread")

            async def codex_turn(run, params, *, editor_phase):
                if editor_phase == "generate":
                    return CodexTurn("completed", None, "", {"generation": event})
                verdict = ('{"approved":false,"reason":"Misaligned details.","repair_prompt":"Fix the geometry.",'
                           '"script":""}')
                return CodexTurn("completed", None, verdict, {})

            with (
                patch.object(service, "_codex_turn", side_effect=codex_turn) as turns,
                patch("chatbox.service.read_image_request", return_value=ImageRequest("image-1", size, "Expand")),
            ):
                status, _, delivered = await service._run_editor(
                    run, {"input": []}, root, {"image-1": ("input/local-session/source.png", source)},
                    "image-1", "Expand", None, guide, expansion=expansion, expansion_size=size,
                )
            self.assertEqual((status, delivered), ("failed", None))
            outputs = {Path(item["path"]).name: item for item in run.items.values() if item["type"] == "output"}
            self.assertEqual(turns.await_count, 3)
            self.assertEqual(set(outputs), {"anh-ai-lan-1.png", "anh-ghep-lan-1.png"})
            self.assertEqual(outputs["anh-ai-lan-1.png"]["content"], generated)
            merge = outputs["anh-ghep-lan-1.png"]
            self.assertEqual(merge["editor_rejected_attempt"], 1)
            self.assertEqual(merge["content"], (root / "review-0.png").read_bytes())

    async def test_region_turn_reviews_and_publishes_the_composite(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.png"
            Image.new("RGB", (64, 64), "red").save(source)
            selection = Image.new("L", (64, 64))
            selection.paste(255, (16, 16, 48, 48))
            candidate = encode(Image.new("RGB", (128, 128), "green")).getvalue()
            event = {"status": "completed", "result": b64encode(candidate).decode(),
                     "inputImages": [{"path": str(source)}]}
            files = Mock()
            files.publish.side_effect = lambda path, handle: {"path": path, "content": handle.read()}
            service = ChatService(Mock(), root, root, files)
            run = Run("local-session", "local-turn", Mock(), thread_id="test-thread")
            guide = root / "region-guide.png"

            async def codex_turn(run, params, *, editor_phase):
                if editor_phase == "generate":
                    return CodexTurn("completed", None, "", {"generation": event})
                self.assertEqual(params["input"][-1]["path"], str(guide))
                with Image.open(params["input"][1]["path"]) as review:
                    self.assertEqual(review.size, (64, 64))
                    self.assertEqual(review.getpixel((0, 0)), (255, 0, 0, 255))
                    self.assertEqual(review.getpixel((32, 32)), (0, 128, 0, 255))
                verdict = '{"approved":true,"reason":"","repair_prompt":""}'
                return CodexTurn("completed", None, verdict, {})

            with (
                patch.object(service, "_codex_turn", side_effect=codex_turn),
                patch("chatbox.service.read_image_request", return_value=ImageRequest("image-1", None, "Recolor")),
            ):
                status, error, delivered = await service._run_editor(
                    run, {"input": []}, root, {"image-1": ("input/local-session/source.png", source)},
                    "image-1", "Recolor", selection, guide,
                )
            self.assertEqual((status, error), ("completed", None))
            self.assertEqual(delivered["path"], "output/local-session/local-turn/anh-editor.png")
            self.assertEqual(delivered["content"], (root / "review-0.png").read_bytes())

    async def test_retries_defects_and_only_publishes_approved_pixels(self):
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            attachments = root / "staging"
            attachments.mkdir()
            rules = root / "SKILL.md"
            rules.write_text("---\nname: editor\n---\nUse GPT Image.", encoding="utf-8")
            store = Store(root)
            stack.callback(store.close)
            session = store.create_session(None)["id"]
            store.bind_thread(session, "ordinary-thread")
            source = f"input/{session}/base.png"
            image = Image.new("RGB", (14, 11), "red")
            raw = encode(image).getvalue()
            wrong_size = encode(Image.new("RGB", (13, 10), "blue")).getvalue()
            rejected = encode(Image.new("RGB", (14, 11), "blue")).getvalue()
            generated = encode(Image.new("RGB", (14, 11), "green"), compress_level=9).getvalue()
            files = Mock()
            files.open.side_effect = lambda path: BytesIO(raw if path == source else generated)
            files.publish.side_effect = lambda path, handle: {"path": path, "mime": "image/png", "content": handle.read().hex()}
            service = ChatService(store, root, root, files)
            service.editor_retries = 1
            case = self
            openings = []
            attempts = []

            class EditorClient:
                def __init__(self, workspace, notify, options, *, expected_profile):
                    self.workspace = workspace
                    self.notify = notify
                    self.generations = 0
                    case.assertEqual(expected_profile, "chatbox-guest")

                async def start(self):
                    pass

                async def close(self):
                    pass

                async def open_thread(self, thread_id, workspace, *, developer_instructions):
                    openings.append(thread_id)
                    case.assertEqual(developer_instructions, "Use GPT Image.")
                    case.assertEqual(workspace, self.workspace)
                    return "editor-thread"

                async def request(self, method, params):
                    case.assertEqual(method, "turn/start")
                    case.assertFalse(any(item["type"] == "skill" for item in params["input"]))
                    case.assertTrue(self.workspace.is_relative_to(attachments))
                    staged = next((self.workspace.parent / "input").glob("image-1-*"))
                    case.assertEqual(staged.read_bytes(), raw)
                    turn_id = f"tool-turn-{len(attempts)}"
                    events = {"threadId": "editor-thread", "turnId": turn_id}
                    if "outputSchema" in params:
                        attempts.append("review")
                        case.assertEqual(params["input"][-1]["path"], str(staged))
                        case.assertEqual(Path(params["input"][1]["path"]).read_bytes(),
                                         rejected if len(openings) == 2 else generated)
                        item = {"type": "agentMessage", "id": turn_id, "text": (
                            '{"approved":false,"reason":"Wrong color","repair_prompt":"Use green only"}'
                            if len(openings) == 2
                            else '{"approved":true,"reason":"","repair_prompt":""}'
                        )}
                    else:
                        self.generations += 1
                        attempts.append("generate")
                        if len(openings) == 2:
                            case.assertIn("image-2 was edited from image-1", params["input"][1]["text"])
                        if self.generations == 2:
                            case.assertIn("13 × 10" if len(openings) == 1 else "Use green only",
                                          params["input"][-1]["text"])
                        payload = (wrong_size, generated)[self.generations - 1] if len(openings) == 1 else rejected
                        item = {"type": "imageGeneration", "status": "completed", "id": turn_id,
                                "result": b64encode(payload).decode("ascii"), "inputImages": [{"path": str(staged)}]}
                    self.notify("item/completed", {**events, "item": item})
                    self.notify("turn/completed", {**events, "turn": {"id": turn_id, "status": "completed"}})
                    return {"turn": {"id": turn_id}}

            with (
                patch("chatbox.service.ATTACHMENTS", attachments),
                patch("chatbox.service.EDITOR_INSTRUCTIONS", rules),
                patch("chatbox.service.CodexClient", EditorClient),
                patch("chatbox.service.read_image_request", return_value=ImageRequest("image-1", None, "Adjust colors")),
            ):
                service.start_turn(session, "Chỉnh tiếp", [], skill_name="editor", reference_path=source)
                await asyncio.wait_for(service.task, 5)
                service.start_turn(session, "Chỉnh tiếp", [], skill_name="editor", reference_path=source)
                await asyncio.wait_for(service.task, 5)
            self.assertEqual(openings, [None, "editor-thread"])
            self.assertEqual(attempts, ["generate", "generate", "review", "generate", "review", "generate", "review"])
            self.assertEqual(store.session(session)["thread_id"], "ordinary-thread")
            self.assertEqual(store.session(session)["editor_thread_id"], "editor-thread")
            approved, failed = store.snapshot(session)["turns"]
            self.assertEqual(approved["status"], "completed")
            self.assertEqual(approved["reference_path"], source)
            outputs = [item for item in approved["items"] if item["type"] == "output"]
            self.assertEqual(len(outputs), 1)
            self.assertEqual(outputs[0]["image_prompt"], "Adjust colors")
            self.assertEqual(bytes.fromhex(outputs[0]["content"]), generated)
            self.assertEqual(failed["status"], "failed")
            self.assertIn("sau 2 lần thử", failed["error"])
            self.assertIn("Wrong color", failed["error"])
            previews = [item for item in failed["items"] if item["type"] == "output"]
            self.assertEqual([item["editor_rejected_attempt"] for item in previews], [1, 2])
            self.assertTrue(all(item["image_notes"] == ["Wrong color"] for item in previews))
            self.assertTrue(all(bytes.fromhex(item["content"]) == rejected for item in previews))
            self.assertEqual(files.publish.call_count, 3)
            self.assertEqual(service.store.recent_output_images(session), [(outputs[0]["path"], source)])
            self.assertEqual(list(attachments.iterdir()), [])


class CompactTest(unittest.TestCase):
    def test_converts_tagged_preview_with_original_alpha(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        raw = encode(Image.new("RGBA", (720, 360), (50, 100, 200, 64)), icc_profile=profile)
        payload = raw.getvalue()
        with Image.open(BytesIO(encode_compact(raw))) as compact:
            self.assertEqual(compact.size, (480, 240))
            self.assertEqual(compact.format, "WEBP")
            self.assertEqual(compact.getpixel((20, 20))[-1], 64)
            self.assertEqual(ImageCms.getProfileName(BytesIO(compact.info["icc_profile"])).strip(), "sRGB built-in")
        self.assertEqual(raw.getvalue(), payload)

    def test_recognizes_raw_image_without_a_filename(self):
        image = Image.new("RGB", (8, 7))
        for format_name, expected in (("PNG", "image/png"), ("WEBP", "image/webp"), ("TIFF", "image/tiff")):
            with self.subTest(format_name=format_name):
                self.assertEqual(raster_signature(encode(image, format_name).read(12)), expected)


class ImageTransferTest(unittest.IsolatedAsyncioTestCase):
    async def test_saves_all_uploads_and_combines_their_region_guides(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            files = RuntimeFiles(root)
            store = Store(root)
            try:
                session = store.create_session("owner")["id"]
                request = SimpleNamespace(state=SimpleNamespace(visitor_id="owner", public=False))
                service = ChatService(store, root, root, files)
                headers = Headers({"content-type": "image/png"})

                def upload(image, name):
                    raw = encode(image).getvalue()
                    return UploadFile(BytesIO(raw), filename=name, size=len(raw), headers=headers)

                raw_images = [Image.new("RGB", (60, 40), color) for color in ("red", "blue", "green")]
                uploads = [upload(image, f"image-{index}.png") for index, image in enumerate(raw_images)]
                mask = Image.new("RGBA", (60, 40))
                mask.paste((255, 40, 118, 255), (8, 8, 40, 30))
                with (
                    patch("chatbox.main.app", SimpleNamespace(state=SimpleNamespace(
                        files=files, store=store, service=service,
                    ))),
                    patch.object(service, "prepare", AsyncMock(return_value="ready")),
                    patch.object(service, "_run", AsyncMock()) as run,
                ):
                    result = await create_turn(
                        session, request, "Ghép ba ảnh", uploads, None, "editor", None, upload(mask, "base.png"),
                        1, None, [0], [upload(mask, "donor.png")],
                    )
                    await service.task
                    turn = result["turns"][0]
                    paths = [files.input_path(session, image["id"]) for image in turn["images"]]
                    self.assertEqual(len(paths), 3)
                    self.assertEqual(turn["reference_path"], paths[1])
                    self.assertEqual(turn["image_edit"]["guide_count"], 2)
                    self.assertTrue(turn["can_retry_edit"])
                    self.assertEqual(list(run.await_args.args[-1]), [paths[0]])
                    for path, expected in zip(paths, raw_images, strict=True):
                        with files.open(path) as raw, Image.open(raw) as saved:
                            self.assertEqual(saved.tobytes(), expected.tobytes())
                    response = await edit_preview(session, turn["id"], request)
                    with Image.open(BytesIO(response.body)) as preview:
                        self.assertEqual(preview.size, (484, 240))
                        self.assertGreater(preview.getpixel((100, 110))[2], 200)
                        self.assertGreater(preview.getpixel((345, 110))[0], 200)
                    store.update_turn(turn["id"], {}, "failed")
                    service.active = None
                    retried = (await retry_edit(session, turn["id"], request))["turns"][-1]
                    await service.task
                    self.assertEqual(retried["images"], turn["images"])
                    self.assertEqual(retried["image_edit"], turn["image_edit"])
                    self.assertEqual(retried["reference_path"], turn["reference_path"])
                    self.assertEqual(list(run.await_args.args[-1]), [paths[0]])
                    self.assertEqual((await edit_preview(session, retried["id"], request)).body, response.body)
                    store.forget_edit_previews(paths[0])
                    self.assertIsNone(store.edit_preview(session, turn["id"]))
            finally:
                store.close()

    async def test_edit_guide_is_visible_in_the_first_turn_and_after_reopening(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            files = RuntimeFiles(root)
            store = Store(root)
            try:
                request = SimpleNamespace(state=SimpleNamespace(visitor_id="owner", public=False))
                visitor = SimpleNamespace(state=SimpleNamespace(visitor_id="other", public=True))
                source = encode(Image.new("RGB", (60, 40), "blue")).getvalue()
                overlay = Image.new("RGBA", (60, 40))
                overlay.paste((255, 40, 118, 255), (8, 8, 40, 30))
                mask = encode(overlay).getvalue()
                headers = Headers({"content-type": "image/png"})

                for mode in ("region", "expansion"):
                    with self.subTest(mode=mode):
                        session = store.create_session("owner")["id"]
                        service = ChatService(store, root, root, files)
                        state = SimpleNamespace(files=files, store=store, service=service)
                        upload = UploadFile(BytesIO(source), filename="original.png", size=len(source), headers=headers)
                        mask_upload = UploadFile(BytesIO(mask), filename="mask.png", size=len(mask), headers=headers)
                        with (
                            patch("chatbox.main.app", SimpleNamespace(state=state)),
                            patch.object(service, "prepare", AsyncMock(return_value="ready")),
                            patch.object(service, "_run", AsyncMock()) as run,
                        ):
                            result = await create_turn(
                                session, request, "Chỉnh ảnh", [upload], None, "editor",
                                None, mask_upload if mode == "region" else None, 0,
                                "[12,0,0,8]" if mode == "expansion" else None,
                            )
                            await service.task
                            turn = result["turns"][0]
                            self.assertEqual(turn["status"], "running")
                            self.assertEqual(turn["image_edit"]["type"], mode)
                            if mode == "expansion":
                                self.assertEqual(turn["image_edit"]["size"], [72, 48])
                                self.assertTrue(turn["image_edit"]["blend_edge"])
                            self.assertTrue(turn["has_edit_preview"])
                            self.assertTrue(turn["can_retry_edit"])
                            with files.open(turn["reference_path"]) as raw:
                                self.assertEqual(raw.read(), source)
                            response = await edit_preview(session, turn["id"], request)
                            guide = run.await_args.args[-2]
                            self.assertEqual(response.body, guide.thumbnail)
                            if mode == "expansion":
                                store.update_turn(turn["id"], {}, "failed")
                                service.active = None
                                retried = (await retry_edit(session, turn["id"], request))["turns"][-1]
                                await service.task
                                self.assertEqual(retried["image_edit"]["size"], [72, 48])
                                self.assertEqual(run.await_args.args[-3], CanvasExpansion(12, 0, 0, 8))
                            with Image.open(BytesIO(response.body)) as preview:
                                self.assertEqual(preview.format, "WEBP")
                                x, y = (20, 20) if mode == "region" else (4, 20)
                                self.assertGreater(preview.getpixel((x, y))[0], 60)
                            with self.assertRaises(HTTPException) as forbidden:
                                await edit_preview(session, turn["id"], visitor)
                            self.assertEqual(forbidden.exception.status_code, 404)
                            with self.assertRaises(HTTPException) as retry_forbidden:
                                await retry_edit(session, turn["id"], visitor)
                            self.assertEqual(retry_forbidden.exception.status_code, 404)
                        store.update_turn(turn["id"], {}, "failed")
                        store.close()
                        store = Store(root)
                        self.assertEqual(store.snapshot(session)["turns"][0]["image_edit"]["type"], mode)
                        self.assertEqual(store.edit_preview(session, turn["id"]), response.body)
                        store.forget_edit_previews(turn["reference_path"])
                        self.assertFalse(store.snapshot(session)["turns"][0]["has_edit_preview"])
                        self.assertFalse(store.snapshot(session)["turns"][0]["can_retry_edit"])
            finally:
                store.close()

    async def test_png_upload_reuses_the_original_file_at_byte_zero(self):
        payload = encode(Image.new("RGB", (80, 120)), compress_level=0).getvalue()
        stream = BytesIO(payload)
        upload = UploadFile(stream, filename="original.png", size=len(payload),
                            headers=Headers({"content-type": "image/png"}))
        [(metadata, raw)] = await collect_attachments([upload])
        self.assertEqual(metadata["mime"], "image/png")
        self.assertIs(raw, stream)
        self.assertEqual(raw.read(), payload)

    async def test_upload_staging_and_inline_detail_preserve_original_bytes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            files = RuntimeFiles(root)
            service = ChatService(Mock(), root, root, files)
            request = SimpleNamespace(state=SimpleNamespace(visitor_id=None))
            store = Mock()
            store.session_owners.return_value = {"session": None}
            store.attachments.return_value = []
            state = SimpleNamespace(files=files, store=store, compact_slots=asyncio.Semaphore(2))
            profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
            exif = Image.Exif()
            exif[274] = 6
            with patch("chatbox.main.app", SimpleNamespace(state=state)):
                for format_name, extension, mime in (
                    ("JPEG", "jpg", "image/jpeg"), ("PNG", "png", "image/png"),
                    ("WEBP", "webp", "image/webp"), ("TIFF", "tiff", "image/tiff"),
                ):
                    with self.subTest(format=format_name):
                        source = encode(Image.new("RGB", (700, 350), (58, 85, 130)), format_name,
                                        icc_profile=profile, exif=exif)
                        payload = source.getvalue()
                        upload = UploadFile(source, filename=f"original.{extension}", size=len(payload),
                                            headers=Headers({"content-type": mime}))
                        [(metadata, raw)] = await collect_attachments([upload])
                        path = files.input_path("session", metadata["id"])
                        files.save(path, raw)
                        staged = root / extension
                        staged.mkdir()
                        ids = [metadata["id"]]
                        inputs = service._attachment_inputs("session", staged, ids, [metadata])
                        self.assertEqual(next(staged.iterdir()).read_bytes(), payload)
                        if format_name != "TIFF":
                            self.assertEqual(inputs[-1]["detail"], "original")
                        self.assertEqual(service._stage_editor_inputs(staged, [path])["image-1"][1].read_bytes(), payload)
                        detail = await detail_content(request, path)
                        self.assertEqual(detail.media_type, mime)
                        self.assertTrue(detail.headers["content-disposition"].startswith("inline"))
                        self.assertEqual(b"".join([chunk async for chunk in detail.body_iterator]), payload)
                        compact = await compact_response(path, mime)
                        self.assertNotEqual(compact.body, payload)

    async def test_preview_encodes_each_request_and_forbids_caching(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            raw_path = root / "original.png"
            original = encode(Image.new("RGB", (25, 50))).getvalue()
            raw_path.write_bytes(original)
            files = object.__new__(RuntimeFiles)
            files.workspace = root
            state = SimpleNamespace(files=files, compact_slots=asyncio.Semaphore(2))
            with (
                patch.object(files, "open", side_effect=lambda _: raw_path.open("rb")) as read_raw,
                patch("chatbox.main.app", SimpleNamespace(state=state)),
            ):
                for _ in range(2):
                    response = await compact_response("input/session/original.png", "image/png")
                    self.assertEqual(response.media_type, "image/webp")
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    with Image.open(BytesIO(response.body)) as preview:
                        self.assertEqual((preview.format, preview.size), ("WEBP", (25, 50)))
                self.assertEqual(read_raw.call_count, 2)
            self.assertEqual(list(root.iterdir()), [raw_path])
            self.assertEqual(raw_path.read_bytes(), original)
