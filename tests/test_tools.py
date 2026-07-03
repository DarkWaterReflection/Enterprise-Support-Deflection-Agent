from tools import execute_tool


def test_get_order_status_ok():
    r = execute_tool("get_order_status", {"order_id": "ORD-1001"})
    assert r.ok
    assert r.data["status"] == "delivered"


def test_get_order_status_unknown():
    r = execute_tool("get_order_status", {"order_id": "ORD-9999"})
    assert not r.ok
    assert "No order" in r.error


def test_invalid_order_id_validation():
    r = execute_tool("get_order_status", {"order_id": "!!"})
    assert not r.ok


def test_refund_eligibility_recent_order():
    r = execute_tool("check_refund_eligibility", {"order_id": "ORD-1002"})
    assert r.ok
    assert r.data["eligible"] is True


def test_refund_eligibility_already_refunded():
    r = execute_tool("check_refund_eligibility", {"order_id": "ORD-1003"})
    assert r.ok
    assert r.data["eligible"] is False


def test_escalation_ticket_created():
    r = execute_tool("create_escalation_ticket", {"summary": "Customer needs help with X"})
    assert r.ok
    assert r.data["ticket_id"].startswith("TKT-")


def test_unknown_tool_is_structured_error():
    r = execute_tool("does_not_exist", {})
    assert not r.ok
    assert "Unknown tool" in r.error
