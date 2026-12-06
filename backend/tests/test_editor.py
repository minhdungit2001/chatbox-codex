import asyncio
import unittest
from base64 import b64encode
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, Mock, patch

from PIL import Image, ImageCms

from chatbox.codex import CodexClient
from chatbox.editor import ImageRequest, describe_image_result
from chatbox.files import encode_compact, raster_signature
from chatbox.service import ChatService, Run
from chatbox.store import Store


def encode(image, format_name="PNG", **options):
    file = BytesIO()
    image.save(file, format=format_name, **options)
    file.seek(0)
    return file


class ImageResultTest(unittest.TestCase):
    def test_reports_size_mismatch_as_a_note(self):
        native = encode(Image.new("RGB", (941, 1672))).getvalue()
        suffix, note = describe_image_result(native, (1080, 1920))
        self.assertEqual(suffix, ".png")
        self.assertIn("941 × 1672", note)
        self.assertIn("1080 × 1920", note)

    def test_uses_a_downloadable_suffix_if_format_is_unknown(self):
        suffix, note = describe_image_result(b"unknown", None)
        self.assertEqual(suffix, ".bin")
        self.assertIn("tải tệp gốc", note)

    def test_no_note_when_size_matches(self):
        native = encode(Image.new("RGB", (14, 11))).getvalue()
        self.assertEqual(describe_image_result(native, (14, 11)), (".png", None))


class EditorPublicationTest(unittest.TestCase):
    def test_requires_an_image_from_the_tool(self):
        service = ChatService(None, Path("."), Path("."), Mock())
        run = Run("session", "turn", service.codex)
        with self.assertRaisesRegex(ValueError, "GPT Image"):
            service._publish_editor(run, Path("."), {}, None, None, True)
        service.files.publish.assert_not_called()

    def test_missing_request_metadata_does_not_discard_native_image(self):
        files = Mock()
        native = encode(Image.new("RGB", (14, 11))).getvalue()
        files.publish.side_effect = lambda path, stream: {"path": path, "bytes": stream.read()}
        service = ChatService(None, Path("."), Path("."), files)
        run = Run("session", "turn", service.codex)
        with patch("chatbox.service.read_image_request", side_effect=FileNotFoundError):
            entry = service._publish_editor(run, Path("."), {}, None, ({}, native), True)
        self.assertEqual(entry["bytes"], native)
        self.assertTrue(entry["image_notes"])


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
    async def test_starts_editor_thread_then_resumes_it_and_publishes_tool_pixels(self):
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
            result_image = Image.new("RGB", (13, 10), "blue")
            generated = encode(result_image, compress_level=9).getvalue()
            files = Mock()
            files.open.side_effect = lambda path: BytesIO(raw if path == source else generated)
            files.publish.side_effect = lambda path, handle: {"path": path, "mime": "image/png", "content": handle.read().hex()}
            service = ChatService(store, root, root, files)
            case = self
            openings = []

            class EditorClient:
                def __init__(self, workspace, notify, options, *, expected_profile):
                    self.workspace = workspace
                    self.notify = notify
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
                    staged = next((self.workspace.parent / "input").iterdir())
                    case.assertEqual(staged.read_bytes(), raw)
                    events = {"threadId": "editor-thread", "turnId": "tool-turn"}
                    self.notify("item/completed", {**events, "item": {
                        "type": "imageGeneration", "status": "completed", "id": "native",
                        "result": b64encode(generated).decode("ascii"), "inputImages": [{"path": str(staged)}],
                    }})
                    self.notify("turn/completed", {**events, "turn": {"id": "tool-turn", "status": "completed"}})
                    return {"turn": {"id": "tool-turn"}}

            with (
                patch("chatbox.service.ATTACHMENTS", attachments),
                patch("chatbox.service.EDITOR_INSTRUCTIONS", rules),
                patch("chatbox.service.CodexClient", EditorClient),
                patch("chatbox.service.read_image_request", return_value=ImageRequest("image-1", None, "Adjust colors")),
            ):
                for _ in range(2):
                    service.start_turn(session, "Chỉnh tiếp", [], skill_name="editor", reference_path=source)
                    await asyncio.wait_for(service.task, 5)
            self.assertEqual(openings, [None, "editor-thread"])
            self.assertEqual(store.session(session)["thread_id"], "ordinary-thread")
            self.assertEqual(store.session(session)["editor_thread_id"], "editor-thread")
            for turn in store.snapshot(session)["turns"]:
                self.assertEqual(turn["status"], "completed")
                self.assertEqual(turn["reference_path"], source)
                outputs = [item for item in turn["items"] if item["type"] == "output"]
                self.assertEqual(len(outputs), 1)
                self.assertEqual(outputs[0]["image_prompt"], "Adjust colors")
                self.assertEqual(bytes.fromhex(outputs[0]["content"]), generated)
                self.assertIn("13 × 10", outputs[0]["image_notes"][0])
                self.assertIn("14 × 11", outputs[0]["image_notes"][0])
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
