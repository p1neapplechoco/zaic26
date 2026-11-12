"""Reuse the executed archive/prefix code; replace only candidate identity checks."""
import ast
import hashlib
from pathlib import Path
CORE='2fd940f80331440176e00d0ebc93e063b29a4b902c9e221cca1ab35d03e00443'
WATCH='59da3533d0ffa1c821ecc36e0384ba4ff967c993cd7fa4f12dea80d6c7b38216'
KEEP={'require','sha','canonical','no_links','bounded_read','complete_prefix','rows','observe_process','load_guards','official_questions','stable_prefix','capture','verify_archive'}
META={'launch.json','supervisor-launch.json','preflight.json','preflight-result.json','source-freeze.json','candidate-config.json','raw-input-freeze.json','questions.jsonl','examples.jsonl','BINDING.json','PREPARATION.json','PREPARATION_COMPATIBILITY.json','FULL_GATE.json','SHARED_SERVICE.json','MODEL_CARDS.json','MODEL_AND_ADAPTER_BEFORE_SERVICE.json','EVALUATION_RUNTIME.json','public-runner-manifest.json','entry.py','full_public.py','train_guard.py','runner_readiness.py','readonly_worker.py'}
def require(value,message):
 if not value:raise ValueError(message)
def core(parent,overrides):
 source=parent.read_text();require(hashlib.sha256(source.encode()).hexdigest()==CORE,'executed prefix parent bytes')
 tree=ast.parse(source);imports=[ast.get_source_segment(source,n) for n in tree.body if isinstance(n,(ast.Import,ast.ImportFrom))]
 assignments={target.id:ast.get_source_segment(source,n) for n in tree.body if isinstance(n,ast.Assign) for target in n.targets if isinstance(target,ast.Name)}
 constants=[assignments[k] for k in ['GUARD','CONFIG','QUESTIONS','CORPUS','PREPARATION','MODEL','REVISION','SAFE','TERMINAL']]
 header='\n'.join(imports+['MAX_FILE,MAX_TOTAL,MAX_ARCHIVE=512*1024**2,1024*1024**2,64*1024**2']+constants)+"\nSERVICE='bef9822e35b5d099e53764026dffd231fa026c77db62527d3b06e71669b85031'\nMODEL_ROOT='/marimo/goal096-models/gemma-43c9d014b231'\nMETA=set("+repr(sorted(META))+")\nALLOWED=META|SAFE|TERMINAL|{'manifest.json'}\nIDENTITY=RUN_ID=RUNNER=FREEZE=BINDING=GATE=MANIFEST=RUNTIME=None\n"
 functions={n.name:ast.get_source_segment(source,n) for n in tree.body if isinstance(n,ast.FunctionDef)}
 tail=functions['validate'][functions['validate'].index(" history=rows(payload['attempt-records.jsonl'])"):]
 replacement=overrides.read_text();require(replacement.count(' # EXECUTED_JOURNAL_AND_TERMINAL_TAIL')==1,'exact identity override marker')
 output=header+replacement.replace(' # EXECUTED_JOURNAL_AND_TERMINAL_TAIL',tail)+'\n\n'+'\n\n'.join(functions[n.name] for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in KEEP)+'\n'
 ast.parse(output);return output
def watch(parent):
 text=parent.read_text();require(hashlib.sha256(text.encode()).hexdigest()==WATCH,'executed watcher parent bytes')
 changes={"return once or previous<0 or completed>=previous+100 or exited":"return once or exited or previous<0 and completed>=20 or previous>=0 and completed>=previous+50",
 "pins=json.loads(c.bounded_read(a.identity));guards=c.load_guards(pins['guard_path'])":"pins=json.loads(c.bounded_read(a.identity));c.configure(pins);c.require(a.prefix==pins['private_prefix'] and a.control.resolve()==Path(pins['control_root']),'bound private prefix/control');guards=c.load_guards(pins['guard_path'])",
 "default=Path('/marimo/goal096-v56-public/checkpoint-control-v1')":"required=True",
 "default='experiments/goal096/2026-11-12/v56-public-progress'":"required=True",
 "'Preserve verified V56 public journal prefix'":"'Preserve verified source-candidate public journal prefix'"}
 for old,new in changes.items():require(text.count(old)==1,'exact watcher adaptation span');text=text.replace(old,new)
 # --prefix is now required before this inherited syntax/interval check.
 ast.parse(text);return text
