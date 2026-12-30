"""Where API keys are kept: the operating system's own password store, never a file.

- Linux: the Secret Service keyring (KDE Wallet / GNOME Keyring) through libsecret.
- Windows: Windows Credential Manager (generic credentials named "Carthage/<service>").

lookup/store/clear block briefly; call them from worker threads (keys.py does).
"""

import sys

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    CRED_TYPE_GENERIC = 1
    CRED_PERSIST_LOCAL_MACHINE = 2

    class _CRED(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_byte)),
            ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
        ]

    _advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CRED))]
    _advapi.CredWriteW.argtypes = [ctypes.POINTER(_CRED), wintypes.DWORD]
    _advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _advapi.CredFree.argtypes = [ctypes.c_void_p]

    def _target(service):
        return f"Carthage/{service}"

    def lookup(service):
        p = ctypes.POINTER(_CRED)()
        if not _advapi.CredReadW(_target(service), CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
            return ""
        try:
            c = p.contents
            return ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-8")
        finally:
            _advapi.CredFree(p)

    def store(service, label, secret):
        blob = secret.encode("utf-8")
        buf = (ctypes.c_byte * len(blob)).from_buffer_copy(blob)
        c = _CRED(Type=CRED_TYPE_GENERIC, TargetName=_target(service), Comment=label,
                  CredentialBlobSize=len(blob), CredentialBlob=buf, Persist=CRED_PERSIST_LOCAL_MACHINE,
                  UserName="Carthage")
        if not _advapi.CredWriteW(ctypes.byref(c), 0):
            raise OSError(ctypes.get_last_error(), "Couldn't save to Windows Credential Manager")

    def clear(service):
        _advapi.CredDeleteW(_target(service), CRED_TYPE_GENERIC, 0)

else:
    # libsecret through PyGObject when the system has it (a normal install); otherwise the
    # `secret-tool` command (the packaged Linux build doesn't bundle PyGObject). Both store
    # the same item: attributes service + xdg:schema, so either one finds the other's keys.
    import shutil
    import subprocess

    SCHEMA_NAME = "io.github.lopiksa.Carthage"
    try:
        import gi

        gi.require_version("Secret", "1")
        from gi.repository import Secret  # noqa: E402
    except (ImportError, ValueError):
        Secret = None

    if Secret is not None:
        from gi.repository import GLib  # noqa: E402

        SCHEMA = Secret.Schema.new(SCHEMA_NAME, Secret.SchemaFlags.NONE, {"service": Secret.SchemaAttributeType.STRING})

        def lookup(service):
            try:
                return Secret.password_lookup_sync(SCHEMA, {"service": service}, None) or ""
            except GLib.Error:
                return ""

        def store(service, label, secret):
            try:
                Secret.password_store_sync(SCHEMA, {"service": service}, Secret.COLLECTION_DEFAULT, label, secret, None)
            except GLib.Error as e:
                raise OSError(str(e)) from e

        def clear(service):
            try:
                Secret.password_clear_sync(SCHEMA, {"service": service}, None)
            except GLib.Error:
                pass

    else:
        import ctypes

        class _GError(ctypes.Structure):
            _fields_ = [("domain", ctypes.c_uint32), ("code", ctypes.c_int), ("message", ctypes.c_char_p)]

        def _load_libsecret_ctypes():
            libsecret = ctypes.CDLL("libsecret-1.so.0")
            glib = ctypes.CDLL("libglib-2.0.so.0")

            glib.g_hash_table_new.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            glib.g_hash_table_new.restype = ctypes.c_void_p
            glib.g_hash_table_insert.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            glib.g_hash_table_insert.restype = ctypes.c_int
            glib.g_hash_table_unref.argtypes = [ctypes.c_void_p]
            glib.g_hash_table_unref.restype = None
            glib.g_error_free.argtypes = [ctypes.POINTER(_GError)]
            glib.g_error_free.restype = None

            libsecret.secret_schema_newv.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p]
            libsecret.secret_schema_newv.restype = ctypes.c_void_p
            libsecret.secret_password_lookupv_sync.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(_GError)),
            ]
            libsecret.secret_password_lookupv_sync.restype = ctypes.c_void_p
            libsecret.secret_password_storev_sync.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(_GError)),
            ]
            libsecret.secret_password_storev_sync.restype = ctypes.c_int
            libsecret.secret_password_clearv_sync.argtypes = [
                ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(_GError)),
            ]
            libsecret.secret_password_clearv_sync.restype = ctypes.c_int
            libsecret.secret_password_free.argtypes = [ctypes.c_void_p]
            libsecret.secret_password_free.restype = None

            str_hash = ctypes.cast(glib.g_str_hash, ctypes.c_void_p)
            str_equal = ctypes.cast(glib.g_str_equal, ctypes.c_void_p)

            schema_attrs = glib.g_hash_table_new(str_hash, str_equal)
            attr_name = ctypes.c_char_p(b"service")
            glib.g_hash_table_insert(schema_attrs, ctypes.cast(attr_name, ctypes.c_void_p), ctypes.c_void_p(0))
            schema = libsecret.secret_schema_newv(SCHEMA_NAME.encode("utf-8"), 0, schema_attrs)
            glib.g_hash_table_unref(schema_attrs)
            if not schema:
                raise OSError("Couldn't initialize libsecret schema")

            def _attrs_table(service):
                k = ctypes.c_char_p(b"service")
                v = ctypes.c_char_p(service.encode("utf-8"))
                ht = glib.g_hash_table_new(str_hash, str_equal)
                glib.g_hash_table_insert(ht, ctypes.cast(k, ctypes.c_void_p), ctypes.cast(v, ctypes.c_void_p))
                return ht, (k, v)

            def _raise_gerror(err_ptr, fallback):
                if err_ptr:
                    try:
                        msg = (err_ptr.contents.message or b"").decode("utf-8", errors="replace") or fallback
                    finally:
                        glib.g_error_free(err_ptr)
                    raise OSError(msg)
                raise OSError(fallback)

            def _lookup(service):
                ht, _keep = _attrs_table(service)
                err = ctypes.POINTER(_GError)()
                try:
                    ptr = libsecret.secret_password_lookupv_sync(schema, ht, None, ctypes.byref(err))
                finally:
                    glib.g_hash_table_unref(ht)
                if err:
                    glib.g_error_free(err)
                    return ""
                if not ptr:
                    return ""
                try:
                    return ctypes.string_at(ptr).decode("utf-8")
                finally:
                    libsecret.secret_password_free(ptr)

            def _store(service, label, secret):
                ht, _keep = _attrs_table(service)
                err = ctypes.POINTER(_GError)()
                try:
                    ok = libsecret.secret_password_storev_sync(
                        schema, ht, b"default", label.encode("utf-8"), secret.encode("utf-8"),
                        None, ctypes.byref(err),
                    )
                finally:
                    glib.g_hash_table_unref(ht)
                if not ok or err:
                    _raise_gerror(err, "Couldn't save to the keyring")

            def _clear(service):
                ht, _keep = _attrs_table(service)
                err = ctypes.POINTER(_GError)()
                try:
                    libsecret.secret_password_clearv_sync(schema, ht, None, ctypes.byref(err))
                finally:
                    glib.g_hash_table_unref(ht)
                if err:
                    glib.g_error_free(err)

            return _lookup, _store, _clear

        try:
            lookup, store, clear = _load_libsecret_ctypes()
        except (OSError, AttributeError):
            def _tool(action, service, *extra, secret=None):
                exe = shutil.which("secret-tool")
                if not exe:
                    raise OSError("No keyring access: install libsecret (the secret-tool command)")
                return subprocess.run([exe, action, *extra, "service", service, "xdg:schema", SCHEMA_NAME],
                                      input=secret, capture_output=True, text=True, timeout=30)

            def lookup(service):
                r = _tool("lookup", service)
                return r.stdout.rstrip("\n") if r.returncode == 0 else ""

            def store(service, label, secret):
                if _tool("store", service, f"--label={label}", secret=secret).returncode != 0:
                    raise OSError("Couldn't save to the keyring")

            def clear(service):
                _tool("clear", service)
