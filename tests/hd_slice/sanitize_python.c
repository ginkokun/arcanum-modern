// Python -I ignores PYTHONMALLOC. Keep isolation, but let ASan see individual
// allocations instead of CPython's process-lifetime pymalloc pools. Use the
// same executable for the builder subprocesses spawned via sys.executable.
#include <Python.h>

int main(int argc, char **argv)
{
    PyPreConfig config;
    PyPreConfig_InitIsolatedConfig(&config);
    config.allocator = PYMEM_ALLOCATOR_MALLOC;
    PyStatus status = Py_PreInitialize(&config);
    if (PyStatus_Exception(status)) {
        Py_ExitStatusException(status);
    }
    return Py_BytesMain(argc, argv);
}
