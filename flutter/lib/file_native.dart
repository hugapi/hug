import 'package:flutter/services.dart';

Future<Uint8List?> chooseFile(int limit, String? accept) async {
  try {
    return await const MethodChannel('hug/file')
        .invokeMethod<Uint8List>('choose', {'limit': limit, 'accept': accept});
  } on PlatformException catch (error) {
    if (error.code == 'size') throw RangeError('File too large');
    rethrow;
  }
}
