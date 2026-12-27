#include <Python.h>
#include <pthread.h>
#include <string.h>
#include "workshop.h"

// Link the Rust module into the app. Never load executable code from the
// data directory or from an unsigned native module in the resource archive.
PyMODINIT_FUNC PyInit__native(void);
static PyObject *dispatch;
static PyThreadState *state;
static pthread_t owner;

static int add_path(PyConfig *config, const char *path) {
    if (!path || path[0] != '/')
        return 0;
    wchar_t *wide = Py_DecodeLocale(path, NULL);
    if (!wide)
        return 0;
    PyStatus status = PyWideStringList_Append(&config->module_search_paths, wide);
    PyMem_RawFree(wide);
    return !PyStatus_Exception(status);
}

int hug_workshop_start(const char *archive, const char *stdlib, const char *extensions) {
    if (Py_IsInitialized() || PyImport_AppendInittab("hug._native", PyInit__native) < 0)
        return 0;
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.site_import = 0;
    config.write_bytecode = 0;
    config.module_search_paths_set = 1;
    int started = add_path(&config, stdlib) && add_path(&config, extensions) &&
                  add_path(&config, archive) &&
                  !PyStatus_Exception(Py_InitializeFromConfig(&config));
    PyConfig_Clear(&config);
    if (!started)
        return 0;

    PyObject *module = PyImport_ImportModule("mobile_entry");
    if (module)
        dispatch = PyObject_GetAttrString(module, "request");
    Py_XDECREF(module);
    PyErr_Clear();
    owner = pthread_self();
    state = PyEval_SaveThread();
    return dispatch != NULL;
}

size_t hug_workshop_request(const void *body, size_t size, void *reply) {
    if (!dispatch || !pthread_equal(owner, pthread_self()) || !body || !reply || !size ||
        size > HUG_MAX_REQUEST)
        return 0;
    PyEval_RestoreThread(state);
    PyObject *bytes = PyBytes_FromStringAndSize(body, (Py_ssize_t)size);
    PyObject *result = bytes ? PyObject_CallOneArg(dispatch, bytes) : NULL;
    Py_XDECREF(bytes);
    size_t length = 0;
    if (result && PyBytes_Check(result) && PyBytes_GET_SIZE(result) <= HUG_MAX_REPLY) {
        length = (size_t)PyBytes_GET_SIZE(result);
        memcpy(reply, PyBytes_AS_STRING(result), length);
    }
    Py_XDECREF(result);
    PyErr_Clear();
    state = PyEval_SaveThread();
    return length;
}
