"""Run the exact project on an OS-assigned socket; no guessed or stolen ports."""
import json
import os
from pathlib import Path
import socket
import sys

ROOT=Path(__file__).resolve().parents[2]
BACKEND=ROOT/'backend'
sys.path.insert(0,str(BACKEND))
os.chdir(BACKEND)

def main():
    import uvicorn
    from app.db.migrate import upgrade_database
    from app.core.config import Settings
    from app.main import create_app
    settings=Settings()
    upgrade_database(settings.database_path)
    sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    origin=f'http://127.0.0.1:{port}'
    settings=settings.model_copy(update={'allowed_origins':list(dict.fromkeys(settings.allowed_origins+[origin]))})
    app=create_app(settings)
    if app.title!='Chanakya Local Backend':raise SystemExit('Unexpected backend identity; nothing was started.')
    runtime=ROOT/'.chanakya-runtime.json'
    value={'application':app.title,'port':port,'url':origin,'pid':os.getpid()}
    runtime.write_text(json.dumps(value,indent=2),encoding='utf-8')
    print(f'Chanakya backend: {origin}\nAPI documentation: {origin}/docs\nStart the frontend in another terminal. Keep this terminal open.',flush=True)
    try:
        # Passing the already-bound socket eliminates free-port selection races.
        uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,access_log=False)).run(sockets=[sock])
    finally:
        sock.close()
        try:
            if json.loads(runtime.read_text()).get('pid')==os.getpid():runtime.unlink()
        except (OSError,ValueError):pass
if __name__=='__main__':main()
