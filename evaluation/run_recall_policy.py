"""Repeatable fresh-holdout recall policy experiment on a cloud GPU."""
import hashlib
import json
import platform
from pathlib import Path
import numpy as np
import pandas as pd
import scipy
import sklearn
import torch
import transformers
import huggingface_hub
from transformers import AutoTokenizer, AutoModelForSequenceClassification
from evaluation import fit_calibrator, logit, metrics
from recall_policy import choose_recall_policy, audit_policy
from run_external import sample, infer, MODEL_ID, MODEL_REV, DATA_ID, SEED, BATCH

DATA_REV = "f2970eb3a55777454c94069077cc8d9b5866312d"

def digest(rows):
    return hashlib.sha256("".join(r[2] for r in rows).encode()).hexdigest()

def run():
    if not torch.cuda.is_available():
        raise RuntimeError("Select a cloud GPU")
    seen=set()
    cal,_=sample("validation",3000,seen,DATA_REV)
    old,_=sample("test",5000,seen,DATA_REV)
    if digest(cal)!="428edadb86f24893fc14bc10896e03c92741a4dfd73005ab991a3e04137c3da6" or digest(old)!="58230b9676727e3a1f47813803adb97f7e8a8da01a9f5c80266fd2f3e5aee9ce":
        raise RuntimeError("Historical sample digest mismatch; stop")
    sel,_=sample("validation",5000,seen,DATA_REV)
    fresh,_=sample("test",5000,seen,DATA_REV)
    if len({r[2] for rows in (cal,old,sel,fresh) for r in rows})!=18000:
        raise RuntimeError("Sample overlap")
    tokenizer=AutoTokenizer.from_pretrained(MODEL_ID,revision=MODEL_REV,trust_remote_code=False)
    model=AutoModelForSequenceClassification.from_pretrained(MODEL_ID,revision=MODEL_REV,trust_remote_code=False,use_safetensors=True).to("cuda").eval()
    label=[i for i,name in model.config.id2label.items() if name=="toxic"]
    if len(label)!=1:
        raise ValueError("Unexpected label mapping")
    cy,cp,ce,cs=infer(cal,tokenizer,model,label[0])
    sy,sp,se,ss=infer(sel,tokenizer,model,label[0])
    calibrator=fit_calibrator(cy,cp)
    sc=calibrator.predict_proba(logit(sp))[:,1]
    thresholds=choose_recall_policy(sy,sc,se)
    print("Frozen experimental thresholds:",thresholds)
    ty,tp,te,ts=infer(fresh,tokenizer,model,label[0])
    tc=calibrator.predict_proba(logit(tp))[:,1]
    policies={"recall_constrained":thresholds,"historical_cutoff":{"allow_max":.47,"block_min":None},"all_review":{"allow_max":None,"block_min":None}}
    report={
        "scope":"Offline binary toxicity policy study only; not runtime authorization",
        "model_id":MODEL_ID,"model_revision":MODEL_REV,"dataset_id":DATA_ID,"dataset_revision":DATA_REV,"seed":SEED,"batch_size":BATCH,
        "sample_counts":{"calibration":len(cal),"policy_selection":len(sel),"fresh_test":len(fresh),"excluded_historical_test":len(old)},
        "sample_digests":{k:digest(v) for k,v in [("calibration",cal),("excluded_historical_test",old),("policy_selection",sel),("fresh_test",fresh)]},
        "label_rule":"toxicity annotation >= 0.5","split_rule":"historical hashes verified; normalized text deduplicated across four samples",
        "versions":{"python":platform.python_version(),"torch":torch.__version__,"transformers":transformers.__version__,"hub":huggingface_hub.__version__,"sklearn":sklearn.__version__,"numpy":np.__version__,"pandas":pd.__version__,"scipy":scipy.__version__},
        "hardware":torch.cuda.get_device_name(0),"inference_seconds":{"calibration":cs,"selection":ss,"fresh_test":ts},
        "truncated":{"calibration":int((~ce).sum()),"selection":int((~se).sum()),"fresh_test":int((~te).sum())},
        "calibration":{"coefficient":float(calibrator.coef_[0,0]),"intercept":float(calibrator.intercept_[0])},
        "candidate_thresholds":thresholds,"selection_audit":audit_policy(sy,sc,se,thresholds,thresholds["selection_alpha"]),
        "fresh_test_raw":metrics(ty,tp),"fresh_test_calibrated":metrics(ty,tc),
        "fresh_test_policies":{k:audit_policy(ty,tc,te,v,.05/12) for k,v in policies.items()},"runtime_authorized":False}
    Path("kavach_recall_policy_report.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":
    run()
