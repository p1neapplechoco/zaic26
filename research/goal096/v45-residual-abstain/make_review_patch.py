"""Create a review artifact; never modify production files."""
import difflib
from pathlib import Path
P=Path(__file__).resolve().parent;R=P.parents[2]
module=(P/'native_date_prototype.py').read_text()
patch=''.join(difflib.unified_diff([],module.splitlines(True),fromfile='/dev/null',tofile='b/src/plan/native_date_proof.py'))
pipeline=R/'research/goal096/frozen-v45/src/plan/pipeline.py';old=pipeline.read_text();new=old.replace('from src.plan.source_facts import FACTS, RATING_FACTS, requested_source_facts, verify_source_fact','from src.plan.source_facts import FACTS, RATING_FACTS, requested_source_facts, verify_source_fact\nfrom src.plan.native_date_proof import verify_order_time_native')
needle='''                    if not isinstance(certificate, dict):
                        raise ValueError("source verifier returned a malformed certificate")'''
replacement='''                    if fact == "order_time" and certificate.get("decision") == "unknown":
                        certificate = verify_order_time_native(q["question"], db_path=db_path,
                            readme_text=readme, profile=sem.profile,
                            source_dir=self.split_dir / "data" / q["business_id"])
                    if not isinstance(certificate, dict):
                        raise ValueError("source verifier returned a malformed certificate")'''
assert old.count(needle)==1
new=new.replace(needle,replacement)
patch+=''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/src/plan/pipeline.py',tofile='b/src/plan/pipeline.py'))
(P/'native-date-review.patch').write_text(patch)
print('Review patch only; bytes',len(patch))
