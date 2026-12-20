"""Local-only server. Optional .env is parsed, never executed as shell."""
import os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ALLOWED={'SAM_API_KEY','SAM_GOV_API_KEY','OPENAI_API_KEY','OPENROUTER_API_KEY'}
def load_local_keys(path):
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines():
            line=line.strip()
            if not line or line.startswith('#') or '=' not in line:continue
            name,value=line.split('=',1);name=name.strip();value=value.strip()
            if name not in ALLOWED:continue
            if len(value)>=2 and value[0]==value[-1] and value[0] in ('"',"'"):value=value[1:-1]
            if value and not os.environ.get(name):os.environ[name]=value
    if not os.environ.get('SAM_API_KEY') and os.environ.get('SAM_GOV_API_KEY'):
        os.environ['SAM_API_KEY']=os.environ['SAM_GOV_API_KEY']
def main():
    os.environ['LANGSMITH_TRACING']='false'
    os.environ['LANGCHAIN_TRACING_V2']='false'
    load_local_keys(ROOT/'.env')
    import uvicorn
    uvicorn.run('webapp.api:app',host='127.0.0.1',port=8000,workers=1)
if __name__=='__main__':main()
