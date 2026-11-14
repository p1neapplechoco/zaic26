"""Research-only cosine ranking after the frozen pool's complete eligibility gate.

Each instance uses one immutable encoder/model identity. Callers verify all local
model assets against a separately pinned manifest before constructing LocalE5Encoder.
Embedding inputs are only the frozen masked question strings, never plans or answers.
"""
import math
from pathlib import Path
import threading

from src.plan.examples import mask, _entities


def _unit(vector):
    values=tuple(float(v) for v in vector)
    if len(values)!=384 or not all(math.isfinite(v) for v in values):
        raise ValueError('encoder must return finite 384-dimensional vectors')
    norm=math.sqrt(math.fsum(v*v for v in values))
    if not math.isfinite(norm) or norm==0: raise ValueError('encoder returned an unusable norm')
    return tuple(v/norm for v in values)


class SemanticExamplePool:
    def __init__(self, base, encoder):
        self.base,self.rows,self.encoder=base,base.rows,encoder
        self._vectors,self._lock={},threading.Lock()

    def _encode(self,texts):
        with self._lock:
            missing=list(dict.fromkeys(t for t in texts if t not in self._vectors))
            if missing:
                vectors=self.encoder.encode(missing)
                if len(vectors)!=len(missing): raise ValueError('encoder batch size differs')
                normalized=[_unit(v) for v in vectors]
                self._vectors.update(zip(missing,normalized))
            return [self._vectors[t] for t in texts]

    def pick(self, question, business_id, k=2, enabled=None, candidates=(), comparisons=None, *,
             policy='lexical', intent=None, allowed_businesses=None, audit=None, fields=None,
             extended_tools=None, profile=None):
        candidates=tuple(candidates)
        eligible=[]
        self.base.pick(question,business_id,len(self.rows),enabled,candidates,comparisons,
            policy=policy,intent=intent,allowed_businesses=allowed_businesses,audit=eligible,
            fields=fields,extended_tools=extended_tools,profile=profile)
        if not eligible: return []
        texts=[mask(question,(c['value'] for c in candidates))]
        texts += [mask(self.rows[d['row_index']]['question'],_entities(self.rows[d['row_index']]['plan'])) for d in eligible]
        query,*vectors=self._encode(texts)
        scored=[]
        for detail,vector in zip(eligible,vectors):
            index=detail['row_index'];row=self.rows[index]
            cosine=math.fsum(q*v for q,v in zip(query,vector))
            score=cosine+(len(detail['matched_dimensions'])/4 if policy=='intent' else 0)
            record={**detail,'semantic_cosine':cosine,'semantic_score':score}
            scored.append((-score,row['question'],index,row,record))
        chosen=sorted(scored,key=lambda value:value[:3])[:k]
        if audit is not None: audit.extend(value[4] for value in chosen)
        return [value[3] for value in chosen]


class LocalE5Encoder:
    """Lazy, offline, CPU-only multilingual-e5-small; verified assets are required."""
    def __init__(self, verified_model_dir, batch_size=16):
        self.directory=Path(verified_model_dir).resolve()
        if not self.directory.is_dir(): raise ValueError('encoder requires a verified local model directory')
        if type(batch_size) is not int or batch_size<1: raise ValueError('encoder batch size must be a positive integer')
        self.batch_size=batch_size
        self._model=self._tokenizer=None

    def encode(self,texts):
        if not texts: return []
        import torch
        if self._model is None:
            from transformers import AutoModel,AutoTokenizer
            options=dict(local_files_only=True,trust_remote_code=False)
            self._tokenizer=AutoTokenizer.from_pretrained(str(self.directory),**options)
            self._model=AutoModel.from_pretrained(str(self.directory),**options).to('cpu').eval()
        result=[]
        for start in range(0,len(texts),self.batch_size):
            batch=self._tokenizer(['query: '+text for text in texts[start:start+self.batch_size]],max_length=512,
                padding=True,truncation=True,return_tensors='pt')
            batch={k:v.to('cpu') for k,v in batch.items()}
            with torch.inference_mode():
                hidden=self._model(**batch).last_hidden_state
                if hidden.shape[-1]!=384: raise ValueError('local encoder has a foreign embedding dimension')
                attention=batch['attention_mask']
                pooled=hidden.masked_fill(~attention[...,None].bool(),0).sum(1)/attention.sum(1)[...,None]
                result.extend(torch.nn.functional.normalize(pooled,p=2,dim=1).cpu().tolist())
        return result
