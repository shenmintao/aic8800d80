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
inactive bundled entries with parsed values `loss_enable=0` and `loss_value=2`
remain diagnostics and do not change configuration values. The existing parser
filters non-numeric characters before the setter compares values, so file text
such as `loss_enable=0junk` and `loss_value=2x` takes the same ignored path. Tests
cover that boundary and confirm raw values `1junk` and `8x` become unsupported
parsed values `1` and `8`, which still produce errors. This change does not add
raw-input validation or change the parser or firmware configuration.

The retry fixtures run the real early USB receive callback prefixes with RX
preallocation on and off. Twenty successful completions before initialization
must release and return each buffer once and resubmit twenty times, with no
error logs at mask 1. Opt-in debug logs remain available. Negative completion
statuses keep error priority and do not resubmit. Actual connection busy guards
retain their branch's existing return values (connect: 0 on main, -EBUSY on
MCU1; disconnect: -EBUSY on both), while the existing unexpected-disconnected
state warning/error remains visible.

The scan fixture also supplies the optional scan-watchdog fields and mocked
work helpers used by PR #209. When that code is present it checks cancellation
holds, watchdog start and cancellation, and submission-error cleanup. This is
an integration check of the userspace fixture, not a timing or hardware test.
