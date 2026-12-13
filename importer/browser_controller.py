"""Local shared Playwright driver for the authenticated Chromium process."""
import asyncio
from contextlib import contextmanager
from importlib.metadata import version
import os
from pathlib import Path
import subprocess
import tempfile
import time

from greenlet import getcurrent
from playwright._impl._connection import Connection, from_channel
from playwright._impl._driver import compute_driver_executable
from playwright._impl._errors import TargetClosedError
from playwright._impl._greenlets import MainGreenlet
from playwright._impl._object_factory import create_remote_object
from playwright._impl._transport import PipeTransport
from playwright.sync_api import Browser

from worker import Stop


class ControllerTransport(PipeTransport):
    """The pinned driver's framed local protocol over a private Unix socket."""

    def __init__(self, loop, socket_path):
        super().__init__(loop)
        self.socket_path = socket_path
        self.claim_reply = None
        self.disconnected = loop.create_future()
        self.stop_requested = asyncio.Event()

    async def connect(self):
        self._reader, self._output = await asyncio.open_unix_connection(self.socket_path)

    async def run(self):
        try:
            while not self._stopped:
                length = int.from_bytes(await self._reader.readexactly(4), "little")
                data = await self._reader.readexactly(length)
                if self._stopped:
                    break
                message = self.deserialize_message(data)
                if "claimedDownloadPage" in message:
                    if self.claim_reply is not None and not self.claim_reply.done():
                        self.claim_reply.set_result(message["claimedDownloadPage"])
                else:
                    self.on_message(message)
                await asyncio.sleep(0)
        except (asyncio.IncompleteReadError, OSError):
            if not self._stopped:
                self.disconnected.set_result(None)
                if self.claim_reply is not None and not self.claim_reply.done():
                    self.claim_reply.set_exception(TargetClosedError("Connection closed"))
                await self.stop_requested.wait()

    def request_stop(self):
        super().request_stop()
        self.stop_requested.set()

    async def claim_download_page(self, guid):
        self.claim_reply = self._loop.create_future()
        try:
            self.send({"method": "claimDownloadPage", "guid": guid})
            return await asyncio.wait_for(self.claim_reply, timeout=5)
        finally:
            self.claim_reply = None


def claim_download_page(page):
    impl = page._impl_obj
    transport = impl._connection._transport
    try:
        claimed = page._sync(transport.claim_download_page(impl._guid))
    except TimeoutError as exc:
        raise Stop("browser_transport_retry", "error") from exc
    if not claimed:
        raise Stop("browser_tab_owner_unconfirmed", "blocked")


@contextmanager
def connect(socket_path):
    loop = asyncio.new_event_loop()
    transport = ControllerTransport(loop, socket_path)

    caller = getcurrent()
    initialized = None
    browser_impl = None

    async def run():
        nonlocal initialized
        task = asyncio.create_task(connection.run_as_sync())
        try:
            done, _ = await asyncio.wait(
                [connection.playwright_future, transport.disconnected, task],
                timeout=15, return_when=asyncio.FIRST_COMPLETED)
            if task not in done and connection.playwright_future in done:
                initialized = connection.playwright_future.result()
        finally:
            caller.switch()
        if initialized is not None:
            done, _ = await asyncio.wait([transport.disconnected, task],
                                         return_when=asyncio.FIRST_COMPLETED)
            if task not in done:
                browser_impl._on_close()
            connection.cleanup("Connection closed")
            await task
        elif task.done():
            # Retrieve startup errors before returning a fixed diagnostic.
            await asyncio.gather(task, return_exceptions=True)

    fiber = MainGreenlet(lambda: loop.run_until_complete(run()))
    connection = Connection(fiber, create_remote_object, transport, loop)
    try:
        fiber.switch()
        if initialized is None:
            raise Stop("browser_transport_retry", "error")
        browser_impl = from_channel(initialized._initializer["preLaunchedBrowser"])
        # Match Playwright's remote connection setup so context close events
        # can release their Chromium selector registrations.
        browser_impl._connect_to_browser_type(initialized.chromium)
        yield Browser(browser_impl)
    finally:
        if hasattr(transport, "_output"):
            transport.request_stop()
        if not fiber.dead:
            fiber.switch()
        pending = asyncio.all_tasks(loop)
        for task in pending:
            task.cancel()
        if pending:
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        if hasattr(transport, "_output"):
            try:
                loop.run_until_complete(transport._output.wait_closed())
            except OSError:
                pass
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.close()


@contextmanager
def browser_controller(endpoint):
    if version("playwright") != "1.55.0":
        raise Stop("browser_controller_version_mismatch", "blocked")
    node, cli = compute_driver_executable()
    with tempfile.TemporaryDirectory(prefix="masiha-cdp-") as directory:
        socket_path = Path(directory) / "controller.sock"
        script = Path(__file__).with_suffix(".js")
        env = dict(os.environ, TMPDIR=directory)
        with subprocess.Popen([node, str(script), str(Path(cli).parent), str(socket_path), endpoint],
                              stdin=subprocess.PIPE, env=env) as process:
            try:
                deadline = time.monotonic() + 15
                while not socket_path.exists():
                    if process.poll() is not None or time.monotonic() >= deadline:
                        raise Stop("browser_transport_retry", "error")
                    time.sleep(.05)
                yield str(socket_path)
            finally:
                process.stdin.close()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
