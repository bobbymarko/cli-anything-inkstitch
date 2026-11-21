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

# ---------- in-memory cache-key memo -------------------------------------------------------------------------------
# Ink/Stitch already caches each element's stitches on disk, keyed by a hash of everything that shapes them; on a big
# design computing those keys (re-parsing every path, style and param) is the biggest per-render cost left. The memo
# remembers the key for an element whose own XML, and the rest of the document around it, are unchanged since the
# last render. Anything outside plain shapes (defs, groups, commands, markers, metadata) is folded into one document
# "context" hash, so a change there drops every memo entry: a full, honest recompute.
import hashlib  # noqa: E402
from lxml import etree as _etree  # noqa: E402
from lib.elements.element import EmbroideryElement as _EE  # noqa: E402
_KEY_MEMO = {}
_CTX = {'doc': None, 'hash': None}
_SHAPES = {'path', 'rect', 'circle', 'ellipse', 'line', 'polygon', 'polyline'}


def _plain_shape(el):
    tag = _etree.QName(el).localname if isinstance(el.tag, str) else ''
    if tag not in _SHAPES:
        return False
    attrs = ' '.join(f'{k}={v}' for k, v in el.attrib.items())
    return 'marker' not in attrs and 'connector' not in attrs and 'command' not in attrs and el.getparent() is not None \
        and _etree.QName(el.getparent()).localname not in ('defs', 'symbol', 'clipPath', 'mask', 'pattern', 'marker')


def _context_hash(root):
    if _CTX['doc'] is root:
        return _CTX['hash']
    copy = _etree.fromstring(_etree.tostring(root))
    for el in list(copy.iter()):
        if _plain_shape(el):
            keep = el.get('id')
            el.attrib.clear(); el.text = None
            for c in list(el):
                el.remove(c)
            if keep:
                el.set('id', keep)
    h = hashlib.sha1(_etree.tostring(copy)).hexdigest()
    _CTX.update(doc=root, hash=h)
    return h


_orig_key = _EE.get_cache_key


def _memo_key(self, previous_stitch, next_element):
    try:
        root = self.node.getroottree().getroot()
        fp = (_context_hash(root), hashlib.sha1(_etree.tostring(self.node)).hexdigest(), repr(previous_stitch),
              None if next_element is None else hashlib.sha1(_etree.tostring(next_element.node)).hexdigest(),
              self.__class__.__name__)
    except Exception:
        return _orig_key(self, previous_stitch, next_element)
    k = _KEY_MEMO.get(fp)
    if k is None:
        k = _orig_key(self, previous_stitch, next_element)
        if len(_KEY_MEMO) > 20000:
            _KEY_MEMO.clear()
        _KEY_MEMO[fp] = k
    return k


if os.environ.get('INKSTITCH_WARM_MEMO', '1') == '1':
    _EE.get_cache_key = _memo_key


class _Keep(io.BytesIO):
    """stdout capture that survives an extension closing sys.stdout"""
    def close(self):
        pass


def _editor_plan_class():
    """stitch_plan_preview + the machine command stream (csv) from ONE stitch plan: the editor needs both after every
    edit (the plan SVG for drawing, the commands for which needle-up moves are trims), and computing the plan twice
    was half of each /stitches call. Output: 4-byte length + plan SVG, then the csv bytes."""
    import tempfile
    from lib.extensions.stitch_plan_preview import StitchPlanPreview
    from lib.stitch_plan import stitch_groups_to_stitch_plan as _sg2sp
    from lib.output import write_embroidery_file
    from lib.threads import ThreadCatalog
    import lib.extensions.stitch_plan_preview as spp

    class EditorPlan(StitchPlanPreview):
        def effect(self):
            captured = {}

            def capture(*a, **k):
                plan = _sg2sp(*a, **k); captured['plan'] = plan; return plan
            saved = spp.stitch_groups_to_stitch_plan
            spp.stitch_groups_to_stitch_plan = capture
            try:
                StitchPlanPreview.effect(self)
            finally:
                spp.stitch_groups_to_stitch_plan = saved
            plan = captured.get('plan')
            csv = b''
            if plan is not None:
                csv = _command_lines(plan, self.document.getroot(), self.metadata)
            self._editor_csv = csv
    return EditorPlan


def _command_lines(plan, svg, metadata):
    """The machine command stream Ink/Stitch's csv output would list, without formatting a 1.5 MB csv: the same
    pattern build and pystitch encode as lib/output.write_embroidery_file for '.csv', captured before the writer.
    Lines look like the csv's command rows ('"*","<i>","<NAME>"'), which is all the editor reads."""
    import pystitch
    import lib.output as out
    from pystitch.EmbPattern import EmbPattern
    from pystitch.EmbFunctions import get_common_name_dictionary, COMMAND_MASK
    from lib.threads import ThreadCatalog
    ThreadCatalog().match_and_apply_palette(plan, metadata['thread-palette'])
    captured = {}

    class _Capture:
        @staticmethod
        def write(pattern, f, settings=None):
            captured['p'] = pattern
    real_write = pystitch.write

    def fake_write(pattern, file_path, settings=None):
        EmbPattern.write_embroidery(_Capture, pattern, file_path, settings)
    pystitch.write = fake_write
    try:
        out.write_embroidery_file('plan.csv', plan, svg, {'rotate': metadata.get('rotate_on_export', 0)})
    finally:
        pystitch.write = real_write
    from pystitch.CsvWriter import decoded_name      # exactly the csv's names ('COLOR_CHANGE t1', ...)
    names = get_common_name_dictionary()
    return '\n'.join(f'"*","{i}","{decoded_name(names, c)}"'
                      for i, (x, y, c) in enumerate(captured['p'].stitches)).encode()


def run(extension, args, svg):
    if extension == 'editor_plan':
        cls = _editor_plan_class()
        out = io.BytesIO()
        with LOCK:
            ext = cls()
            try:
                ext.run(args=list(args) + [svg], output=out)
            except SystemExit:
                pass
        plan = out.getvalue(); csv = getattr(ext, '_editor_csv', b'')
        return struct.pack('>I', len(plan)) + plan + csv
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
