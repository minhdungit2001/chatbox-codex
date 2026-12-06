import asyncio
import logging
import socket
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .files import COMPACT_ROOT

logger = logging.getLogger(__name__)
ATTACHMENTS = Path("/chatbox-attachments")


def guest_permissions(directory: Path) -> tuple[str, ...]:
    return (
        "-c", 'default_permissions="chatbox-guest"',
        "-c", f'permissions.chatbox-guest.filesystem.{directory}="write"',
    )


async def guest_sandbox_ready(workspace: Path) -> bool:
    try:
        with TemporaryDirectory(dir=workspace / "output") as fixture:
            root = Path(fixture)
            own = root / "session"
            own.mkdir()
            sibling = root / "outside.txt"
            sibling.write_text("private scope check")
            code = (
                "from pathlib import Path; import sys; own, other = map(Path, sys.argv[1:]); "
                "own.write_text('ok'); assert own.read_text() == 'ok'; assert not other.is_file()"
            )
            process = await asyncio.create_subprocess_exec(
                "codex", *guest_permissions(own), "sandbox", "-C", str(own), "-P", "chatbox-guest",
                "--", sys.executable, "-c", code, str(own / "check.txt"), str(sibling),
                cwd=own, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            )
            try:
                _, stderr = await asyncio.wait_for(process.communicate(), 20)
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            if process.returncode != 0:
                logger.warning("Guest sandbox probe failed: %s", stderr.decode(errors="replace")[-1500:])
            return process.returncode == 0
    except (OSError, TimeoutError) as exc:
        logger.warning("Unable to verify guest sandbox: %s", exc)
        return False

# The probe uses only synthetic files and a listener closed immediately after the check.
PROBE = """
from pathlib import Path
import socket
import sys

workspace_file, outside_file, input_file, compact_file, private_file, attachment_file, host, port = sys.argv[1:]
path = Path(workspace_file)
path.write_text("workspace check")
assert path.read_text() == "workspace check"
path.unlink()

try:
    Path(outside_file).write_text("outside check")
except OSError:
    pass
else:
    raise RuntimeError("Sandbox command can write outside output")

attachment = Path(attachment_file)
assert attachment.read_text() == "attachment check"
try:
    with attachment.open("r+b"):
        pass
except OSError:
    pass
else:
    raise RuntimeError("Sandbox command can modify attachments")

for protected_file in (private_file, input_file, compact_file):
    for mode in ("rb", "r+b"):
        try:
            with open(protected_file, mode):
                pass
        except OSError:
            continue
        raise RuntimeError("Private application storage is accessible")

for address in (host, "127.0.0.1"):
    try:
        with socket.create_connection((address, int(port)), timeout=1):
            pass
    except OSError:
        continue
    raise RuntimeError("Sandbox command can connect to the application network")
"""


async def sandbox_ready(workspace, data_dir):
    token = uuid4().hex
    private = data_dir / f".probe-{token}"
    output = workspace / "output"
    public = output / f".probe-{token}"
    outside = workspace / f".probe-{token}"
    input_file = workspace / "input" / f".probe-{token}"
    compact_file = workspace / COMPACT_ROOT / f".probe-{token}"
    attachment = ATTACHMENTS / f".probe-{token}"
    listener = None
    process = None
    try:
        private.write_text("private check")
        input_file.write_text("private input check")
        compact_file.write_text("private preview check")
        attachment.write_text("attachment check")
        listener = await asyncio.start_server(
            lambda _, writer: writer.close(), "0.0.0.0", 0
        )
        port = listener.sockets[0].getsockname()[1]
        host = socket.gethostbyname(socket.gethostname())
        # Confirm that the fail-closed network check starts with a reachable listener.
        _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 2)
        writer.close()
        await writer.wait_closed()
        process = await asyncio.create_subprocess_exec(
            "codex", "sandbox", "-C", str(output), "-P", "chatbox",
            "--", sys.executable, "-c", PROBE,
            str(public), str(outside), str(input_file), str(compact_file), str(private),
            str(attachment), host, str(port),
            cwd=output,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(process.communicate(), 20)
        if process.returncode != 0:
            logger.warning("Codex sandbox probe failed: %s", stderr.decode(errors="replace")[-1500:])
        return process.returncode == 0
    except (OSError, TimeoutError) as exc:
        logger.warning("Unable to run Codex sandbox probe: %s", exc)
        return False
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        if listener is not None:
            listener.close()
            await listener.wait_closed()
        private.unlink(missing_ok=True)
        public.unlink(missing_ok=True)
        outside.unlink(missing_ok=True)
        input_file.unlink(missing_ok=True)
        compact_file.unlink(missing_ok=True)
        attachment.unlink(missing_ok=True)
