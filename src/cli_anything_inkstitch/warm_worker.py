"""A warm Ink/Stitch: import Ink/Stitch (from source, v3.3.0) ONCE and run its extensions in-process, so each editor
render skips the ~1.1-1.5 s process start + imports. Bodo 2026-11-21 for Bob's stitch editor (msg 2925).

  python warm_worker.py serve SOCKET          # line-delimited JSON over a unix socket
  python warm_worker.py serve tcp:HOST:PORT   # same protocol over TCP (Tailscale only); needs INKSTITCH_WARM_TOKEN,
                                              # and each request then carries "token" and the SVG itself ("svg_text")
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


# ---------- parallel element stitching ------------------------------------------------------------------------------
# Bob 2026-11-27: "support multi-threading on more cores". Ink/Stitch is pure Python (the GIL rules out threads), but
# every element's stitches land in Ink/Stitch's own on-disk cache (diskcache/SQLite, safe across processes). So before
# the normal, serial elements_to_stitch_groups runs, the elements it would have to compute are computed in forked
# processes, wave by wave, and written to that cache; the serial pass then only reads, so the plan is exactly the one
# the serial code would make. A wave holds every missing element whose inputs are known: an element that starts from
# the previous element's last stitch waits until that one is done; next_element enters the key as XML, known upfront.
import multiprocessing as _mp  # noqa: E402
from lib.extensions.base import InkstitchExtension as _IE  # noqa: E402
_serial_e2sg = _IE.elements_to_stitch_groups
_PAR = {'elements': None, 'prev': None, 'nexts': None}


def _par_workers():
    # OFF unless INKSTITCH_WARM_PARALLEL is set (N processes, or 0 = all usable cores). 2026-11-27 bench on the
    # irish-shoes design: 198 of 212 elements start from the previous element's last stitch, so every changed
    # element blocks the cache lookups after it and the waves degrade to the serial chain (no gain: 104 s vs 106 s).
    v = os.environ.get('INKSTITCH_WARM_PARALLEL')
    if v is None:
        return 1
    n = int(v or 0)
    if n <= 0:
        try:
            n = len(os.sched_getaffinity(0))
        except AttributeError:
            n = os.cpu_count() or 1
    return max(1, n)


def _child_init():
    import lib.utils.cache as _c          # a fresh SQLite connection per process, never one inherited across fork
    setattr(_c, '__stitch_plan_cache', None)


def _child_embroider(i):
    el = _PAR['elements'][i]
    try:
        el.embroider(_PAR['prev'][i], _PAR['nexts'][i])
        return True
    except BaseException:
        return False


def _last_group(results, i):
    for j in range(i - 1, -1, -1):
        if results[j]:
            return results[j][-1]
    return None


def _parallel_e2sg(self, elements):
    n = len(elements)
    workers = _par_workers()
    if n < 2 or workers < 2:
        return _serial_e2sg(self, elements)
    nexts = list(elements[1:]) + [None]
    results = [None] * n
    try:
        while True:
            missing, prev = [], [None] * n
            for i, el in enumerate(elements):
                if results[i] is not None:
                    continue
                if el.uses_previous_stitch() and any(results[j] is None for j in range(i)):
                    continue                                    # its start depends on an element not done yet
                lg = _last_group(results, i)
                prev[i] = lg
                got = el._load_cached_stitch_groups(lg.stitches[-1] if lg else None, nexts[i])
                if got:
                    results[i] = got
                else:
                    missing.append(i)
            if not missing:
                break
            if len(missing) == 1:                               # a chain link: compute it here, then sweep again
                i = missing[0]
                elements[i].embroider(prev[i], nexts[i])
                lg = prev[i]
                got = elements[i]._load_cached_stitch_groups(lg.stitches[-1] if lg else None, nexts[i])
                if not got:
                    break
                results[i] = got
                continue
            _PAR.update(elements=elements, prev=prev, nexts=nexts)
            with _mp.get_context('fork').Pool(min(workers, len(missing)), initializer=_child_init) as pool:
                ok = pool.map(_child_embroider, missing, chunksize=1)
            _child_init()                                       # reopen the cache in this process too
            if not any(ok):
                break
            # what the children computed is now cached: the next sweep picks it up (and unblocks dependents)
            done_any = False
            for i in missing:
                lg = prev[i]
                got = elements[i]._load_cached_stitch_groups(lg.stitches[-1] if lg else None, nexts[i])
                if got:
                    results[i] = got
                    done_any = True
            if not done_any:
                break                                           # nothing cacheable (cache off?): serial fallback
    except Exception:
        traceback.print_exc()
    finally:
        _PAR.update(elements=None, prev=None, nexts=None)
    return _serial_e2sg(self, elements)                         # all cache hits now, or the honest serial compute


if _par_workers() > 1:                                          # INKSTITCH_WARM_PARALLEL=1 turns it off
    _IE.elements_to_stitch_groups = _parallel_e2sg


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
    parallel engine passes (plan + cut moves) run side by side instead of queueing behind one lock.
    `tcp:HOST:PORT` serves over TCP instead (Bob 2026-11-27: run the engine on the MS-01, ~2.5x faster per core than
    the web server); TCP requires INKSTITCH_WARM_TOKEN and a matching "token" in every request."""
    if path.startswith('tcp:'):
        if not os.environ.get('INKSTITCH_WARM_TOKEN'):
            sys.exit('serve tcp: set INKSTITCH_WARM_TOKEN')
        host, port = path[4:].rsplit(':', 1)
        s = socket.socket(socket.AF_INET); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, int(port))); s.listen(16)
    else:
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
    import hmac, tempfile
    try:
        f = conn.makefile('rb')
        req = json.loads(f.readline())
        want = os.environ.get('INKSTITCH_WARM_TOKEN')
        if conn.family == socket.AF_INET and not (want and hmac.compare_digest(str(req.get('token', '')), want)):
            conn.sendall(struct.pack('>I', 0xFFFFFFFF) + b'bad token')
            return
        try:
            if 'svg_text' in req:
                # remote caller: the SVG comes in the request (its path means nothing on this machine)
                with tempfile.TemporaryDirectory(prefix='warm-') as td:
                    svg = os.path.join(td, os.path.basename(req.get('svg') or 'design.svg') or 'design.svg')
                    with open(svg, 'w', encoding='utf-8') as fh:
                        fh.write(req['svg_text'])
                    data = run(req['extension'], req.get('args', []), svg)
            else:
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
