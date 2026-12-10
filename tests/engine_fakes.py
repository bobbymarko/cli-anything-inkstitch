"""Helpers for tests that fake the Ink/Stitch binary."""


def stdout_only(fake):
    """Wrap a fake of `binary.run_extension` (returns stdout) as a fake of
    `run_extension_full` (returns (stdout, stderr)), with no engine message.
    `commands/tools.py` calls run_extension_full since P1-17, to pass the
    engine's stderr reason on."""
    def full(*a, **k):
        return fake(*a, **k), ""
    return full
