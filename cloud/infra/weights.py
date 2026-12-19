"""Install pinned model artifacts, resume interrupted downloads and verify sizes and repository digests."""
import concurrent.futures,hashlib,subprocess,os,json,time,urllib.request
from pathlib import Path
os.umask(0o077)
dest=Path('/srv/agrobot/models')
models={
 '4B':'bc640142c66e1fdd12af0bd68f40445458f3869b',
 '14B':'530227a7d994db8eca5ab5ced2fb692b614357fd',
 '32B':'938a7432affaec9157f883a87164e2646ae17555',
 'whisper':'edaa852ec7e145841d8ffdb056a99866b5f0a478'}
def fetch(which):
    rev=models[which]
    whisper=which=='whisper'
    repo='Systran/faster-whisper-large-v3' if whisper else f'Qwen/Qwen3-{which}-GGUF'
    prefix=dest/'whisper-large-v3' if whisper else dest
    prefix.mkdir(exist_ok=True)
    names=['config.json','preprocessor_config.json','tokenizer.json','vocabulary.json','model.bin'] if whisper else [f'Qwen3-{which}-Q4_K_M.gguf']
    url=f'https://huggingface.co/api/models/{repo}/revision/{rev}?blobs=true'
    data=json.load(urllib.request.urlopen(url,timeout=40))
    assert data['sha']==rev
    manifest={}
    for name in names:
        item=next(i for i in data['siblings'] if i['rfilename']==name)
        size=item['size']
        out=prefix/name
        expected=item.get('lfs',{}).get('sha256')
        if which=='4B': assert expected=='7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5'
        tmp=out.with_suffix(out.suffix+'.part')
        if not out.exists():
            for n in range(5):
                if tmp.exists() and tmp.stat().st_size==size:break
                print('fetching',name,size,'attempt',n+1,flush=True)
                ret=subprocess.run(['curl','-fsSL','--proto','=https','--proto-redir','=https','--connect-timeout','20','--speed-time','60','--speed-limit','4096','--retry','2','--retry-delay','4','-C','-','-o',str(tmp),f'https://huggingface.co/{repo}/resolve/{rev}/{name}?download=true&attempt={int(time.time())}'])
                if ret.returncode==0:break
                time.sleep(3)
        f=out if out.exists() else tmp
        if not f.is_file() or f.stat().st_size!=size:raise ValueError(name+' truncated')
        with f.open('rb') as stream: sha=hashlib.file_digest(stream,'sha256').hexdigest()
        if expected:
            assert sha==expected,name
        else:
            assert hashlib.sha1(f'blob {size}\0'.encode()+f.read_bytes()).hexdigest()==item['blobId'],name
        if f==tmp:os.replace(tmp,out)
        manifest[name]={'sha256':sha,'bytes':size,'source':repo,'revision':rev}
        print('verified',name,sha,flush=True)
    (dest/(which+'.json')).write_text(json.dumps(manifest,indent=2)+'\n')
with concurrent.futures.ThreadPoolExecutor(4) as pool:
    jobs=[pool.submit(fetch,n) for n in models]
    for j in concurrent.futures.as_completed(jobs):j.result()
