"""Code shared by the gateway and the three game services.

Every service puts the repository root on ``sys.path`` (pytest ``pythonpath``,
``PYTHONPATH`` in Docker/scripts) so ``import shared.arcade`` works everywhere.
"""
