"""The test-suite guards in conftest.py hold."""

from pathlib import Path

import pytest
from conftest import REAL_HOME


def test_tests_get_a_temporary_home_not_the_real_one():
    assert Path.home() != REAL_HOME


def test_tests_cant_reach_real_usb():
    import usb.core
    with pytest.raises(RuntimeError, match="real USB devices"):
        usb.core.find(idVendor=0x0483, idProduct=0xDF11)


def test_open_dfu_with_no_arguments_cant_reach_real_usb_either():
    from matchet.usb_dfu import open_dfu
    with pytest.raises(RuntimeError, match="real USB devices"):
        open_dfu()
