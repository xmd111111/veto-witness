"""Ed25519 签名 / 验签与信任存储。

- Authority：权威方持有私钥，签发带 sig 的记录。
- TrustStore：裁决方只持有公钥，用来验签。
"""
from __future__ import annotations

import base64
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .util import canonical_json


def canonical_bytes(payload: dict) -> bytes:
    return canonical_json(payload).encode("utf-8")


def b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


class Authority:
    """持有私钥的权威方（策略注册表 / 数据登记处 / 工作流登记处 / 资源所有者）。"""

    def __init__(self, name: str):
        self.name = name
        self._sk = Ed25519PrivateKey.generate()
        self.public_key = self._sk.public_key()

    def sign(self, payload: dict) -> dict:
        rec = dict(payload)
        rec.pop("sig", None)
        rec["signed_by"] = self.name
        rec["sig"] = b64e(self._sk.sign(canonical_bytes(rec)))
        return rec


class TrustStore:
    """裁决方持有的公钥集合。"""

    def __init__(self):
        self._keys: dict[str, object] = {}

    def register(self, authority: Authority) -> None:
        self._keys[authority.name] = authority.public_key

    def verify(self, record: dict) -> bool:
        if not isinstance(record, dict):
            return False
        sig = record.get("sig")
        signer = record.get("signed_by")
        pub = self._keys.get(signer)
        if not sig or pub is None:
            return False
        body = {k: v for k, v in record.items() if k != "sig"}
        try:
            pub.verify(base64.b64decode(sig), canonical_bytes(body))
            return True
        except (InvalidSignature, ValueError, Exception):
            return False


def make_authorities(names=("policy-registry", "data-registry", "workflow-registry", "owner")):
    """生成一组权威及其信任存储。返回 (authorities_dict, trust_store)。"""
    authorities = {n: Authority(n) for n in names}
    trust = TrustStore()
    for a in authorities.values():
        trust.register(a)
    return authorities, trust


def dump_public_keys(trust: TrustStore) -> str:
    return json.dumps(
        {
            name: base64.b64encode(pub.public_bytes_raw()).decode("ascii")
            for name, pub in trust._keys.items()
        },
        ensure_ascii=False,
        indent=2,
    )
