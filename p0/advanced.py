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


def load_onnx_classifier(model_path: str, graph_path: str, activation: str):
    """Load an explicit local ONNX export using CPU and the upstream tokenizer."""
    import numpy as np
    from onnxruntime import InferenceSession, SessionOptions
    from transformers import AutoConfig, AutoTokenizer

    config = AutoConfig.from_pretrained(model_path, local_files_only=True, trust_remote_code=False)
    tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True, trust_remote_code=False)
    options = SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = InferenceSession(graph_path, sess_options=options, providers=["CPUExecutionProvider"])
    inputs = {item.name: item.type for item in session.get_inputs()}
    if (
        "input_ids" not in inputs
        or not set(inputs) <= {"input_ids", "attention_mask", "token_type_ids"}
        or any(dtype != "tensor(int64)" for dtype in inputs.values())
        or "logits" not in {item.name for item in session.get_outputs()}
    ):
        raise ValueError("Unsupported ONNX classifier signature")
    labels = [config.id2label[index] for index in range(config.num_labels)]
    limits = [tokenizer.model_max_length, getattr(config, "max_position_embeddings", 4096), 4096]
    token_limit = min(limits)
    if activation not in {"sigmoid", "softmax"}:
        raise ValueError("Unsupported classifier activation")

    def classify(text: str):
        encoded = tokenizer(text, truncation=False, verbose=False, return_tensors="np")
        if encoded["input_ids"].shape[1] > token_limit:
            raise ValueError("Input exceeds the model token limit")
        logits, = session.run(["logits"], {name: encoded[name] for name in inputs})
        if logits.shape != (1, len(labels)) or not np.isfinite(logits).all():
            raise ValueError("Invalid ONNX classifier logits")
        if activation == "sigmoid":
            scores = np.exp(-np.logaddexp(0, -logits[0]))
        else:
            weights = np.exp(logits[0] - np.max(logits[0]))
            scores = weights / weights.sum()
        return [{"label": label, "score": float(score)} for label, score in zip(labels, scores)]

    return classify
