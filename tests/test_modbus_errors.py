from app.modbus_client import GATEWAY_NO_RESPONSE, _exc_code, _fmt_err


class _FakeExc:
    def __init__(self, code):
        self.exception_code = code

    def isError(self):
        return True

    def __str__(self):
        return f"ExceptionResponse(code={self.exception_code})"


def test_exc_code():
    assert _exc_code(_FakeExc(11)) == GATEWAY_NO_RESPONSE
    assert _exc_code(_FakeExc(5)) == 5


def test_fmt_err_readable():
    msg = _fmt_err("read", 40203, _FakeExc(11))
    assert "40203" in msg
    assert "no RF response" in msg
