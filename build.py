"""Run in a clean Python 3.11 x64 Windows virtual environment with Tcl/Tk."""
from pathlib import Path
import os,subprocess,sys,hashlib,zipfile
os.chdir(Path(__file__).parent)
def run(*args):subprocess.run([sys.executable,*args],check=True)
run('-m','pip','install','-r','requirements.txt')
run('-m','pip','download','--only-binary=:all:','--no-deps','imageio-ffmpeg==0.8.2','-d','vendor')
w=Path('vendor/imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl')
if hashlib.sha256(w.read_bytes()).hexdigest().upper()!='C5D528E1DAA9C17C71D7A600C31E1A0983CA739A20DD014159B2B7431B0B1EA7':
    raise RuntimeError('Unexpected FFmpeg package')
with zipfile.ZipFile(w) as z:
    Path('ffmpeg.exe').write_bytes(z.read(next(x for x in z.namelist() if x.endswith('.exe'))))
run('verify.py')
run('hls_test.py')
run('gallery_test.py')
run('cleanup_test.py')
run('batch_test.py')
run('network_test.py')
run('selection_test.py')
run('auto_test.py')
run('security_test.py')
run('-m','PyInstaller','--name','Luma-1.0','--version-file','version.txt','--onefile','--add-data','Luma.ico;.','--hidden-import','pystray._win32','--windowed','--noupx','--collect-binaries','Crypto','--icon','Luma.ico','--add-binary','ffmpeg.exe;.','Luma.py')
subprocess.run(['dist/Luma-1.0.exe','--check'],check=True)

