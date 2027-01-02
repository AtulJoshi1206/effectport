"""Optional local MiniLM ranking. Supply a directory of trusted model files."""
from pathlib import Path
from functools import lru_cache


def minilm(folder, *, count_tokens=None):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer
    root = Path(folder)
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    model = ort.InferenceSession(str(root / "model_quint8_avx2.onnx"),
                                 sess_options=options, providers=["CPUExecutionProvider"])

    @lru_cache(maxsize=512)
    def embed(text):
        ids = np.array([tokenizer.encode(text.replace("_", " ")).ids], dtype=np.int64)
        if count_tokens is not None:
            count_tokens(ids.size)
        vector = model.run(None, dict(input_ids=ids, attention_mask=np.ones_like(ids),
                                      token_type_ids=np.zeros_like(ids)))[0].mean(axis=1)[0]
        return vector / np.linalg.norm(vector)

    def rank(query, choices):
        if not choices:
            raise ValueError("No candidate columns or tables")
        return sorted(choices, key=lambda col: -float(embed(query) @ embed(col)))

    rank.cache_clear = embed.cache_clear
    return rank
