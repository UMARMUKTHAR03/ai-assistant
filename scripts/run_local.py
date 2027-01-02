"""Prepare a private local ChatTPG workspace. --plan never downloads or starts anything."""
from __future__ import annotations
import argparse
import hashlib
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
from backend.local_ollama_profile import GIB, available_ram_bytes, parse_tags, safe_candidates
from backend.local_ollama_pins import PINS, pinned_catalog, pinned_show

# Conservative, rounded-up size estimates; actual installed metadata is checked.
ESTIMATED_SIZES = {f'qwen3:{tag}': int(size * GIB) for tag, size in (
    ('0.6b', .6), ('1.7b', 1.4), ('4b', 2.6), ('8b', 5.3), ('14b', 9.), ('32b', 20.))}
WHISPER_URL = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin'
WHISPER_SHA1 = '465707469ff3a37a2b9b8d8f89f2f99de7299dac'
WHISPER_MAX = 180 * 1024**2
PROJECT_HEADROOM = 4 * GIB
MODEL_HEADROOM = 2 * GIB


def choose_model(ram, disk):
    fit = {name:size for name,size in ESTIMATED_SIZES.items()
           if type(disk) is int and size + MODEL_HEADROOM <= disk}
    candidates = safe_candidates(fit, ram)
    return candidates[0][0] if candidates else None


def local_environment(ollama_port, app_port, model):
    # Inherit only OS runtime necessities, never secret keys, remote endpoints,
    # hosted flags, Python injection variables or ambient proxy configuration.
    allow = {'PATH','PATHEXT','HOME','USERPROFILE','APPDATA','LOCALAPPDATA','SYSTEMROOT',
             'WINDIR','SYSTEMDRIVE','TEMP','TMP','TMPDIR','COMSPEC','USERNAME','USER',
             'LOGNAME','LANG','LC_ALL','LC_CTYPE','DISPLAY','WAYLAND_DISPLAY',
             'XDG_RUNTIME_DIR','XDG_CONFIG_HOME','XDG_CACHE_HOME','TERM'}
    env = {key:value for key,value in os.environ.items() if key.upper() in allow}
    # Optional operator-provisioned public model directory, not a credential
    # or remote endpoint. Backend verifies every pinned asset before enabling.
    tiny_assets=os.getenv('BOT_TINYASR_ASSET_DIR')
    if tiny_assets and Path(tiny_assets).is_absolute():env['BOT_TINYASR_ASSET_DIR']=tiny_assets
    if os.getenv('BOT_BROWSER_VOICE_INSTALLER')=='1':env['BOT_BROWSER_VOICE_INSTALLER']='1'
    env.update(BOT_PROVIDER='ollama', BOT_OLLAMA_HOST='127.0.0.1', BOT_OLLAMA_PORT=str(ollama_port),
        BOT_MODELS=model, BOT_ORIGIN=f'http://127.0.0.1:{app_port}', TRANSCRIPTION_PROVIDER='local',
        WHISPER_CONCURRENCY='1', OXYGEN_WINDOWS_ESPEAK_LOCAL='1', OXYGEN_LOCAL_TEXT_BYOK='1',
        OXYGEN_LOCAL_AUDIO_BYOK='1', OLLAMA_HOST=f'127.0.0.1:{ollama_port}', OLLAMA_NO_CLOUD='1',
        OLLAMA_CONTEXT_LENGTH='4096', OLLAMA_MAX_LOADED_MODELS='1', OLLAMA_NUM_PARALLEL='1',
        OLLAMA_MODELS=str(Path.home()/'.ollama'/'models'))
    return env


def digest(path, algorithm='sha256'):
    value = hashlib.new(algorithm)
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024**2), b''):
            value.update(block)
    return value.hexdigest()


def verify_whisper(path):
    return (path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= WHISPER_MAX
            and digest(path, 'sha1') == WHISPER_SHA1)


def prepare_whisper(path):
    if verify_whisper(path): return
    if path.exists() or path.is_symlink():
        raise RuntimeError('Existing Whisper file failed integrity check; move it aside manually.')
    path.parent.mkdir(exist_ok=True)
    temp = None
    try:
        with urllib.request.urlopen(WHISPER_URL, timeout=60) as source:
            if not source.geturl().startswith('https://'):
                raise RuntimeError('Whisper download did not use HTTPS.')
            with tempfile.NamedTemporaryFile(dir=path.parent, suffix='.part', delete=False) as output:
                temp = Path(output.name)
                total = 0
                while block := source.read(1024**2):
                    total += len(block)
                    if total > WHISPER_MAX: raise RuntimeError('Whisper download exceeds expected size.')
                    output.write(block)
        if not verify_whisper(temp): raise RuntimeError('Whisper model integrity check failed.')
        if path.exists() or path.is_symlink(): raise RuntimeError('Whisper destination changed during setup.')
        temp.replace(path)
    finally:
        if temp is not None: temp.unlink(missing_ok=True)


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def require_free_port(port):
    with socket.socket() as sock:
        try: sock.bind(('127.0.0.1', port))
        except OSError as error:
            raise RuntimeError(f'Local port {port} occupied. Choose --port or stop its app.') from error


def ollama_json(port, path, payload=None, *, timeout=3, byte_limit=1048576):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        conn.request('POST' if payload else 'GET', path, body=json.dumps(payload) if payload else None,
                     headers={'Content-Type':'application/json'} if payload else {})
        response = conn.getresponse(); raw = response.read(byte_limit + 1)
        if response.status != 200 or len(raw) > byte_limit: raise RuntimeError('Local Ollama response unavailable.')
        return json.loads(raw)
    finally: conn.close()


def wait_for_ollama(process, port):
    for _ in range(60):
        if process.poll() is not None: raise RuntimeError('Managed local Ollama exited. Verify installation.')
        try:
            if isinstance(ollama_json(port, '/api/version').get('version'), str): return
        except (OSError, ValueError, RuntimeError, TypeError, AttributeError, http.client.HTTPException): pass
        time.sleep(.5)
    raise RuntimeError('Local Ollama did not become ready.')


def verify_chat_model(port, model, ram):
    catalog = pinned_catalog(ollama_json(port, '/api/tags'))
    if model not in catalog or model not in dict(safe_candidates({model:catalog.get(model)}, ram)):
        raise RuntimeError('Installed model identity, size, or available memory did not match the reviewed local profile.')
    detail = ollama_json(port, '/api/show', {'model':model})
    if not pinned_show(detail):
        raise RuntimeError('Installed model is not a verified local chat model.')


def select_installed_chat_model(port, ram):
    """Select only an already-installed, verified, conservatively fitting local model."""
    catalog = pinned_catalog(ollama_json(port, '/api/tags'))
    for name, _size in safe_candidates(catalog, ram):
        try:
            detail = ollama_json(port, '/api/show', {'model':name})
        except (OSError, ValueError, RuntimeError, TypeError, http.client.HTTPException):
            continue
        if pinned_show(detail):
            return name
    raise RuntimeError('No installed, publisher-pinned local chat model fits the RAM/runtime checks; nothing downloaded.')


# Synthetic QA only: two ordinary context-recall conversations, never input from a user.
CHAT_FIXTURES = (
    ('en', 'My box has a blue lid.', 'Noted.', 'What colour is the lid? Answer with just the colour.', 'blue'),
    ('ta', 'என் பெட்டியின் நிறம் நீலம்.', 'சரி.', 'பெட்டியின் நிறம் என்ன? நிறத்தை மட்டும் சொல்லுங்கள்.', 'நீலம்'),
)


def probe_managed_chat(port, model):
    """Probe only the dedicated no-cloud child started by the prepared launcher."""
    for language, fact, ack, question, expected in CHAT_FIXTURES:
        messages = [dict(role=role, content=content) for role, content in
                    [('user', fact), ('assistant', ack), ('user', question)]]
        # Re-check catalog identity before each request. RAM was checked before
        # startup; an already-loaded model may have reduced available RAM.
        if model not in pinned_catalog(ollama_json(port, '/api/tags')):
            raise RuntimeError('Prepared model identity changed. No further prompt sent.')
        response = ollama_json(port, '/api/chat',
            dict(model=model, messages=messages, stream=False, think=False, keep_alive=0,
                 options=dict(num_ctx=512, num_predict=24, temperature=0)),
            timeout=45, byte_limit=8192)
        msg = response.get('message') if isinstance(response, dict) else None
        content = msg.get('content') if isinstance(msg, dict) else None
        if (not isinstance(content, str) or msg.get('role') != 'assistant'
                or response.get('model') != model or response.get('done') is not True
                or response.get('done_reason') != 'stop' or msg.get('tool_calls')
                or content.strip().casefold() != expected):
            raise RuntimeError(f'{language} synthetic recall did not match; no fallback or retry.')
        print(f'{language}: exact synthetic recall passed.', flush=True)


def checked_run(command, *, env, timeout=None):
    subprocess.run([str(v) for v in command], cwd=ROOT, env=env, check=True, timeout=timeout)


def dependency_python():
    return ROOT/'.venv'/('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def dependencies_prepared():
    marker = ROOT/'.venv'/'chattpg-requirements.sha256'
    try:
        return (dependency_python().is_file() and marker.is_file() and
                marker.read_text(encoding='ascii').strip() == digest(ROOT/'requirements.txt'))
    except (OSError,UnicodeError): return False


def prepare_dependencies(env):
    python = dependency_python()
    if not python.is_file(): checked_run([sys.executable,'-m','venv',ROOT/'.venv'],env=env,timeout=180)
    if not dependencies_prepared():
        checked_run([python,'-m','pip','--isolated','install','-r',ROOT/'requirements.txt'],env=env,timeout=1800)
        checked_run([python,'-m','playwright','install','chromium'],env=env,timeout=1800)
        (ROOT/'.venv'/'chattpg-requirements.sha256').write_text(digest(ROOT/'requirements.txt'),encoding='ascii')
    check_dependencies(python, env)
    return python


def check_dependencies(python, env):
    checked_run([python,'-c','import app, webrtcvad, pywhispercpp, espeakng_loader'],env=env,timeout=60)


def plan():
    ram=available_ram_bytes(); disk=shutil.disk_usage(Path.home()).free; proj=shutil.disk_usage(ROOT).free
    same_disk=ROOT.stat().st_dev==Path.home().stat().st_dev
    model=choose_model(ram,max(0,disk-PROJECT_HEADROOM) if same_disk else disk)
    return {'model':model,'available_ram_gib':round(ram/GIB,2) if ram else None,
            'model_disk_gib':round(disk/GIB,2),'project_disk_gib':round(proj/GIB,2),
            'expected_manifest_sha256':PINS[model][0] if model else None,
            'expected_manifest_bytes':PINS[model][1] if model else None,
            'estimated_weight_gib':round(ESTIMATED_SIZES[model]/GIB,2) if model else None,
            'project_disk_ok':proj>=PROJECT_HEADROOM,'python_supported':sys.version_info[:2]==(3,12),
            'ollama_installed':bool(shutil.which('ollama')),'native_platform':sys.platform.startswith(('win','linux'))}


def ask_setup(yes):
    return yes or (sys.stdin.isatty() and input('Proceed with local project downloads? [y/N] ').strip().lower() in ('y','yes'))


def cached_model_hint(model):
    # Hint only; actual metadata is mandatory and missing weights require consent.
    return (Path.home()/'.ollama'/'models'/'manifests'/'registry.ollama.ai'/'library'/'qwen3'/model.split(':',1)[1]).is_file()


def preflight_speech(python, model, whisper, env):
    result=subprocess.run([str(python),str(ROOT/'scripts'/'local_readiness.py'),'--model',model,
        '--whisper-model',str(whisper),'--probe-ollama','--probe-local-speech','--json'],
        cwd=ROOT,env=env,timeout=90,capture_output=True,text=True)
    rows=json.loads(result.stdout)
    required={'Local account origin','Local chat route','Ollama weights','Local dictation'}
    if required-{r['check'] for r in rows if r['state'] in ('ok','configured')}:
        raise RuntimeError('Required local chat/dictation readiness failed. See scripts/local_readiness.py.')
    for row in rows: print(f"{row['check']}: {row['state']}. {row['note']}",flush=True)
    if any(row['state']=='unavailable' for row in rows if 'speech synthesis' in row['check']):
        print('Some local voice languages unavailable. Chat/dictation remain usable; no cloud fallback.',flush=True)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan',action='store_true',help='Read-only hardware plan; no network')
    p.add_argument('--yes',action='store_true',help='Approve project/model downloads; no system install')
    p.add_argument('--no-downloads','--offline-ready',dest='no_downloads',action='store_true',
                   help='Prepared local setup only: refuse downloads, choose a verified installed chat model')
    p.add_argument('--probe-local-chat', action='store_true', help='Prepared no-download setup only: run fixed English/Tamil chat checks, then stop')
    p.add_argument('--port',type=int,default=8000)
    args=p.parse_args(argv)
    if args.probe_local_chat and (not args.no_downloads or args.plan):
        p.error('--probe-local-chat requires --no-downloads and cannot be combined with --plan')
    if not 1024<=args.port<=65535: p.error('--port must be between 1024 and 65535')
    report=plan(); print(json.dumps(report,indent=2),flush=True)
    if args.plan: return 0
    if os.getenv('BOT_HOSTED') == '1' or os.getenv('RENDER') or os.getenv('OXYGEN_UNIFIED_ENTRY'):
        raise RuntimeError('Use only in a private local clone, not hosted deployment.')
    if not report['native_platform']: raise RuntimeError('Native Windows/Linux only; see Docker Compose for macOS.')
    if not report['python_supported'] or not report['ollama_installed']:
        raise RuntimeError('Install official Python 3.12 and Ollama first. No automated system install.')
    model=report['model']
    whisper=ROOT/'models'/'ggml-base.bin'; consent=args.yes
    if args.no_downloads:
        # Free disk estimates for *new* weights must not force another download
        # or prevent use of a smaller, already-installed model on a prepared PC.
        if not dependencies_prepared() or not verify_whisper(whisper):
            raise RuntimeError('Prepared project dependencies or verified Whisper Base are missing. Run normal setup online first; nothing downloaded.')
        if shutil.disk_usage(ROOT).free < 512 * 1024**2:
            raise RuntimeError('Leave at least 512 MiB free for local workspace data.')
        print('No-download mode: inspect installed local chat models only. Keep online research off and use installed local voices for offline use.',flush=True)
    else:
        if not model or not report['project_disk_ok']:
            raise RuntimeError('Insufficient measured RAM/disk. Close other apps or use a supported setup.')
        if not (dependencies_prepared() and verify_whisper(whisper) and cached_model_hint(model)):
            print('Setup may download project dependencies, Chromium, Whisper Base and chosen Ollama weights (several GB). Local synthetic voices enabled; no cloud API/subscription.',flush=True)
            consent=ask_setup(consent)
            if not consent:
                print('Setup declined; nothing installed or started.'); return 2
    require_free_port(args.port)
    port=free_port(); env=local_environment(port,args.port,model or 'qwen3:0.6b')
    if args.no_downloads:
        # Do not call dependency or model download helpers on this path, even
        # when --yes was also supplied. Import checks have no installation step.
        python=dependency_python()
        check_dependencies(python,env)
    else:
        python=prepare_dependencies(env); prepare_whisper(whisper)
    executable=shutil.which('ollama')
    process=subprocess.Popen([executable,'serve'],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        wait_for_ollama(process,port)
        if args.no_downloads:
            model=select_installed_chat_model(port,available_ram_bytes())
            env=local_environment(port,args.port,model)
            env['CHATTPG_OFFLINE_RESEARCH']='1'
        elif model not in parse_tags(ollama_json(port,'/api/tags')):
            if not ask_setup(consent): print('Model download declined; no app started.'); return 2
            checked_run([executable,'pull',model],env=env,timeout=7200)
        verify_chat_model(port,model,available_ram_bytes())
        if args.probe_local_chat:
            probe_managed_chat(port,model)
            return 0
        preflight_speech(python,model,whisper,env)
        print(f'Local model: {model}. Open http://127.0.0.1:{args.port}/; Ctrl+C stops.',flush=True)
        checked_run([python,ROOT/'app.py','--accounts','--host','127.0.0.1','--port',args.port,
                     '--model',model,'--whisper-model',whisper],env=env)
    finally:
        if process.poll() is None:
            process.terminate()
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=5)
    return 0


if __name__=='__main__':
    try: raise SystemExit(main())
    except KeyboardInterrupt: raise SystemExit(130)
    except (RuntimeError,OSError,ValueError,subprocess.SubprocessError) as error:
        print(f'Local setup stopped: {error if isinstance(error,RuntimeError) else type(error).__name__}. See docs/LOCAL_RUNTIME.md.',file=sys.stderr)
        raise SystemExit(1)
