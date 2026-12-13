"""Run the Chromium check against an isolated Daytone panel.

From the repository root, with Node and Playwright's Chromium installed:
    PYTHONPATH=. python tests/photo_transition_web.py
Set NODE_PATH if Playwright was installed outside the repository.
"""
import asyncio
from pathlib import Path
import socket
from tempfile import TemporaryDirectory

from aiohttp import web

from kadius_clock.core import atomic_json, load_config
from kadius_clock.web import create_app


async def main():
    with TemporaryDirectory() as state, socket.socket() as listener:
        cfg = load_config('config/clock.json')
        cfg['state_dir'] = state
        atomic_json(Path(state) / 'web-access.json', dict(revision=0, password_required=False, password=None))
        listener.bind(('127.0.0.1', 0))
        host = f'127.0.0.1:{listener.getsockname()[1]}'
        runner = web.AppRunner(create_app(cfg, [host], secure=False))
        await runner.setup()
        try:
            await web.SockSite(runner, listener).start()
            process = await asyncio.create_subprocess_exec(
                'node', str(Path(__file__).with_suffix('.cjs')), f'http://{host}/',
            )
            return await process.wait()
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
