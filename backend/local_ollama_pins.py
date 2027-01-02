"""First-party Ollama Qwen3 *manifest* pins for the automatic native launcher.

The digest covers the serialized manifest (including license, template and model
layer references); bytes are the sum of config and layer sizes, not RAM. Never
trust a shortened digest, tag name, or approximate size as artifact identity.
This module performs no I/O and never downloads/revalidates against the network.
"""
from backend.local_ollama_profile import MAX_MODELS, capabilities, remote_metadata

# Registry source and refresh/review procedure: docs/LOCAL_RUNTIME.md
# All six releases: GGUF / qwen3 / Q4_K_M / Apache-2.0.
PINS = {
    'qwen3:0.6b': ('7df6b6e09427a769808717c0a93cadc4ae99ed4eb8bf5ca557c90846becea435', 522653767),
    'qwen3:1.7b': ('8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7', 1359293444),
    'qwen3:4b': ('359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7', 2497293931),
    'qwen3:8b': ('500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41', 5225388164),
    'qwen3:14b': ('bdbd181c33f2ed1b31c972991882db3cf4d192569092138a7d29e973cd9debe8', 9276198565),
    'qwen3:32b': ('030ee887880fc378860c2dd35101da424377520441ae4bfe7be6deff8ade7840', 20201253829),
}


def pinned_catalog(data):
    """Uniquely and consistently identified local manifests only; duplicates fail closed."""
    rows = data.get('models') if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) > MAX_MODELS:
        return {}
    seen, blocked, valid = set(), set(), {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        names = {v for v in (row.get('name'), row.get('model')) if isinstance(v, str) and v in PINS}
        for name in names:
            if name in seen:
                blocked.add(name)
            seen.add(name)
            digest, size = PINS[name]
            if (row.get('name', name) != name or row.get('model', name) != name
                    or remote_metadata(row) or row.get('digest') != digest
                    or type(row.get('size')) is not int or row['size'] != size):
                blocked.add(name)
            else:
                valid[name] = size
    return {name: size for name, size in valid.items() if name not in blocked}


def pinned_show(data):
    """Cross-check local completion metadata alongside the manifest pin."""
    if not isinstance(data, dict) or remote_metadata(data):
        return False
    d = data.get('details')
    return (isinstance(d, dict) and d.get('family') == 'qwen3' and d.get('format') == 'gguf'
            and d.get('quantization_level') == 'Q4_K_M'
            and bool(set(capabilities(data)) & {'completion', 'chat'}))
