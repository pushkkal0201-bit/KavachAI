def load_local_classifier(model_path: str, device: str = "cpu"):
    """Load local safetensors only; CPU or CUDA inference, all labels, no silent truncation."""
    from transformers import AutoTokenizer, AutoModelForSequenceClassification, pipeline
    tokenizer = AutoTokenizer.from_pretrained(
        model_path, local_files_only=True, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_path, local_files_only=True, trust_remote_code=False, use_safetensors=True)
    classifier = pipeline("text-classification", model=model, tokenizer=tokenizer, device=-1 if device == "cpu" else 0)
    limits = [tokenizer.model_max_length]
    model_limit = getattr(model.config, "max_position_embeddings", None)
    if isinstance(model_limit, int):
        limits.append(model_limit)
    token_limit = min([*limits, 4096])

    def classify(text: str):
        tokens = tokenizer(text, truncation=False, verbose=False)["input_ids"]
        if len(tokens) > token_limit:
            raise ValueError("Input exceeds the model token limit")
        return classifier(text, top_k=None, truncation=False)

    return classify
