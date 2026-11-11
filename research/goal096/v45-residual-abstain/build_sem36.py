import sys,json
from pathlib import Path
R=Path(__file__).resolve().parents[3];P=Path(__file__).resolve().parent
sys.path.insert(0,str(R/'research/goal096/frozen-v45'))
from src.plan.semantic import build_semantic
for b in ['dev_012']:
 s=build_semantic(b,R/f'research/goal096/source-cache/public/{b}.duckdb',(R/f'data/public_test/data/{b}/README.md').read_text(),P/'sem36')
 print(b,s.status,s.profile.get('capabilities',{}).get('repair_jobs'))
