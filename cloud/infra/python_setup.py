from pathlib import Path
import urllib.request,zipfile,hashlib,os,subprocess,io,json
os.umask(0o077)
home=Path('/srv/agrobot')
wheel=next(item for item in json.load(urllib.request.urlopen('https://pypi.org/pypi/uv/0.14.0/json',timeout=30))['urls'] if item['filename'].endswith('x86_64.whl') and 'manylinux' in item['filename'])
raw=urllib.request.urlopen(wheel['url'],timeout=90).read()
assert hashlib.sha256(raw).hexdigest()==wheel['digests']['sha256']
with zipfile.ZipFile(io.BytesIO(raw)) as z:
    uv=home/'bin/uv'
    uv.write_bytes(z.read(next(n for n in z.namelist() if n.endswith('/uv'))))
    uv.chmod(0o700)
subprocess.run([uv,'venv','--python','3.11.17',home/'venv'],check=True)
subprocess.run([uv,'pip','install','--python',home/'venv/bin/python','phonenumberslite==9.0.45','PyYAML==6.0.5','numpy==2.4.6','diskcache==5.6.4','jinja2==3.1.6','typing_extensions==4.16.0','faster-whisper','nvidia-cublas-cu12','nvidia-cudnn-cu12','nvidia-cuda-runtime-cu12','nvidia-cuda-nvrtc-cu12'],check=True)
