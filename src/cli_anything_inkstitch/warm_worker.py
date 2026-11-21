"""A warm Ink/Stitch: import Ink/Stitch (from source, v3.3.0) ONCE and run its extensions in-process, so each editor
render skips the ~1.1-1.5 s process start + imports. Bodo 2026-11-21 for Bob's stitch editor (msg 2925).

  python warm_worker.py serve SOCKET          # line-delimited JSON over a unix socket
      request:  {"extension": "stitch_plan_preview", "args": ["--foo=1", "--id=x"], "svg": "/path/file.svg"}
      response: 4-byte big-endian length + payload (the extension's stdout bytes), or length 0xFFFFFFFF + error text
  python warm_worker.py bench SVG [N]         # time N in-process runs of stitch_plan_preview

Setup (VPS, 2026-11-21): Ink/Stitch v3.3.0 source in ~/code/ext/inkstitch; a uv venv at
~/.local/opt/inkstitch-src-venv with its requirements (inkex copied from extensions EXTENSIONS_AT_INKSCAPE_1.4.1
because its pip metadata doesn't parse; pystitch, shapely, networkx, lxml<6, numpy 2.2.6, ...), and a headless
stand-in package `wx` in that venv (Ink/Stitch imports its GUI at load; nothing is drawn). Service:
inkstitch-warm.service (pre-forks INKSTITCH_WARM_WORKERS=2); the editor's inkstitch-artifact.service gets
INKSTITCH_WARM_SOCKET from a drop-in. Parity: the DST and the editor's stitch sequence are identical to the binary's.
"""
import io, json, os, socket, struct, sys, threading, time, traceback
SRC = os.environ.get('INKSTITCH_SRC', os.path.expanduser('~/code/ext/inkstitch'))
os.environ['INKSTITCH_OFFLINE_SCRIPT'] = 'true'
sys.path.insert(0, SRC)
os.chdir(SRC)
_argv = sys.argv
sys.argv = [os.path.join(SRC, 'inkstitch.py'), '--extension=noop']
import logging  # noqa: E402
import lib.debug.logging as debug_logging  # noqa: E402
from pathlib import Path  # noqa: E402
debug_logging.activate_logging(True, {}, Path(SRC))   # "frozen" mode: no development log file in the source dir
from lib.debug.debug import debug  # noqa: E402
debug.enable()
from lib import extensions  # noqa: E402
sys.argv = _argv
LOCK = threading.Lock()


class _Keep(io.BytesIO):
    """stdout capture that survives an extension closing sys.stdout"""
    def close(self):
        pass


def run(extension, args, svg):
    cls = getattr(extensions, extension.title().replace('_', ''))
    out = io.BytesIO()
    with LOCK:
        # some extensions (output: the machine file) write to sys.stdout.buffer instead of inkex's output stream
        raw = _Keep(); saved = sys.stdout
        sys.stdout = io.TextIOWrapper(raw, encoding='utf-8', write_through=True)
        try:
            ext = cls()
            try:
                ext.run(args=list(args) + [svg], output=out)
            except SystemExit:
                pass
            sys.stdout.flush()
        finally:
            sys.stdout = saved
    return out.getvalue() + raw.getvalue()


def serve(path, workers=int(os.environ.get('INKSTITCH_WARM_WORKERS', '2'))):
    """Pre-fork: Ink/Stitch is loaded once, then `workers` processes share the listening socket, so the editor's two
    parallel engine passes (plan + cut moves) run side by side instead of queueing behind one lock."""
    if os.path.exists(path):
        os.unlink(path)
    s = socket.socket(socket.AF_UNIX); s.bind(path); os.chmod(path, 0o600); s.listen(16)
    kids = []
    for _ in range(max(1, workers) - 1):
        pid = os.fork()
        if pid == 0:
            _accept_loop(s)
            os._exit(0)
        kids.append(pid)
    print('warm ink/stitch ready on', path, 'workers', max(1, workers), flush=True)
    try:
        _accept_loop(s)
    finally:
        for k in kids:
            try:
                os.kill(k, 15)
            except OSError:
                pass


def _accept_loop(s):
    while True:
        conn, _ = s.accept()
        handle(conn)      # one request at a time per process


def handle(conn):
    try:
        f = conn.makefile('rb')
        req = json.loads(f.readline())
        try:
            data = run(req['extension'], req.get('args', []), req['svg'])
            conn.sendall(struct.pack('>I', len(data)) + data)
        except Exception:
            err = traceback.format_exc().encode()
            conn.sendall(struct.pack('>I', 0xFFFFFFFF) + err)
    finally:
        conn.close()


if __name__ == '__main__':
    if sys.argv[1] == 'serve':
        serve(sys.argv[2])
    elif sys.argv[1] == 'bench':
        svg = sys.argv[2]; n = int(sys.argv[3]) if len(sys.argv) > 3 else 3
        for i in range(n):
            t = time.time(); d = run('stitch_plan_preview', [], svg); print(f'run {i + 1}: {time.time() - t:.2f} s, {len(d)} bytes', flush=True)
