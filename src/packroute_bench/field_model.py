"""Create the locked MLX backend and a fresh prefix for this task. No remote or fallback backend."""

from .engine import LocalModel
from .field_tools import PROMPT


class FieldModel(LocalModel):
    def __init__(self, root):
        super().__init__(root)
        # Do not decode a field task against the classic system prefix.
        self.cache = self.make_cache(self.model)
        self.prefix = self.tokenizer.apply_chat_template(
            [{"role": "system", "content": PROMPT}], tokenize=True, add_generation_prompt=False
        )
        self.mx.eval(self.model(self.mx.array([self.prefix]), cache=self.cache))
        self.identity["public_prefix_tokens"] = len(self.prefix)
