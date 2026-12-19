"""Offline checks using simulated credentials and disposable test files only."""
import os,tempfile
from pathlib import Path
from unittest.mock import patch
import requests
import engine,cache_files

def test_auth():
    calls=[]
    def send(request,**kwargs):
        calls.append(request.url)
        assert 'Authorization' not in request.headers
        response=requests.Response()
        response.url=request.url
        response.request=request
        response._content_consumed=True
        response._content=b'ok'
        response.status_code=200
        if len(calls)==1:
            response.status_code=302
            response.headers['Location']='https://second.invalid/movie'
        return response
    with patch('requests.sessions.get_netrc_auth',return_value=('dummy','dummy')) as lookup, \
         patch('requests.sessions.get_environ_proxies',return_value={}), \
         patch.object(engine,'public'),patch.object(requests.adapters.HTTPAdapter,'send',side_effect=send):
        assert engine.fetch('https://first.invalid/movie')[0]==b'ok'
        assert not lookup.called and len(calls)==2
    print('PASS: no automatic netrc lookup or Authorization on initial or redirected request')

def test_files():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        root=Path(folder)
        original=root/'unrelated.txt'
        original.write_bytes(b'untouched')
        cache=root/'.LumaParts'/('a'*32)
        with cache_files.secure_tree(cache):
            for name,mode in [('000001.writing','wb'),('ffmpeg.log','wb'),('ffmpeg.log','ab'),
                              ('checks.jsonl','a'),('queue-v2.tmp','wb')]:
                path=cache/name
                if not path.exists():os.link(original,path)
                try:
                    with cache_files.writer(path,mode) as stream:
                        stream.write('wrong' if mode=='a' else b'wrong')
                except OSError:pass
                else:raise AssertionError(name)
                assert original.read_bytes()==b'untouched'
            regular=cache/'000002.writing'
            regular.write_bytes(b'longer')
            with cache_files.writer(regular,'wb') as f:f.write(b'ok')
            assert regular.read_bytes()==b'ok'
    print('PASS: hard-linked files left untouched, ordinary interrupted write recoverable')

if __name__=='__main__':
    test_auth()
    test_files()
