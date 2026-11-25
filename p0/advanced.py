def load_local_classifier(model_path):
    """Optional Transformers adapter; no network downloads or remote code."""
    from transformers import AutoTokenizer, AutoModelForSequenceClassification, pipeline
    tokenizer=AutoTokenizer.from_pretrained(model_path,local_files_only=True,trust_remote_code=False)
    model=AutoModelForSequenceClassification.from_pretrained(model_path,local_files_only=True,trust_remote_code=False,use_safetensors=True)
    return pipeline("text-classification",model=model,tokenizer=tokenizer,device=-1,truncation=True)
