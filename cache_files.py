"""Remove only files owned by a finished Luma download. Never walk a directory tree."""
import hashlib,os,re,stat,time
from contextlib import contextmanager,ExitStack
from pathlib import Path

MARKER='.completed-v25'
def cache_key(ident,signature):
    return hashlib.sha256((ident+signature).encode()).hexdigest()[:32]

@contextmanager
def lease(key):
    """Use the same cross-process exclusion for downloads and delayed cleanup."""
    if os.name!='nt':
        yield True
        return
    import ctypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.restype=ctypes.c_void_p
    kernel.CreateMutexW.argtypes=(ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p)
    kernel.CloseHandle.argtypes=(ctypes.c_void_p,)
    lock=kernel.CreateMutexW(None,False,'Local\\LumaJob_'+key)
    exists=ctypes.get_last_error()==183
    try:yield bool(lock) and not exists
    finally:
        if lock:kernel.CloseHandle(lock)

def ordinary(path,directory=False):
    info=path.lstat()
    if getattr(info,'st_file_attributes',0)&1024:return False
    if directory:return stat.S_ISDIR(info.st_mode)
    return stat.S_ISREG(info.st_mode) and info.st_nlink==1

def require_regular(path):
    try:
        if ordinary(path):return True
    except FileNotFoundError:return False
    raise OSError('发现链接、多重硬链接或非常规文件，已停止写入')

def check_tree(cache):
    for path in (cache.parent,cache):
        if not ordinary(path,True):raise OSError('缓存目录不能是链接')

@contextmanager
def pin_directory(path):
    if not ordinary(path,True):raise OSError('缓存目录不能是链接')
    if os.name!='nt':
        yield
        return
    # Pin the directory without FILE_SHARE_DELETE during an active download.
    import ctypes as c
    from ctypes import wintypes as w
    kernel=c.WinDLL('kernel32',use_last_error=True)
    create=kernel.CreateFileW
    create.argtypes=(w.LPCWSTR,w.DWORD,w.DWORD,c.c_void_p,w.DWORD,w.DWORD,w.HANDLE)
    create.restype=w.HANDLE
    kernel.CloseHandle.argtypes=(w.HANDLE,)
    handle=create(str(path),0x80,3,None,3,0x02200000,None)
    if handle==c.c_void_p(-1).value:raise c.WinError(c.get_last_error())
    try:
        if not ordinary(path,True):raise OSError('缓存目录不能是链接')
        yield
    finally:kernel.CloseHandle(handle)

@contextmanager
def secure_tree(cache):
    cache.parent.parent.mkdir(parents=True,exist_ok=True)
    with ExitStack() as stack:
        for folder in (cache.parent,cache):
            folder.mkdir(exist_ok=True)
            stack.enter_context(pin_directory(folder))
        yield

@contextmanager
def writer(path,mode):
    """Validate the opened object before truncating or appending any bytes."""
    if mode not in ('wb','ab','a'):raise ValueError(mode)
    flags=os.O_WRONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0)
    if mode.startswith('a'):flags|=os.O_APPEND
    if not require_regular(path):flags|=os.O_CREAT|os.O_EXCL
    fd=os.open(path,flags,0o600)
    try:
        info=os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or
            not require_regular(path) or not os.path.samestat(info,path.lstat())):
            raise OSError('写入前文件已改变')
        if mode=='wb':os.ftruncate(fd,0)
        with os.fdopen(fd,mode,encoding='ascii' if mode=='a' else None,closefd=False) as stream:
            yield stream
    finally:os.close(fd)

def verified_cache(directory,key,count,output):
    root=Path(directory)
    dest=Path(output)
    if not root.is_absolute() or not re.fullmatch('[0-9a-f]{32}',key) or count<1:return
    if dest.parent!=root or dest.suffix.lower()!='.mp4' or not ordinary(dest) or dest.stat().st_size<1024:return
    parent=root/'.LumaParts'
    cache=parent/key
    if not ordinary(parent,True) or not ordinary(cache,True):return
    if cache.resolve(strict=True)!=root.resolve(strict=True)/'.LumaParts'/key:return
    return cache

def fingerprint(output,count):
    p=Path(output);s=p.stat()
    return hashlib.sha256(repr((p.name,s.st_size,s.st_mtime_ns,count)).encode()).digest()

def mark_completed(directory,key,count,output):
    # Only a digest is stored. It allows deferred cleanup to survive a restart.
    try:
        cache=verified_cache(directory,key,count,output)
        if cache:
            with (cache/MARKER).open('xb') as f:f.write(fingerprint(output,count))
            return True
    except OSError:pass
    return False

def forget_marker(cache):
    marker=cache/MARKER
    try:
        if ordinary(marker) and marker.stat().st_size==32:marker.unlink()
    except FileNotFoundError:pass

def part_file(name,count):
    if name in ('checks.jsonl','ffmpeg.log'):return True
    if re.fullmatch(r'merge-[a-f0-9]{12}\.tmp',name):return True
    m=re.fullmatch(r'(\d{6,10})\.(part|writing)',name,re.ASCII)
    return bool(m and int(m[1])<count and m[1]==f'{int(m[1]):06d}')

def remove_file(path):
    try:
        if not ordinary(path):return False
        path.unlink()
        return True
    except FileNotFoundError:return True
    except OSError:return False

def clear_scratch(folder):
    if not ordinary(folder,True):return False
    ok=True
    for file in folder.iterdir():
        if re.fullmatch(r'run[0-9]+\.ts|runs\.txt',file.name):
            ok=remove_file(file) and ok
    try:folder.rmdir()
    except OSError:pass  # Leave unrelated files and the directory containing them.
    return ok

def clear_completed(directory,key,count,output):
    """Called under the job lease, only after MP4 validation and final rename."""
    for delay in (0,.14,.45):
        if delay:time.sleep(delay)
        try:
            cache=verified_cache(directory,key,count,output)
            if not cache:return False
            ok=True
            for path in list(cache.iterdir()):
                if part_file(path.name,count):ok=remove_file(path) and ok
                elif re.fullmatch('luma-[a-z0-9_]{8}',path.name):ok=clear_scratch(path) and ok
            if not ok:continue
            forget_marker(cache)
            try:cache.rmdir()
            except OSError:pass
            return True
        except OSError:continue
    return False

def retry_completed(directory,key,count,output):
    """Never clean a newly started transfer, a removed MP4 or an old unmarked cache."""
    try:
        marker=Path(directory)/'.LumaParts'/key/MARKER
        if not marker.is_file():return
        with lease(key) as acquired:
            if not acquired:return
            cache=verified_cache(directory,key,count,output)
            if (cache and ordinary(marker) and marker.stat().st_size==32 and
                    marker.read_bytes()==fingerprint(output,count)):
                return clear_completed(directory,key,count,output)
    except OSError:pass

