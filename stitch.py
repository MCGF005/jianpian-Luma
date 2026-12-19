"""Recover timestamp discontinuities while keeping original compatible streams."""
import cache_files
import re,subprocess,threading,tempfile,os,json,hashlib
from pathlib import Path
from engine import FF,FLAGS,Issue,Paused

def first_stamp(path):
    with path.open('rb') as f:b=f.read(188*120)
    for j in range(0,len(b)-187,188):
        if b[j]!=71:return
        if not b[j+1]&64 or not b[j+3]&16:continue
        k=j+4+(b[j+4]+1 if b[j+3]&32 else 0)
        if b[k:k+3]!=b'\0\0\1' or b[k+3]&240!=224 or not b[k+7]&128:continue
        q=b[k+9:k+14]
        if len(q)==5:return (((q[0]&14)<<29)|(q[1]<<22)|((q[2]&254)<<14)|(q[3]<<7)|(q[4]>>1))/90000

def ranges(paths,times=None):
    edges=[0];previous=None
    for i,path in enumerate(paths):
        v=first_stamp(path)
        if previous is not None and v is not None:
            gap=v-previous
            if gap<-.1 or (abs(gap-times[i-1])>1.2 if times else gap>12):edges.append(i)
        previous=v
    return list(zip(edges,edges[1:]+[len(paths)]))

def info(path):
    data=subprocess.run([str(FF),'-hide_banner','-protocol_whitelist','file','-f','mpegts','-i',str(path),
                         '-frames:v','1','-f','null','-'],capture_output=True,timeout=20,creationflags=FLAGS)
    log=data.stderr.decode('utf8','replace')
    video=re.search(r'Video: (\w+)[^\r\n]*? (\d{2,5})x(\d{2,5})\b.*? ([\d.]+) fps',log)
    audio=re.search(r'Audio: (\w+)[^\r\n]*? (\d+) Hz, ([^,\r\n]+)',log)
    if not video:raise Issue('分段格式识别失败，已保留缓存')
    return video.groups(),audio.groups() if audio else None

def execute(args,stop,log,paths=None):
    with cache_files.writer(log,'ab') as err,subprocess.Popen([str(FF),'-nostdin','-hide_banner','-v','error','-xerror','-n']+args,
        stdin=subprocess.PIPE if paths else subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=err,creationflags=FLAGS) as p:
        try:
            if paths:
                try:
                    for path in paths:
                        if stop.is_set():raise Paused()
                        with path.open('rb') as inp:
                            while block:=inp.read(262144):p.stdin.write(block)
                    p.stdin.close()
                except BrokenPipeError:pass
            while p.poll() is None:
                if stop.wait(.15):raise Paused()
            if p.returncode:
                msg=log.read_text('utf8',errors='replace')[-250:]
                raise Issue('分段合并失败，已保留缓存。'+msg)
        finally:
            if p.poll() is None:p.kill();p.wait()

def stitch(paths,dest,stop,notice,log,times=None,scale=0):
    spans=ranges(paths,times)
    if not spans:raise Issue('没有视频片段')
    notice('正在校正时间戳并核对各段编码')
    tracks=[info(paths[a]) for a,b in spans]
    main=max(range(len(spans)),key=lambda i:spans[i][1]-spans[i][0])
    video,audio=tracks[main]
    if len(spans)>512:raise Issue('时间戳异常过多，已保留缓存')
    with tempfile.TemporaryDirectory(prefix='luma-',dir=dest.parent) as tmp:
        scratch=Path(tmp);ls=[]
        for i,((a,b),(v,s)) in enumerate(zip(spans,tracks)):
            notice(f'处理第 {i+1}/{len(spans)} 段，保留全部内容')
            filename=f'run{i}.ts';ls.append('file '+filename+'\n')
            args=['-protocol_whitelist','pipe','-f','mpegts','-i','pipe:0','-map','0:v:0','-map','0:a:0?']
            if v!=video:
                if video[0]!='h264':raise Issue('暂不支持该混合编码组合')
                _,w,h,fps=video
                args+=['-vf',f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1',
                       '-r',fps,'-c:v','libx264','-crf','18','-preset','veryfast','-pix_fmt','yuv420p','-threads','4']
            else:args+=['-c:v','copy']
            if audio and audio!=s:args+=['-c:a','aac','-ar',audio[1],'-ac','2' if audio[2]=='stereo' else '1']
            else:args+=['-c:a','copy']
            execute(args+['-f','mpegts',str(scratch/filename)],stop,log,paths[a:b])
        manifest=scratch/'runs.txt'
        with manifest.open('x',encoding='ascii') as out:out.write(''.join(ls))
        notice('重新拼接时间轴并写入 MP4')
        args=['-protocol_whitelist','file','-f','concat','-safe','1','-i',str(manifest),'-map','0:v:0','-map','0:a:0?']
        if scale:args+=['-vf',f'scale=-2:{int(scale)}','-c:v','libx264','-crf','20','-preset','veryfast','-threads','4']
        else:
            args+=['-c:v','copy']
            if video[0]=='h264':args+=['-tag:v','avc3']
        args+=['-c:a','copy']
        if audio and audio[0]=='aac':args+=['-bsf:a','aac_adtstoasc']
        execute(args+['-movflags','+faststart','-f','mp4',str(dest)],stop,log)
        notice('检查成片时长及音视频轨道')
        result=subprocess.run([str(FF),'-hide_banner','-protocol_whitelist','file','-i',str(dest),
            '-map','0:v:0','-map','0:a:0?','-c','copy','-f','null','-'],capture_output=True,creationflags=FLAGS)
        msg=result.stderr.decode('utf8','replace')
        m=re.search(r'Duration: (\d+):(\d+):([\d.]+)',msg)
        duration=int(m[1])*3600+int(m[2])*60+float(m[3]) if m else 0
        if result.returncode or not duration or (audio and 'Audio: ' not in msg) or (times and abs(sum(times)-duration)>max(3,sum(times)*.005)):
            raise Issue('成片时长或轨道校验未通过，已保留缓存')
        return duration

