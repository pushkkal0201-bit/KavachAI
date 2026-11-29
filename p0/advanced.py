def load_local_classifier(model_path):
    """Load local safetensors only; CPU inference, all labels, no silent truncation."""
    from transformers import AutoTokenizer, AutoModelForSequenceClassification, pipeline
    tokenizer = AutoTokenizer.from_pretrained(
        model_path, local_files_only=True, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_path, local_files_only=True, trust_remote_code=False, use_safetensors=True)
    classifier = pipeline("text-classification", model=model, tokenizer=tokenizer, device=-1)
    return lambda text: classifier(text, top_k=None, truncation=False)
