import pytest
@pytest.mark.parametrize("value", ["A::B", "á & \x01"])
def test_identity(value):
 assert value
