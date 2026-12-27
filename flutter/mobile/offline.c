// One process-local CPython runtime. Calls run on the same serial worker.
// Only the preselected page dispatcher can be invoked over the channel.
#include <Python.h>
#include <jni.h>
#include <unistd.h>

static PyObject *request;
static PyThreadState *worker;

JNIEXPORT jboolean JNICALL Java_org_hugapi_workshop_Offline_start(
    JNIEnv *env, jobject self, jstring home, jstring libraries) {
    if (Py_IsInitialized()) return JNI_FALSE;
    const char *dir = (*env)->GetStringUTFChars(env, home, NULL);
    if (!dir) return JNI_FALSE;
    int changed = chdir(dir);
    (*env)->ReleaseStringUTFChars(env, home, dir);
    if (changed != 0) return JNI_FALSE;
    const char *libs = (*env)->GetStringUTFChars(env, libraries, NULL);
    if (!libs) return JNI_FALSE;
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.site_import = 0;
    config.write_bytecode = 0;
    config.module_search_paths_set = 1;
    PyStatus status = PyWideStringList_Append(&config.module_search_paths, L"runtime.zip");
    if (!PyStatus_Exception(status)) {
        char *args[] = {"workshop", (char *)libs};
        status = PyConfig_SetBytesArgv(&config, 2, args);
    }
    (*env)->ReleaseStringUTFChars(env, libraries, libs);
    if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) return JNI_FALSE;
    PyObject *module = PyImport_ImportModule("mobile_entry");
    if (module) request = PyObject_GetAttrString(module, "request");
    Py_XDECREF(module);
    PyErr_Clear();
    worker = PyEval_SaveThread();
    return request != NULL;
}

JNIEXPORT jbyteArray JNICALL Java_org_hugapi_workshop_Offline_dispatch(
    JNIEnv *env, jobject self, jbyteArray input) {
    jsize size = (*env)->GetArrayLength(env, input);
    if (!request || size < 1 || size > 65536) return NULL;
    PyEval_RestoreThread(worker);
    PyObject *body = PyBytes_FromStringAndSize(NULL, size);
    PyObject *answer = NULL;
    if (body) {
        (*env)->GetByteArrayRegion(env, input, 0, size, (jbyte *)PyBytes_AS_STRING(body));
        if (!(*env)->ExceptionCheck(env)) answer = PyObject_CallOneArg(request, body);
        Py_DECREF(body);
    }
    jbyteArray result = NULL;
    if (answer && PyBytes_Check(answer) && PyBytes_GET_SIZE(answer) <= 1048576) {
        size = (jsize)PyBytes_GET_SIZE(answer);
        result = (*env)->NewByteArray(env, size);
        if (result)
            (*env)->SetByteArrayRegion(env, result, 0, size, (jbyte *)PyBytes_AS_STRING(answer));
    }
    Py_XDECREF(answer);
    PyErr_Clear();
    worker = PyEval_SaveThread();
    return result;
}
