"""Isolate model execution and verify local model files for the installed studio."""
from pathlib import Path
import hashlib
import subprocess

BASE = Path('/srv/agrobot')
SPRINT = BASE / 'sprint-20261220'
MODEL_SHA256 = """
7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5  models/Qwen3-4B-Q4_K_M.gguf
69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1  models/whisper-large-v3/model.bin
7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711  models/whisper-large-v3/preprocessor_config.json
a9306624f5ec14270a014b647e5c316b6e03a662c369758d1b90697a7b0655b9  models/whisper-large-v3/config.json
6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca  models/whisper-large-v3/tokenizer.json
c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1  models/whisper-large-v3/vocabulary.json
4b728cb782e535c3042df35a7f29c08a720e72ceb3ad681d5bc786db4011fadd  voice/ru_RU-irina-medium.onnx
f525573fbc96f2f8c07cb4a1299496bd1aee3b807c81a27f408a6a282310491f  voice/ru_RU-irina-medium.onnx.json
9ed9941bac7373f2ec1be36627e0e71a349a59ca5522d4363fd50701db05193a  sprint-20261220/voices/ru_RU-dmitri-medium.onnx
c3741c9c1558fc38e902fd80d39155c32a7d019d7d17e3a43eac66b7bd3fbe09  sprint-20261220/voices/ru_RU-dmitri-medium.onnx.json
"""
MODELS = {name: digest for digest, name in (line.split() for line in MODEL_SHA256.strip().splitlines())}


def require(ok):
    if not ok:
        raise ValueError('verification')


def runtime(work):
    site = BASE / 'venv/lib/python3.11/site-packages'
    libs = [site / 'nvidia' / x / 'lib' for x in ('cublas', 'cudnn', 'cuda_runtime', 'cuda_nvrtc')]
    libs += [site / 'llama_cpp/lib', SPRINT / 'browser-deps/usr/lib/x86_64-linux-gnu']
    args = ['/usr/bin/bwrap', '--unshare-all', '--unshare-user', '--disable-userns',
            '--die-with-parent', '--new-session', '--cap-drop', 'ALL', '--clearenv',
            '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
            '--symlink', 'usr/lib64', '/lib64', '--ro-bind', '/etc/ld.so.cache', '/etc/ld.so.cache',
            '--proc', '/proc', '--dev', '/dev', '--ro-bind', '/sys', '/sys',
            '--size', '2147483648', '--tmpfs', '/tmp',
            '--size', '536870912', '--tmpfs', '/dev/shm']
    env = dict(PATH='/usr/bin:/bin', LANG='C.UTF-8', HOME='/tmp', TMPDIR='/tmp',
               XDG_CACHE_HOME='/tmp/cache', XDG_RUNTIME_DIR='/tmp', PYTHONDONTWRITEBYTECODE='1',
               HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', OPENBLAS_NUM_THREADS='1',
               OMP_NUM_THREADS='6', CUDA_VISIBLE_DEVICES='0', LD_LIBRARY_PATH=':'.join(map(str, libs)))
    for k, v in env.items():
        args.extend(('--setenv', k, v))
    for directory in (SPRINT / 'web', BASE / 'venv', BASE / 'voice/synth',
                      BASE / '.local/share/uv/python', libs[-1]):
        require(directory.resolve(strict=True) == directory)
        args.extend(('--ro-bind', directory, directory))
    for device in ('nvidia0', 'nvidiactl', 'nvidia-uvm', 'nvidia-uvm-tools'):
        path = Path('/dev') / device
        if path.is_char_device():
            args.extend(('--dev-bind', path, path))
    subprocess.run(['/usr/bin/sha256sum', '--status', '-c', 'infra/avx2.sha256'], cwd=BASE, check=True,
                   stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    for target in (site / 'llama_cpp/lib').glob('libggml-cpu.so*'):
        if not target.is_symlink() and target.is_file():
            args.extend(('--ro-bind', BASE / 'lib/avx2/libggml-cpu.so.1.0.0', target))
    for name in MODELS:
        path = BASE / name
        args.extend(('--ro-bind', path, path))
    return args + ['--ro-bind', work / 'agrobot', '/src/agrobot',
                   '--ro-bind', work / 'engine.py', '/opt/engine.py',
                   '--bind', work / 'run', '/ipc', '--chdir', '/src', '--remount-ro', '/', '--',
                   SPRINT / 'web/bin/python', '-IB', '/opt/engine.py']


def verify_models():
    for name, digest in MODELS.items():
        path = BASE / name
        require(path.resolve(strict=True) == path and path.is_file())
        h = hashlib.sha256()
        with path.open('rb') as f:
            while block := f.read(4 << 20):
                h.update(block)
        require(h.hexdigest() == digest)
