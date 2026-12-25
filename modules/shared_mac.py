"""Calling what macOS has no Python module for, with nothing but Python."""
import ctypes


def objc(to, what, *numbers):
    """Calls a function of the Mac's windows by its own name. to: an object, or the name of a class."""
    ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")       # its classes
    lib, ref = ctypes.CDLL("/usr/lib/libobjc.dylib"), ctypes.c_void_p
    lib.objc_getClass.restype = lib.sel_registerName.restype = ref
    call = ctypes.CFUNCTYPE(ref, ref, ref, *[ctypes.c_long] * len(numbers))(("objc_msgSend", lib))
    return call(lib.objc_getClass(to) if isinstance(to, bytes) else to, lib.sel_registerName(what), *numbers)
