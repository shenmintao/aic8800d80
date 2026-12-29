# USB logging regression checks

Run `python3 tests/logging/test_logging.py` with a C compiler available. Set
`CC` if the compiler is not named `cc`.

The fixture compiles each module's actual logging header with a capturing
`printk` stub. It checks error, info and debug kernel priority prefixes, every
available logging category, trace logging through `RWNX_DBG`, formatted and
argument-free calls, and that disabled categories do not evaluate arguments.
Debug logging remains available through `aicwf_dbg_level` without defining
`DEBUG` or enabling dynamic debug.

This checks the emitted message bytes and filtering behavior; it does not load
modules or exercise hardware, kernel log buffering, or console output.
