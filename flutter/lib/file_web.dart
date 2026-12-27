import 'dart:async';
import 'dart:js_interop';
import 'dart:typed_data';

// Use a fresh, detached picker for every gesture. No filename, path or
// object URL is exposed to the Flutter form or its Python handler.
@JS('document.createElement')
external _Input _input(String tag);

extension type _Input(JSObject _) implements JSObject {
  external set type(String value);
  external set accept(String value);
  external set onchange(JSFunction? callback);
  external set oncancel(JSFunction? callback);
  external _Files? get files;
  external void click();
}

extension type _Files(JSObject _) implements JSObject {
  external _File? item(int index);
}

extension type _File(JSObject _) implements JSObject {
  external int get size;
  external JSPromise<JSArrayBuffer> arrayBuffer();
}

Future<Uint8List?> chooseFile(int limit, String? accept) async {
  final input = _input('input')..type = 'file';
  if (accept != null) input.accept = accept;
  final picked = Completer<_File?>();
  void finish(_File? file) {
    input.onchange = null;
    input.oncancel = null;
    picked.complete(file);
  }

  input.onchange = ((JSAny? _) => finish(input.files?.item(0))).toJS;
  input.oncancel = ((JSAny? _) => finish(null)).toJS;
  input.click();
  final file = await picked.future;
  if (file == null) return null;
  if (file.size > limit) throw RangeError('File too large');
  return (await file.arrayBuffer().toDart).toDart.asUint8List();
}
