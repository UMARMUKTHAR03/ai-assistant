"""Manual, one-job, public Linux CI qualification; never a serving route."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True
from backend.local_ollama_pins import PINS, pinned_catalog, pinned_show
from backend.local_ollama_profile import GIB, available_ram_bytes
from scripts import run_local

MODEL = 'qwen3:1.7b'
MANIFEST = ROOT / 'tests/fixtures/qwen3-ollama-reviewed-manifests.json'
VERSION = '0.40.26'
ARCHIVE_URL = 'https://github.com/ollama/ollama/releases/download/v0.40.26/ollama-linux-amd64.tar.zst'
ARCHIVE = (1757318934, 'af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d')
BLOB_BASE = 'https://registry.ollama.ai/v2/library/qwen3/blobs/sha256:'
BLOBS = (
    (487, '517ccaff02fe9f99718ab2f478e611aa2813c36263eeed86c2427bc122d14ad8'),
    (1359279776, '3d0b790534fe4b79525fc3692950408dca41171676ed7e21db57af5c65ef6ab6'),
    (1723, 'ae370d884f108d16e7cc8fd5259ebc5773a0afa6e078b11f4ed7e39a27e0dfc4'),
    (11338, 'd18a5cc71b84bc4af394a31116bd3932b42241de70c77d2b76d69a314ec8aa12'),
    (120, 'cff3f395ef3756ab63e58b0ad1b32bb6f802905cae1472e6a12034e4246fbbdb'),
)
MEM_CAP = 8 * GIB
EXTRACT_CAP = 6 * GIB
PORT = 11434
CASES = (
    ('en-context', [('user', 'For this conversation, remember that the parcel code is MAPLE42.'),
                   ('assistant', 'Noted.'), ('user', 'What is the parcel code? Reply with just the code.')], 'MAPLE42'),
    ('ta-context', [('user', 'ரேவதியின் குடை மஞ்சள் நிறம்.'),
                   ('assistant', 'சரி.'), ('user', 'ரேவதியின் குடையின் நிறம் என்ன? நிறத்தை மட்டும் சொல்லுங்கள்.')], 'மஞ்சள்'),
    ('en-chat', [('user', 'Choose the opposite of hot from cold, tall, and round. Reply with just the word.')], 'cold'),
    ('ta-chat', [('user', 'மகிழ்ச்சி என்ற சொல்லுக்கு இணையான சொல்லை தேர்ந்தெடு: சந்தோஷம், கோபம், பசி. ஒரு சொல்லில் பதில் கூறு.')], 'சந்தோஷம்'),
)


class Refusal(RuntimeError):
    """Safe, fixed diagnostic only."""


def read_manifest():
    raw = json.loads(MANIFEST.read_text(encoding='utf-8'))[MODEL].encode()
    m = json.loads(raw)
    rows = [m['config'], *m['layers']]
    refs = tuple((x['size'], x['digest'].removeprefix('sha256:')) for x in rows)
    if (len(raw) != 859 or hashlib.sha256(raw).hexdigest() != PINS[MODEL][0]
            or sum(n for n, _ in refs) != PINS[MODEL][1] or refs != BLOBS
            or m['schemaVersion'] != 2
            or [x['digest'] for x in m['layers'] if x['mediaType'].endswith('.license')]
               != ['sha256:' + BLOBS[3][1]]):
        raise Refusal('Reviewed model manifest or blob identity changed.')
    return raw


def allowed_url(url, *, redirect=False):
    p = urllib.parse.urlsplit(url)
    if (p.scheme != 'https' or p.username is not None or p.password is not None
            or p.port not in (None, 443) or p.fragment):
        return False
    if redirect:
        return p.hostname == 'release-assets.githubusercontent.com' and bool(p.path)
    return url == ARCHIVE_URL or url in {BLOB_BASE + digest for _, digest in BLOBS}


class PublisherRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Only the pinned GitHub archive may redirect once to GitHub's release
        # asset service. Ollama blob requests have no redirects or credentials.
        if req.full_url != ARCHIVE_URL or not allowed_url(newurl, redirect=True):
            raise Refusal('Unexpected publisher redirect.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_exact(url, path, pin):
    expected = ARCHIVE if url == ARCHIVE_URL else next((p for p in BLOBS if url == BLOB_BASE+p[1]), None)
    if not allowed_url(url) or pin != expected:
        raise Refusal('Unexpected publisher artifact.')
    size, digest = pin
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), PublisherRedirect())
    # No tokens, auth handlers, cookies or inherited proxy. GitHub's one
    # signed asset redirect is never recorded in logs.
    request = urllib.request.Request(url, headers={'Accept-Encoding': 'identity'})
    h = hashlib.sha256()
    with opener.open(request, timeout=25) as response, path.open('xb') as target:
        length = response.headers.get('Content-Length')
        if (response.status != 200 or response.headers.get('Content-Encoding', 'identity') != 'identity'
                or length is not None and length != str(size)
                or response.url != url and not (url == ARCHIVE_URL and allowed_url(response.url, redirect=True))):
            raise Refusal('Publisher response did not match the artifact contract.')
        count = 0
        while count < size:
            part = response.read(min(1024**2, size-count))
            if not part:
                raise Refusal('Publisher artifact truncated.')
            target.write(part); h.update(part); count += len(part)
        if response.read(1) or h.hexdigest() != digest:
            raise Refusal('Publisher artifact digest or length mismatch.')
    print(f'Verified publisher artifact: {size} bytes SHA256 {digest}', flush=True)


def verify_file(path, pin):
    size, digest = pin
    if not path.is_file() or path.is_symlink() or path.stat().st_size != size:
        raise Refusal('Staged artifact size/type mismatch.')
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != digest:
            raise Refusal('Staged artifact hash mismatch.')


def allow_member(member, target):
    # The archive is already verified. Constrain its unpacking as a second
    # boundary, including symlinks/hardlinks and sparse-file logical sizes.
    if len(member.name) > 512 or len(Path(member.name).parts) > 12:
        raise Refusal('Archive path exceeds limits.')
    if not (member.isfile() or member.isdir() or member.issym() or member.islnk()) or member.sparse:
        raise Refusal('Unsupported archive entry.')
    return tarfile.data_filter(member, str(target))


def unpack_archive(archive, target):
    target.mkdir()
    env = {'PATH':'/usr/bin:/bin', 'LANG':'C'}
    proc = subprocess.Popen(['/usr/bin/zstd','-M512','-dc',str(archive)],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        with tarfile.open(fileobj=proc.stdout, mode='r|') as tar:
            total = 0
            for count, member in enumerate(tar, 1):
                total += member.size
                if count > 2000 or member.size < 0 or total > EXTRACT_CAP:
                    raise Refusal('Runtime archive extraction exceeded limit.')
                tar.extract(member, target, filter=allow_member, set_attrs=True)
        if proc.wait(timeout=10) != 0:
            raise Refusal('Runtime archive decoding unsuccessful.')
    finally:
        proc.stdout.close()
        if proc.poll() is None:
            proc.kill(); proc.wait(timeout=5)
    if not (target/'bin'/'ollama').is_file() or (target/'bin'/'ollama').is_symlink():
        raise Refusal('Verified runtime archive does not have expected executable.')


def preflight(work):
    if (platform.system() != 'Linux' or platform.machine() != 'x86_64' or os.getuid() == 0
            or len(os.sched_getaffinity(0)) < 4 or not available_ram_bytes()
            or available_ram_bytes() < 7 * GIB or shutil.disk_usage(work).free < 10 * GIB
            or not Path('/usr/bin/zstd').is_file() or not hasattr(tarfile, 'data_filter')):
        raise Refusal('CI resource/runtime preflight unavailable; no acquisition started.')


def require_ci_route(work):
    if (os.environ.get('GITHUB_REPOSITORY') != 'UMARMUKTHAR03/ai-assistant'
            or os.environ.get('GITHUB_REF') != 'refs/heads/main'
            or os.environ.get('GITHUB_EVENT_NAME') != 'workflow_dispatch'
            or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted'
            or os.environ.get('RUNNER_OS') != 'Linux'
            or work.parent != Path(os.environ['RUNNER_TEMP']).resolve()
            or not work.name.startswith('chattpg-local-qa-')):
        raise Refusal('Acquisition or inference refused outside the exact authorized manual CI route.')


def prepare(work):
    preflight(work)
    raw = read_manifest()
    archive = work/'runtime.tar.zst'
    fetch_exact(ARCHIVE_URL, archive, ARCHIVE)
    unpack_archive(archive, work/'runtime')
    archive.unlink()
    blobs = work/'models'/'blobs'; blobs.mkdir(parents=True)
    for pin in BLOBS:
        fetch_exact(BLOB_BASE + pin[1], blobs/('sha256-'+pin[1]), pin)
    target = work/'models'/'manifests'/'registry.ollama.ai'/'library'/'qwen3'/'1.7b'
    target.parent.mkdir(parents=True)
    target.write_bytes(raw)
    (work/'home').mkdir()
    print('Pinned runtime/weight preparation complete. No inference submitted.', flush=True)


def read_cgroup():
    lines = Path('/proc/self/cgroup').read_text().splitlines()
    path, = [line[3:] for line in lines if line.startswith('0::')]
    return Path('/sys/fs/cgroup') / path.lstrip('/')


def require_sandbox():
    cg = read_cgroup()
    def number(name):
        return int((cg/name).read_text().strip())
    quota, period = map(int, (cg/'cpu.max').read_text().split())
    if (os.getuid() == 0 or {name for _, name in socket.if_nameindex()} != {'lo'}
            or not re.search(r'^NoNewPrivs:\s+1$', Path('/proc/self/status').read_text(), re.M)
            or number('memory.max') > MEM_CAP or number('memory.swap.max') != 0
            or number('pids.max') > 64 or period <= 0 or not 0 < quota <= 4 * period
            or not (cg/'memory.peak').is_file()
            or Path('/dev/dri').exists() or Path('/dev/nvidia0').exists()):
        raise Refusal('Private network or aggregate resource guards unavailable.')
    return cg


def request_for(case):
    _, conversation, _ = case
    return dict(model=MODEL, messages=[dict(role=role, content=content) for role,content in conversation],
                stream=False, think=False, keep_alive=0,
                options=dict(num_ctx=512, num_predict=32, num_thread=4, num_gpu=0, temperature=0))


def evaluate(case, response, elapsed):
    name, _, expected = case
    msg = response.get('message') if isinstance(response, dict) else None
    if (not isinstance(msg,dict) or not isinstance(msg.get('content'),str)
            or msg.get('role') != 'assistant' or msg.get('tool_calls')
            or response.get('model') != MODEL or response.get('done') is not True
            or response.get('done_reason') not in ('stop','length')):
        raise Refusal('Local response invalid or identity changed.')
    result = {'case':name,'pass':response['done_reason']=='stop' and msg['content'].strip().casefold()==expected.casefold(),
              'expected':expected,'actual':msg['content'][:256],'elapsed_ms':round(elapsed*1000)}
    for name in ('total_duration','load_duration','prompt_eval_count','prompt_eval_duration','eval_count','eval_duration'):
        n = response.get(name)
        if type(n) is not int or n < 0:
            raise Refusal('Local model returned missing or invalid measured metrics.')
        result[name] = n
    if not 0 < result['eval_count'] <= 32:
        raise Refusal('Local model response exceeded configured output contract.')
    return result


def infer(work):
    cg = require_sandbox()
    raw = read_manifest()
    file = work/'models'/'manifests'/'registry.ollama.ai'/'library'/'qwen3'/'1.7b'
    if file.is_symlink() or file.stat().st_size != len(raw) or file.read_bytes() != raw:
        raise Refusal('Prepared exact manifest missing.')
    for pin in BLOBS:
        verify_file(work/'models'/'blobs'/('sha256-'+pin[1]), pin)
    memory = min(available_ram_bytes() or 0, int((cg/'memory.max').read_text())-int((cg/'memory.current').read_text()))
    # Preserve the exact managed-launcher RAM gate; never override it with
    # nominal runner RAM or assume extra GPU capacity.
    if not run_local.safe_candidates({MODEL:PINS[MODEL][1]}, memory):
        raise Refusal('Actual available memory does not pass reviewed launcher model fit.')
    env = {'PATH':'/usr/bin:/bin','HOME':str(work/'home'),'LANG':'C.UTF-8',
           'OLLAMA_MODELS':str(work/'models'),'OLLAMA_HOST':f'127.0.0.1:{PORT}',
           'OLLAMA_NO_CLOUD':'1','OLLAMA_CONTEXT_LENGTH':'512','OLLAMA_NUM_PARALLEL':'1',
           'OLLAMA_MAX_LOADED_MODELS':'1','GOMAXPROCS':'4','CUDA_VISIBLE_DEVICES':'-1',
           'ROCR_VISIBLE_DEVICES':'-1','HIP_VISIBLE_DEVICES':'-1','GGML_VK_VISIBLE_DEVICES':'-1'}
    run_local.require_free_port(PORT)
    proc = subprocess.Popen([str(work/'runtime'/'bin'/'ollama'),'serve'], cwd=work,env=env,
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        run_local.wait_for_ollama(proc, PORT)
        version = run_local.ollama_json(PORT, '/api/version').get('version')
        if version != VERSION:
            raise Refusal('Pinned runtime version mismatch.')
        run_local.verify_chat_model(PORT, MODEL, memory)
        passed = 0
        for case in CASES:
            if (pinned_catalog(run_local.ollama_json(PORT, '/api/tags')) != {MODEL:PINS[MODEL][1]}
                    or not pinned_show(run_local.ollama_json(PORT, '/api/show', {'model':MODEL}))):
                raise Refusal('Local model identity or capability changed.')
            start = time.monotonic()
            response = run_local.ollama_json(PORT,'/api/chat',request_for(case),timeout=35,byte_limit=8192)
            result = evaluate(case, response, time.monotonic()-start)
            print(json.dumps(result,ensure_ascii=False),flush=True)
            passed += result['pass']
        # Cgroup charged memory includes page cache: this is not process RSS.
        peak = int((cg/'memory.peak').read_text())
        if not 0 < peak <= MEM_CAP:
            raise Refusal('Aggregate measured memory unavailable or out of bounds.')
        print(json.dumps({'scope':'actual Linux private model fixture, not native bootstrap/mobile/hosted',
                          'model':MODEL,'runtime':VERSION,'fixture_passes':passed,'fixture_count':len(CASES),
                          'cgroup_peak_charged_bytes':peak,'memory_cap_bytes':MEM_CAP,
                          'cpu_quota_cores':4}), flush=True)
        return 0 if passed == len(CASES) else 1
    finally:
        if proc.poll() is None:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=5)


def main():
    try:
        if len(sys.argv) != 3 or sys.argv[1] not in ('guard','prepare','infer'):
            raise Refusal('This is a fixed manual CI qualification, not a generic runtime.')
        work = Path(sys.argv[2]).resolve(strict=True)
        if not work.is_dir() or work.stat().st_uid != os.getuid() or work.stat().st_mode & 0o077:
            raise Refusal('Expected private job scratch directory.')
        require_ci_route(work)
        if sys.argv[1] == 'guard':
            require_sandbox()
            print('Transient non-root loopback-only resource guards verified.', flush=True)
            return 0
        if sys.argv[1] == 'prepare':
            if any(work.iterdir()):
                raise Refusal('Acquisition requires empty private job scratch.')
            prepare(work)
            return 0
        return infer(work)
    except Refusal as error:
        print(f'Qualification stopped: {error}',flush=True)
        return 1
    except Exception as error:
        # Do not print signed asset redirect URLs, raw provider/server errors,
        # environment variables or paths containing unintended context.
        print(f'Qualification stopped: {type(error).__name__}; no fallback.',flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
