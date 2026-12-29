# USB logging regression checks

Run `python3 -B -m unittest discover -s tests/logging -v` with a C compiler
available. Set `CC` if the compiler is not named `cc`.

The fixture compiles each module's actual logging header with a capturing
`printk` stub. It checks error, info and debug kernel priority prefixes, every
available logging category, trace logging through `RWNX_DBG`, formatted and
argument-free calls, and that disabled categories do not evaluate arguments.
Debug logging remains available through `aicwf_dbg_level` without defining
`DEBUG` or enabling dynamic debug.

This checks the emitted message bytes and filtering behavior; it does not load
modules or exercise hardware, kernel log buffering, or console output.

The caller fixtures also compile the actual scan function, configuration parser
and setter, configuration types, and a firmware-read error branch. Kernel
services are mocked. They cover all six scan-busy reasons at the default mask,
opt-in diagnostics, scan submission failure and cleanup, the branch's unchanged
bundled D80 configuration, valid per-band configuration updates, unknown-key
errors, and I/O errors at the default mask. On MCU1 they also check that the
inactive bundled entries `loss_enable=0` and `loss_value=2` remain diagnostics
and do not change configuration values. Unsupported non-default values still
produce errors.
