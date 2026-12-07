"""Deletion covers owned locations/consent while retaining other users and dedupe."""

# Numeric user/chat identities in this module are synthetic fixtures.
import pytest
from hermes_ext.fortune_oracle.daily_delivery import recipient_ref
from hermes_ext.fortune_oracle.location_settings import build_location_profile_key
from hermes_ext.fortune_oracle.store import FortuneStore




def test_store_deletion_covers_normalized_raw_and_hashed_location_keys(tmp_path):
    store = FortuneStore(tmp_path / "store.json")
    with store.transaction() as data:
        for key in ("telegram:333333333333", build_location_profile_key("telegram", "333333333333")):
            data[f"location_settings:{key}"] = {"label": "가상 위치"}
    store.delete_profile(" Telegram ", " 333333333333 ")
    assert not any(key.startswith("location_settings:") for key in store._load())
