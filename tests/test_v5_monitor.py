import os

from phase3.v5_monitor import process_tree_rss


def test_owned_process_has_measurable_rss():
    assert process_tree_rss(os.getpid()) > 0
