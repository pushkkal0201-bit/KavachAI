def load_local_classifier(model_path):
    """Load a trusted local multilabel model; never download or execute remote code."""
    import torch
    from transformers import AutoTokenizer, AutoModelForSequenceClassification

    tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_path, local_files_only=True, trust_remote_code=False, use_safetensors=True
    )
    model.eval()
    labels = [model.config.id2label[i] for i in range(model.config.num_labels)]
    if len(set(labels)) != len(labels):
        raise ValueError("Model labels must be unique")

    @torch.inference_mode()
    def classify(text):
        inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=512)
        logits = model(**inputs).logits
        if tuple(logits.shape) != (1, len(labels)):
            raise ValueError("Unexpected model output shape")
        scores = torch.sigmoid(logits)[0].tolist()
        return dict(zip(labels, scores))

    return classify
