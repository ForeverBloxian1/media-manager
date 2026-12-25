import functools
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from media_manager import ffmpeg


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *arguments):
        pass


@pytest.fixture(scope="session")
def tools():
    found = ffmpeg.locate()
    if found is None or ffmpeg.missing_encoders(found):
        pytest.skip("needs a full ffmpeg")
    return found


@pytest.fixture(scope="session")
def site(tmp_path_factory, tools):
    root = tmp_path_factory.mktemp("site")

    def make(name, *arguments):
        command = [tools.ffmpeg, "-y", "-loglevel", "error", *arguments, root / name]
        subprocess.run(command, check=True, stdin=subprocess.DEVNULL)

    picture = ("-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=1")
    sound = ("-f", "lavfi", "-i", "sine=frequency=440:duration=1")
    make("clip.mp4", *picture, *sound, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")
    make("clip.webm", *picture, *sound, "-c:v", "libvpx-vp9", "-c:a", "libopus")
    make("silent.mp4", *picture, "-c:v", "libx264", "-pix_fmt", "yuv420p")
    make("sound.mp3", *sound, "-c:a", "libmp3lame")
    (root / "playlist.html").write_text(
        '<html><head><title>Two clips</title></head><body>'
        '<video src="clip.mp4"></video><video src="clip.webm"></video></body></html>'
    )
    (root / "empty.html").write_text("<html><body>Nothing here</body></html>")

    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=root))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def home(tmp_path, monkeypatch):
    from media_manager import config

    monkeypatch.setattr(config, "config_folder", lambda: tmp_path / "config")
    monkeypatch.setattr(config, "downloads_folder", lambda: tmp_path / "Downloads")
    return tmp_path
