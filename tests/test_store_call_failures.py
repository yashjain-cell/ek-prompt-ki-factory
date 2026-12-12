from factoryx.storage.store import Store


def test_recent_call_failures_returns_plain_text_errors(tmp_path):
    st = Store(tmp_path / "f.db")
    st.record_call(model_id="m", provider="p", ok=False, estimated=True,
                   error="ConnectError: [Errno 11001] getaddrinfo failed", error_kind="outage")
    [row] = st.recent_call_failures(5)
    assert row["error"] == "ConnectError: [Errno 11001] getaddrinfo failed"
