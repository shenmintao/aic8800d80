#!/usr/bin/env python3
"""Compile both real logging headers and check emitted priorities and masks."""

from pathlib import Path
import os
import shlex
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]

HARNESS = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#define KERN_ERR "\0013"
#define KERN_INFO "\0016"
#define KERN_DEBUG "\0017"

static char message[256];
static int calls;

static int printk(const char *format, ...)
    __attribute__((format(printf, 1, 2)));

static int printk(const char *format, ...)
{
    va_list args;
    int length;

    va_start(args, format);
    length = vsnprintf(message, sizeof(message), format, args);
    va_end(args);
    calls++;
    return length;
}

#include "aicwf_debug.h"

int aicwf_dbg_level;

static void expect(const char *expected)
{
    assert(calls == 1);
    assert(strcmp(message, expected) == 0);
    calls = 0;
}

int main(void)
{
    int evaluated = 0;

    aicwf_dbg_level = 0;
    AICWFDBG(LOGERROR, "%d\n", ++evaluated);
    RWNX_DBG("%d\n", ++evaluated);
    assert(calls == 0 && evaluated == 0);

    aicwf_dbg_level = LOGERROR;
    AICWFDBG(LOGINFO, "%d\n", ++evaluated);
    AICWFDBG(LOGDEBUG, "%d\n", ++evaluated);
    RWNX_DBG("%d\n", ++evaluated);
    assert(calls == 0 && evaluated == 0);
    AICWFDBG(LOGERROR, "error\n");
    expect("\0013AICWFDBG(LOGERROR)\terror\n");

    aicwf_dbg_level = LOGINFO;
    AICWFDBG(LOGERROR, "%d\n", ++evaluated);
    assert(calls == 0 && evaluated == 0);
    AICWFDBG(LOGINFO, "%s %d\n", "value", 7);
    expect("\0016AICWFDBG(LOGINFO)\tvalue 7\n");

    aicwf_dbg_level = LOGDEBUG | LOGTRACE | LOGDATA;
    AICWFDBG(LOGDEBUG, "debug\n");
    expect("\0017AICWFDBG(LOGDEBUG)\tdebug\n");
    AICWFDBG(LOGTRACE, "trace\n");
    expect("\0017AICWFDBG(LOGTRACE)\ttrace\n");
    AICWFDBG(LOGDATA, "data\n");
    expect("\0017AICWFDBG(LOGDATA)\tdata\n");
    RWNX_DBG("trace %d\n", 9);
    expect("\0017AICWFDBG(LOGTRACE)\ttrace 9\n");
    RWNX_DBG("trace\n");
    expect("\0017AICWFDBG(LOGTRACE)\ttrace\n");

#ifdef LOGSTEER
    aicwf_dbg_level = LOGSTEER;
    AICWFDBG(LOGSTEER, "steer\n");
    expect("\0017AICWFDBG(LOGSTEER)\tsteer\n");
#endif
#ifdef LOGFW
    aicwf_dbg_level = LOGFW;
    AICWFDBG(LOGFW, "firmware\n");
    expect("\0017AICWFDBG(LOGFW)\tfirmware\n");
#endif
    return 0;
}
'''


class LoggingTests(unittest.TestCase):
    def check_header(self, module):
        header_dir = ROOT / "drivers/aic8800" / module
        compiler = shlex.split(os.environ.get("CC", "cc"))

        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "logging.c"
            executable = Path(directory) / "logging"
            source.write_text(HARNESS)
            subprocess.run(
                compiler
                + [
                    "-std=gnu11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    str(header_dir),
                    str(source),
                    "-o",
                    str(executable),
                ],
                check=True,
            )
            subprocess.run([str(executable)], check=True)

    def test_wifi_logging(self):
        self.check_header("aic8800_fdrv")

    def test_loader_logging(self):
        self.check_header("aic_load_fw")


if __name__ == "__main__":
    unittest.main()
